from django.db import transaction

from classroom.models import Classroom

from .models import Booking


def conflicting_bookings(booking: Booking):
    return Booking.objects.filter(
        classroom=booking.classroom,
        date=booking.date,
        start_time__lt=booking.end_time,
        end_time__gt=booking.start_time,
        status='approved',
    ).exclude(pk=booking.pk)


def save_if_free(booking: Booking, status: str = None) -> bool:
    with transaction.atomic():
        # lock the room row so simultaneous requests take turns
        Classroom.objects.select_for_update().filter(pk=booking.classroom_id).first()
        if conflicting_bookings(booking).exists():
            return False
        if status is not None:
            booking.status = status
        booking.save()
    return True
