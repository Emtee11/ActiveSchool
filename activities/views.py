"""Server-rendered pages. They call the same services as the JSON API."""
from django.contrib import messages
from django.contrib.auth.decorators import login_required, user_passes_test
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from .api import MAX_WISHES, annotated_activities, save_preferences
from .models import Activity, AllocationRun, Enrolment, Preference
from .services import allocate, booking, forecast, recommend

is_staff = user_passes_test(lambda user: user.is_staff)


@login_required
def activity_list_view(request):
    live = {
        e.activity_id: e
        for e in Enrolment.objects.filter(student=request.user).exclude(status=Enrolment.Status.CANCELLED)
    }
    activities = list(annotated_activities().filter(is_open=True).order_by('day', 'start_time', 'name'))
    for activity in activities:
        activity.mine = live.get(activity.pk)
    suggestions = []
    if not request.user.is_staff:
        suggestions = recommend.recommend_for_student(request.user, k=3)
    return render(request, 'activities/activity_list.html', {
        'activities': activities,
        'suggestions': suggestions,
    })


@login_required
@require_POST
def book_view(request, pk):
    try:
        enrolment = booking.book(request.user, pk)
    except Activity.DoesNotExist:
        messages.error(request, 'That activity does not exist.')
    except booking.BookingError as exc:
        messages.error(request, str(exc))
    else:
        if enrolment.status == Enrolment.Status.CONFIRMED:
            messages.success(request, f'You have a place on {enrolment.activity.name}.')
        else:
            messages.info(
                request,
                f'{enrolment.activity.name} is full. You are number {enrolment.waitlist_position} on the waiting list.',
            )
    return redirect('activities:list')


@login_required
@require_POST
def cancel_view(request, pk):
    try:
        enrolment, promoted = booking.cancel(pk, student=request.user)
    except Enrolment.DoesNotExist:
        messages.error(request, 'That enrolment does not exist.')
    else:
        messages.success(request, f'You have left {enrolment.activity.name}.')
        if promoted:
            messages.info(request, f'{len(promoted)} waiting student(s) were given the freed place.')
    return redirect('activities:mine')


@login_required
def my_activities_view(request):
    enrolments = (
        Enrolment.objects.filter(student=request.user).exclude(status=Enrolment.Status.CANCELLED)
        .select_related('activity').order_by('activity__day', 'activity__start_time')
    )
    chosen = {p.rank: p.activity_id for p in Preference.objects.filter(student=request.user)}
    return render(request, 'activities/my_activities.html', {
        'enrolments': enrolments,
        'open_activities': Activity.objects.filter(is_open=True),
        'slots': [{'rank': rank, 'selected': chosen.get(rank)} for rank in range(1, MAX_WISHES + 1)],
    })


@login_required
@require_POST
def save_preferences_view(request):
    ids = []
    for rank in range(1, MAX_WISHES + 1):
        raw = request.POST.get(f'rank_{rank}', '')
        if raw.isdigit():
            ids.append(int(raw))
    error = save_preferences(request.user, ids)
    if error:
        messages.error(request, error)
    else:
        messages.success(request, 'Your choices have been saved.')
    return redirect('activities:mine')


@login_required
@is_staff
def manage_view(request):
    return render(request, 'activities/manage.html', {
        'forecast_rows': forecast.forecast_activities(),
        'runs': AllocationRun.objects.select_related('created_by')[:5],
        'wish_count': Preference.objects.values('student').distinct().count(),
        'methods': AllocationRun.Method.choices,
        'max_slots': range(1, MAX_WISHES + 1),
        'default_slots': allocate.DEFAULT_MAX_ACTIVITIES,
    })


@login_required
@is_staff
@require_POST
def allocate_view(request):
    method = request.POST.get('method', AllocationRun.Method.OPTIMAL)
    if method not in AllocationRun.Method.values:
        messages.error(request, 'Unknown allocation method.')
        return redirect('activities:manage')
    try:
        max_activities = int(request.POST.get('max_activities', allocate.DEFAULT_MAX_ACTIVITIES))
    except ValueError:
        max_activities = 0
    if not 1 <= max_activities <= MAX_WISHES:
        messages.error(request, f'Places per student must be from 1 to {MAX_WISHES}.')
        return redirect('activities:manage')
    apply_result = request.POST.get('apply') == 'on'
    record, stats = allocate.run(method, max_activities, apply=apply_result, user=request.user)
    verb = 'Applied' if apply_result else 'Previewed (nothing changed)'
    messages.success(
        request,
        f'{verb}: {stats["students_assigned"]} of {stats["students_considered"]} students placed, '
        f'{stats["first_choice_rate"]}% got their first choice, solver {stats["solver_status"]} '
        f'in {stats["runtime_ms"]} ms.',
    )
    return redirect('activities:manage')
