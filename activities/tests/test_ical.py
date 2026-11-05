"""Tests for the iCalendar (.ics) export."""
from datetime import date, datetime, timezone

from django.test import TestCase

from activities.services import booking, ical

from .helpers import make_activity, make_student

NOW = datetime(2026, 11, 2, 9, 30, 0, tzinfo=timezone.utc)


class EscapingTests(TestCase):
    def test_special_characters_are_escaped(self):
        self.assertEqual(ical.escape('a,b;c\\d'), 'a\\,b\\;c\\\\d')

    def test_newlines_become_literal_backslash_n(self):
        self.assertEqual(ical.escape('one\ntwo\r\nthree'), 'one\\ntwo\\nthree')


class FoldingTests(TestCase):
    def test_short_lines_are_left_alone(self):
        self.assertEqual(ical.fold('SUMMARY:Chess'), 'SUMMARY:Chess')

    def test_long_lines_are_folded_at_75_octets(self):
        folded = ical.fold('DESCRIPTION:' + 'x' * 200)
        parts = folded.split('\r\n ')
        self.assertGreater(len(parts), 1)
        self.assertLessEqual(len(parts[0].encode()), 75)
        self.assertTrue(all(len(p.encode()) <= 74 for p in parts[1:]))
        self.assertEqual(''.join(parts), 'DESCRIPTION:' + 'x' * 200)  # nothing lost

    def test_multibyte_characters_are_never_split(self):
        text = 'SUMMARY:' + 'é' * 100
        folded = ical.fold(text)
        self.assertEqual(folded.replace('\r\n ', ''), text)
        for part in folded.split('\r\n '):
            part.encode('utf-8').decode('utf-8')  # raises if a character was cut in half


class DateTests(TestCase):
    def test_first_occurrence_is_on_or_after_the_start_date(self):
        monday = date(2026, 11, 2)
        self.assertEqual(ical.first_occurrence(monday, 'Monday'), monday)
        self.assertEqual(ical.first_occurrence(monday, 'Wednesday'), date(2026, 11, 4))
        self.assertEqual(ical.first_occurrence(date(2026, 11, 4), 'Monday'), date(2026, 11, 9))


class BuildTests(TestCase):
    def setUp(self):
        self.activity = make_activity(name='Chess, club', day='Wednesday', start=(15, 30), end=(16, 30),
                                      description='Bring a board;\nall welcome')
        self.student = make_student('cal')
        self.enrolment = booking.book(self.student, self.activity.pk)

    def build(self, **kwargs):
        return ical.build_ics([self.enrolment], date(2026, 11, 2), now=NOW, **kwargs)

    def test_calendar_structure(self):
        text = self.build(weeks=8)
        self.assertTrue(text.startswith('BEGIN:VCALENDAR\r\n'))
        self.assertTrue(text.endswith('END:VCALENDAR\r\n'))
        self.assertIn('VERSION:2.0', text)
        self.assertEqual(text.count('BEGIN:VEVENT'), text.count('END:VEVENT'))

    def test_every_line_ends_with_crlf(self):
        text = self.build()
        self.assertNotIn('\n', text.replace('\r\n', ''))

    def test_event_has_weekly_recurrence_on_the_right_day_and_time(self):
        text = self.build(weeks=8)
        self.assertIn('DTSTART:20261104T153000', text)   # first Wednesday on or after 2 Nov
        self.assertIn('DTEND:20261104T163000', text)
        self.assertIn('RRULE:FREQ=WEEKLY;COUNT=8;BYDAY=WE', text)
        self.assertIn('DTSTAMP:20261102T093000Z', text)
        self.assertIn(f'UID:enrolment-{self.enrolment.pk}@activeschool', text)

    def test_text_fields_are_escaped(self):
        text = self.build()
        self.assertIn('SUMMARY:Chess\\, club', text)
        self.assertIn('DESCRIPTION:Bring a board\\;\\nall welcome', text)

    def test_location_appears_only_when_a_classroom_is_set(self):
        self.assertNotIn('LOCATION', self.build())
        from classroom.models import Block, Classroom
        room = Classroom.objects.create(name='Room 5', block=Block.objects.create(name='Main'))
        self.activity.classroom = room
        self.activity.save()
        self.enrolment.refresh_from_db()
        self.assertIn('LOCATION:Room 5', self.build())

    def test_no_enrolments_still_gives_a_valid_empty_calendar(self):
        text = ical.build_ics([], date(2026, 11, 2), now=NOW)
        self.assertNotIn('BEGIN:VEVENT', text)
        self.assertIn('END:VCALENDAR', text)
