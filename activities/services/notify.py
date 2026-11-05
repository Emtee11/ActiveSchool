"""Email notifications. A failing mail server must never break a booking."""
import logging

from django.conf import settings
from django.core.mail import send_mail

logger = logging.getLogger(__name__)


def _send(user, subject: str, body: str) -> bool:
    if not user.email:
        return False
    try:
        send_mail(subject, body, settings.DEFAULT_FROM_EMAIL, [user.email])
    except Exception:  # delivery problems are logged, never raised
        logger.exception('Could not send "%s" to user %s', subject, user.pk)
        return False
    return True


def booking_result(enrolment) -> bool:
    activity = enrolment.activity
    if enrolment.status == enrolment.Status.CONFIRMED:
        subject = f'Your place on {activity.name} is confirmed'
        body = (
            f'Hello {enrolment.student.get_username()},\n\n'
            f'You have a place on {activity.name} every {activity.day} '
            f'from {activity.start_time:%H:%M} to {activity.end_time:%H:%M}.\n'
        )
    else:
        subject = f'You are on the waiting list for {activity.name}'
        body = (
            f'Hello {enrolment.student.get_username()},\n\n'
            f'{activity.name} is full. You are number {enrolment.waitlist_position} '
            'on the waiting list and will be told if a place opens.\n'
        )
    return _send(enrolment.student, subject, body)


def promoted(enrolments) -> int:
    """Tell students a waiting list place has become a confirmed one."""
    sent = 0
    for enrolment in enrolments:
        activity = enrolment.activity
        body = (
            f'Hello {enrolment.student.get_username()},\n\n'
            f'Good news: a place has opened and you are now confirmed for {activity.name} '
            f'every {activity.day} from {activity.start_time:%H:%M} to {activity.end_time:%H:%M}.\n'
        )
        sent += _send(enrolment.student, f'A place opened on {activity.name}', body)
    return sent
