"""JSON API. Everything here is a thin layer over ``activities.services``."""
from django.db import transaction
from django.db.models import Count, Q
from django.http import HttpResponse
from django.utils import timezone
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAdminUser, IsAuthenticated
from rest_framework.response import Response

from .models import Activity, AllocationRun, Enrolment, Preference
from .serializers import ActivitySerializer, EnrolmentSerializer
from .services import allocate, booking, forecast, ical, recommend

MAX_WISHES = 5


def refusal(exc: booking.BookingError) -> Response:
    return Response({'error': exc.code, 'detail': str(exc)}, status=exc.http_status)


def not_found(message='Not found.') -> Response:
    return Response({'error': 'not_found', 'detail': message}, status=status.HTTP_404_NOT_FOUND)


def annotated_activities():
    return Activity.objects.select_related('classroom').annotate(
        waiting=Count('enrolments', filter=Q(enrolments__status=Enrolment.Status.WAITLISTED))
    )


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def activity_list(request):
    queryset = annotated_activities()
    day = request.query_params.get('day')
    if day:
        queryset = queryset.filter(day__iexact=day)
    return Response(ActivitySerializer(queryset, many=True).data)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def availability(request):
    """Compact figures the activity page polls to keep seat counts live."""
    rows = annotated_activities().filter(is_open=True)
    return Response([
        {'id': a.pk, 'capacity': a.capacity, 'free_seats': a.free_seats, 'waitlist_length': a.waiting}
        for a in rows
    ])


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def book_activity(request, pk):
    try:
        enrolment = booking.book(request.user, pk)
    except Activity.DoesNotExist:
        return not_found('Activity not found.')
    except booking.BookingError as exc:
        return refusal(exc)
    return Response(EnrolmentSerializer(enrolment).data, status=status.HTTP_201_CREATED)


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def cancel_enrolment(request, pk):
    try:
        enrolment, promoted = booking.cancel(pk, student=request.user)
    except Enrolment.DoesNotExist:
        return not_found('Enrolment not found.')
    data = EnrolmentSerializer(enrolment).data
    data['promoted_count'] = len(promoted)
    return Response(data)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def my_enrolments(request):
    rows = (
        Enrolment.objects.filter(student=request.user).exclude(status=Enrolment.Status.CANCELLED)
        .select_related('activity')
    )
    return Response(EnrolmentSerializer(rows, many=True).data)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def my_calendar(request):
    rows = Enrolment.objects.filter(
        student=request.user, status=Enrolment.Status.CONFIRMED
    ).select_related('activity', 'activity__classroom')
    try:
        weeks = max(1, min(int(request.query_params.get('weeks', 10)), 52))
    except ValueError:
        return Response({'error': 'invalid_weeks', 'detail': 'weeks must be a whole number.'}, status=400)
    text = ical.build_ics(rows, timezone.localdate(), weeks=weeks)
    response = HttpResponse(text, content_type='text/calendar; charset=utf-8')
    response['Content-Disposition'] = 'attachment; filename="my-activities.ics"'
    return response


def save_preferences(student, activity_ids):
    """Replace a student's ranked wishes. Returns an error message or None."""
    if not isinstance(activity_ids, list) or not all(isinstance(i, int) for i in activity_ids):
        return 'activity_ids must be a list of activity ids.'
    if len(activity_ids) != len(set(activity_ids)):
        return 'Each activity can only appear once.'
    if len(activity_ids) > MAX_WISHES:
        return f'You can rank at most {MAX_WISHES} activities.'
    found = set(Activity.objects.filter(pk__in=activity_ids, is_open=True).values_list('pk', flat=True))
    if found != set(activity_ids):
        return 'One or more activities do not exist or are closed.'
    with transaction.atomic():
        Preference.objects.filter(student=student).delete()
        Preference.objects.bulk_create(
            Preference(student=student, activity_id=activity_id, rank=rank)
            for rank, activity_id in enumerate(activity_ids, start=1)
        )
    return None


@api_view(['GET', 'PUT'])
@permission_classes([IsAuthenticated])
def preferences(request):
    if request.method == 'PUT':
        error = save_preferences(request.user, request.data.get('activity_ids'))
        if error:
            return Response({'error': 'invalid_preferences', 'detail': error}, status=400)
    wishes = Preference.objects.filter(student=request.user).select_related('activity').order_by('rank')
    return Response([{'rank': p.rank, 'activity_id': p.activity_id, 'name': p.activity.name} for p in wishes])


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def recommendations(request):
    try:
        k = max(1, min(int(request.query_params.get('k', 3)), 10))
    except ValueError:
        return Response({'error': 'invalid_k', 'detail': 'k must be a whole number.'}, status=400)
    return Response([
        {
            'activity': ActivitySerializer(item['activity']).data,
            'score': item['score'],
            'because': item['because'],
        }
        for item in recommend.recommend_for_student(request.user, k)
    ])


@api_view(['POST'])
@permission_classes([IsAdminUser])
def run_allocation(request):
    method = request.data.get('method', AllocationRun.Method.OPTIMAL)
    if method not in AllocationRun.Method.values:
        return Response({'error': 'invalid_method', 'detail': f'method must be one of {AllocationRun.Method.values}.'},
                        status=400)
    try:
        max_activities = int(request.data.get('max_activities', allocate.DEFAULT_MAX_ACTIVITIES))
    except (TypeError, ValueError):
        max_activities = 0
    if not 1 <= max_activities <= MAX_WISHES:
        return Response({'error': 'invalid_max_activities', 'detail': f'max_activities must be 1 to {MAX_WISHES}.'},
                        status=400)
    # bool('false') is True in Python, so read the flag explicitly. Applying an
    # allocation changes real bookings, so anything unclear is treated as a dry run.
    apply_result = request.data.get('apply') in (True, 'true', 'True', '1', 1)
    record, stats = allocate.run(method, max_activities, apply=apply_result, user=request.user)
    return Response({'run_id': record.pk, 'applied': record.applied, 'stats': stats}, status=status.HTTP_201_CREATED)


@api_view(['GET'])
@permission_classes([IsAdminUser])
def demand_forecast(request):
    try:
        horizon = max(1, min(int(request.query_params.get('weeks', 4)), 12))
    except ValueError:
        return Response({'error': 'invalid_weeks', 'detail': 'weeks must be a whole number.'}, status=400)
    rows = forecast.forecast_activities(horizon=horizon)
    return Response([
        {**{k: v for k, v in row.items() if k != 'activity'},
         'activity_id': row['activity'].pk, 'activity': row['activity'].name}
        for row in rows
    ])
