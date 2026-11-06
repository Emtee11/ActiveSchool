from datetime import date, datetime, timedelta, timezone

DAYS = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']
RRULE_DAYS = ['MO', 'TU', 'WE', 'TH', 'FR', 'SA', 'SU']


def escape(text: str) -> str:
    return (
        str(text).replace('\\', '\\\\').replace(';', '\\;').replace(',', '\\,')
        .replace('\r\n', '\\n').replace('\n', '\\n')
    )


def fold(line: str) -> str:
    data = line.encode('utf-8')
    if len(data) <= 75:
        return line
    parts, current = [], b''
    for char in line:
        encoded = char.encode('utf-8')
        limit = 75 if not parts else 74
        if len(current) + len(encoded) > limit:
            parts.append(current)
            current = b''
        current += encoded
    parts.append(current)
    return '\r\n '.join(part.decode('utf-8') for part in parts)


def first_occurrence(start_from: date, day_name: str) -> date:
    offset = (DAYS.index(day_name) - start_from.weekday()) % 7
    return start_from + timedelta(days=offset)


def build_ics(enrolments, start_from: date, weeks: int = 10, now: datetime = None) -> str:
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
