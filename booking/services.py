"""Room booking with an atomic conflict check.

The original views checked for an overlapping approved booking and then saved,
as two separate steps. Two requests arriving together could both pass the check
and both save, double booking the room. ``save_if_free`` does the check and the
save inside one transaction while holding a lock on the classroom row, so
concurrent requests for the same room take turns.

``select_for_update`` locks the row on PostgreSQL and MySQL. SQLite has no row
locks, so there it is the ``BEGIN IMMEDIATE`` transaction mode set in the
project settings that makes concurrent writers queue up.
"""
from django.db import transaction

from classroom.models import Classroom

from .models import Booking


def conflicting_bookings(booking: Booking):
    """Approved bookings that overlap ``booking`` in the same room on the same day."""
    return Booking.objects.filter(
        classroom=booking.classroom,
        date=booking.date,
        start_time__lt=booking.end_time,
        end_time__gt=booking.start_time,
        status='approved',
    ).exclude(pk=booking.pk)


def save_if_free(booking: Booking, status: str = None) -> bool:
    """Save ``booking`` unless the room is taken. Returns False when it is taken.

    ``status`` overrides the booking's status (for example auto-approving staff).
    """
    with transaction.atomic():
        Classroom.objects.select_for_update().filter(pk=booking.classroom_id).first()
        if conflicting_bookings(booking).exists():
            return False
        if status is not None:
            booking.status = status
        booking.save()
    return True
