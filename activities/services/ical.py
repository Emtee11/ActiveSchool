"""Export confirmed activities as an iCalendar (RFC 5545) file.

Each activity becomes one weekly recurring event, so a student can subscribe in
Google Calendar, Outlook or Apple Calendar. Times are written as floating local
times because an activity runs at the same wall-clock hour all year.
"""
from datetime import date, datetime, timedelta, timezone

DAYS = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']
RRULE_DAYS = ['MO', 'TU', 'WE', 'TH', 'FR', 'SA', 'SU']


def escape(text: str) -> str:
    """Escape TEXT values as required by RFC 5545 section 3.3.11."""
    return (
        str(text).replace('\\', '\\\\').replace(';', '\\;').replace(',', '\\,')
        .replace('\r\n', '\\n').replace('\n', '\\n')
    )


def fold(line: str) -> str:
    """Wrap a content line at 75 octets, continuing with a leading space."""
    data = line.encode('utf-8')
    if len(data) <= 75:
        return line
    parts, current = [], b''
    for char in line:
        encoded = char.encode('utf-8')
        limit = 75 if not parts else 74  # continuation lines start with a space
        if len(current) + len(encoded) > limit:
            parts.append(current)
            current = b''
        current += encoded
    parts.append(current)
    return '\r\n '.join(part.decode('utf-8') for part in parts)


def first_occurrence(start_from: date, day_name: str) -> date:
    """The first date on or after ``start_from`` that falls on ``day_name``."""
    offset = (DAYS.index(day_name) - start_from.weekday()) % 7
    return start_from + timedelta(days=offset)


def build_ics(enrolments, start_from: date, weeks: int = 10, now: datetime = None) -> str:
    """Build the calendar text for the given confirmed enrolments."""
    stamp = (now or datetime.now(timezone.utc)).strftime('%Y%m%dT%H%M%SZ')
    lines = [
        'BEGIN:VCALENDAR',
        'VERSION:2.0',
        'PRODID:-//ActiveSchool//Activity Booking//EN',
        'CALSCALE:GREGORIAN',
        'METHOD:PUBLISH',
    ]
    for enrolment in enrolments:
        activity = enrolment.activity
        day = first_occurrence(start_from, activity.day)
        begins = datetime.combine(day, activity.start_time)
        ends = datetime.combine(day, activity.end_time)
        lines += [
            'BEGIN:VEVENT',
            f'UID:enrolment-{enrolment.pk}@activeschool',
            f'DTSTAMP:{stamp}',
            f'DTSTART:{begins:%Y%m%dT%H%M%S}',
            f'DTEND:{ends:%Y%m%dT%H%M%S}',
            f'RRULE:FREQ=WEEKLY;COUNT={weeks};BYDAY={RRULE_DAYS[DAYS.index(activity.day)]}',
            f'SUMMARY:{escape(activity.name)}',
        ]
        if activity.classroom_id:
            lines.append(f'LOCATION:{escape(activity.classroom.name)}')
        if activity.description:
            lines.append(f'DESCRIPTION:{escape(activity.description)}')
        lines.append('END:VEVENT')
    lines.append('END:VCALENDAR')
    return '\r\n'.join(fold(line) for line in lines) + '\r\n'
