from django.contrib import admin, messages

from .models import Activity, AllocationRun, Enrolment, Preference
from .services import booking


@admin.register(Activity)
class ActivityAdmin(admin.ModelAdmin):
    list_display = ('name', 'day', 'start_time', 'end_time', 'capacity', 'seats_taken', 'is_open')
    list_filter = ('day', 'is_open')
    search_fields = ('name',)
    readonly_fields = ('seats_taken',)

    def save_model(self, request, obj, form, change):
        if not change:
            super().save_model(request, obj, form, change)
            return
        # A normal save() writes every column, including seats_taken, from the
        # copy loaded when the form opened. A booking made in between would be
        # overwritten and a place sold twice. So the counter is never written
        # here, and capacity goes through the service that checks it atomically.
        skipped = {'id', 'seats_taken', 'created_at', 'capacity'}
        obj.save(update_fields=[f.name for f in obj._meta.concrete_fields if f.name not in skipped])
        if 'capacity' in form.changed_data:
            try:
                promoted = booking.set_capacity(obj, obj.capacity)
            except booking.BookingError as exc:
                self.message_user(request, f'Capacity not changed: {exc}', messages.ERROR)
                return
            if promoted:
                self.message_user(request, f'{len(promoted)} waiting student(s) promoted.', messages.INFO)


@admin.register(Enrolment)
class EnrolmentAdmin(admin.ModelAdmin):
    list_display = ('student', 'activity', 'status', 'source', 'created_at')
    list_filter = ('status', 'source')
    search_fields = ('student__username', 'activity__name')


@admin.register(Preference)
class PreferenceAdmin(admin.ModelAdmin):
    list_display = ('student', 'rank', 'activity')


@admin.register(AllocationRun)
class AllocationRunAdmin(admin.ModelAdmin):
    list_display = ('created_at', 'method', 'applied', 'students_assigned', 'first_choice_rate', 'solver_status')
    readonly_fields = [f.name for f in AllocationRun._meta.fields]

    def has_add_permission(self, request):
        return False
