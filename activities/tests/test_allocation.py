"""Tests for the allocation algorithm (pure) and for applying it to the database."""
from collections import Counter
from datetime import time

from django.test import SimpleTestCase, TestCase

from activities.models import Activity, AllocationRun, Enrolment, Preference
from activities.services import allocate, allocation, booking
from activities.synthetic import make_allocation_problem

from .helpers import confirmed, make_activity, make_student, waitlisted

MON_1500 = ('Monday', time(15, 0), time(16, 0))
MON_1530 = ('Monday', time(15, 30), time(16, 30))  # overlaps MON_1500
TUE_1500 = ('Tuesday', time(15, 0), time(16, 0))


def spec(activity_id, capacity, slot=TUE_1500):
    return allocation.ActivitySpec(activity_id, capacity, *slot)


def total_score(result, students):
    return allocation.summarise(result, students)['satisfaction_percent']


class FcfsTests(SimpleTestCase):
    def test_serves_students_in_order_taking_the_best_free_option(self):
        activities = {1: spec(1, 1), 2: spec(2, 5, MON_1500)}
        students = [allocation.StudentSpec(10, (1, 2)), allocation.StudentSpec(11, (1, 2))]
        result = allocation.allocate_fcfs(students, activities)
        self.assertEqual(result.assignments, {10: [1], 11: [2]})

    def test_a_student_left_without_any_option_gets_nothing(self):
        activities = {1: spec(1, 1)}
        students = [allocation.StudentSpec(10, (1,)), allocation.StudentSpec(11, (1,))]
        self.assertEqual(allocation.allocate_fcfs(students, activities).assignments, {10: [1]})

    def test_respects_slots_and_skips_clashing_activities(self):
        activities = {1: spec(1, 5, MON_1500), 2: spec(2, 5, MON_1530), 3: spec(3, 5, TUE_1500)}
        students = [allocation.StudentSpec(10, (1, 2, 3), slots=2)]
        self.assertEqual(allocation.allocate_fcfs(students, activities).assignments, {10: [1, 3]})

    def test_ignores_unknown_activities(self):
        students = [allocation.StudentSpec(10, (99,))]
        self.assertEqual(allocation.allocate_fcfs(students, {}).assignments, {})


class OptimalTests(SimpleTestCase):
    def test_beats_fcfs_when_order_of_arrival_hurts(self):
        # Alice arrives first and takes Chess, leaving Bob (who only wants Chess) with nothing.
        activities = {1: spec(1, 1, MON_1500), 2: spec(2, 1, TUE_1500)}
        students = [allocation.StudentSpec(10, (1, 2)), allocation.StudentSpec(11, (1,))]

        fcfs = allocation.allocate_fcfs(students, activities)
        optimal = allocation.allocate_optimal(students, activities)

        self.assertEqual(fcfs.assignments, {10: [1]})
        self.assertEqual(optimal.assignments, {10: [2], 11: [1]})
        self.assertEqual(optimal.status, 'OPTIMAL')

    def test_coverage_is_more_important_than_first_choices(self):
        # Giving Cara her first choice would leave Dev with nothing; coverage wins.
        activities = {1: spec(1, 1, MON_1500), 2: spec(2, 1, TUE_1500)}
        students = [allocation.StudentSpec(10, (1, 2)), allocation.StudentSpec(11, (1,))]
        stats = allocation.summarise(allocation.allocate_optimal(students, activities), students)
        self.assertEqual(stats['coverage_percent'], 100.0)

    def test_never_exceeds_capacity(self):
        activities = {1: spec(1, 2)}
        students = [allocation.StudentSpec(i, (1,)) for i in range(10)]
        result = allocation.allocate_optimal(students, activities)
        self.assertEqual(sum(len(v) for v in result.assignments.values()), 2)

    def test_never_gives_a_student_clashing_activities(self):
        activities = {1: spec(1, 5, MON_1500), 2: spec(2, 5, MON_1530)}
        students = [allocation.StudentSpec(10, (1, 2), slots=2)]
        result = allocation.allocate_optimal(students, activities)
        self.assertEqual(len(result.assignments[10]), 1)

    def test_gives_two_non_clashing_activities_when_allowed(self):
        activities = {1: spec(1, 5, MON_1500), 2: spec(2, 5, TUE_1500)}
        students = [allocation.StudentSpec(10, (1, 2), slots=2)]
        self.assertEqual(sorted(allocation.allocate_optimal(students, activities).assignments[10]), [1, 2])

    def test_ignores_activities_that_have_no_places(self):
        activities = {1: spec(1, 0), 2: spec(2, 3, MON_1500)}
        students = [allocation.StudentSpec(10, (1, 2))]
        self.assertEqual(allocation.allocate_optimal(students, activities).assignments, {10: [2]})

    def test_empty_problem_returns_empty_allocation(self):
        result = allocation.allocate_optimal([], {})
        self.assertEqual(result.assignments, {})

    def test_result_is_reproducible(self):
        students, activities = make_allocation_problem(60, seed=3)
        first = allocation.allocate_optimal(students, activities)
        second = allocation.allocate_optimal(students, activities)
        self.assertEqual(first.assignments, second.assignments)

    def test_falls_back_to_fcfs_when_the_solver_gives_up(self):
        from unittest import mock

        from ortools.sat.python import cp_model

        activities = {1: spec(1, 1)}
        students = [allocation.StudentSpec(10, (1,))]
        with mock.patch.object(cp_model.CpSolver, 'Solve', return_value=cp_model.UNKNOWN):
            result = allocation.allocate_optimal(students, activities)
        self.assertEqual(result.status, allocation.STATUS_FALLBACK)
        self.assertEqual(result.assignments, {10: [1]})


class RandomisedPropertyTests(SimpleTestCase):
    """For many random cohorts the solver must obey every rule and never lose to FCFS."""

    def test_rules_hold_and_optimal_is_never_worse_than_fcfs(self):
        for seed in range(12):
            for slots in (1, 2):
                students, activities = make_allocation_problem(40, seed=seed, slots=slots)
                fcfs = allocation.allocate_fcfs(students, activities)
                optimal = allocation.allocate_optimal(students, activities)
                self.assertEqual(optimal.status, 'OPTIMAL', (seed, slots))
                for result in (fcfs, optimal):
                    self.assert_valid(result, students, activities)
                f, o = allocation.summarise(fcfs, students), allocation.summarise(optimal, students)
                self.assertGreaterEqual(o['coverage_percent'], f['coverage_percent'], (seed, slots))
                if o['coverage_percent'] == f['coverage_percent']:
                    self.assertGreaterEqual(o['satisfaction_percent'], f['satisfaction_percent'], (seed, slots))

    def assert_valid(self, result, students, activities):
        by_id = {s.id: s for s in students}
        load = Counter()
        for student_id, chosen in result.assignments.items():
            student = by_id[student_id]
            self.assertLessEqual(len(chosen), student.slots)
            self.assertEqual(len(chosen), len(set(chosen)))
            for activity_id in chosen:
                self.assertIn(activity_id, student.preferences)
                load[activity_id] += 1
            for i, first in enumerate(chosen):
                for second in chosen[i + 1:]:
                    self.assertFalse(activities[first].clashes_with(activities[second]))
        for activity_id, used in load.items():
            self.assertLessEqual(used, activities[activity_id].capacity)


class SummariseTests(SimpleTestCase):
    def test_metrics_for_a_known_allocation(self):
        students = [allocation.StudentSpec(1, (1, 2)), allocation.StudentSpec(2, (1, 2)),
                    allocation.StudentSpec(3, (1, 2))]
        result = allocation.Allocation('x', {1: [1], 2: [2]}, 'OK', 5.0)  # student 3 gets nothing
        stats = allocation.summarise(result, students)
        self.assertEqual(stats['students_considered'], 3)
        self.assertEqual(stats['students_assigned'], 2)
        self.assertEqual(stats['unassigned_students'], 1)
        self.assertEqual(stats['coverage_percent'], 66.67)
        self.assertEqual(stats['first_choice_rate'], 33.33)
        self.assertEqual(stats['mean_rank'], 1.5)
        # scores: rank 1 is worth 2, rank 2 is worth 1 -> 3 of a possible 6
        self.assertEqual(stats['satisfaction_percent'], 50.0)

    def test_empty_cohort_does_not_divide_by_zero(self):
        stats = allocation.summarise(allocation.Allocation('x', {}, 'OK', 0.0), [])
        self.assertEqual(stats['coverage_percent'], 0.0)
        self.assertIsNone(stats['mean_rank'])


class AllocateServiceTests(TestCase):
    """The database side: building the problem and applying the result."""

    def setUp(self):
        self.chess = make_activity(name='Chess', capacity=1, start=(15, 0), end=(16, 0))
        self.art = make_activity(name='Art', capacity=2, day='Tuesday')
        self.alice, self.bob, self.cara = (make_student(n) for n in ('alice', 'bob', 'cara'))

    def wish(self, student, *activities):
        for rank, activity in enumerate(activities, start=1):
            Preference.objects.create(student=student, activity=activity, rank=rank)

    def test_preview_changes_nothing_but_records_the_run(self):
        self.wish(self.alice, self.chess, self.art)
        record, stats = allocate.run('optimal', apply=False)
        self.assertFalse(record.applied)
        self.assertEqual(Enrolment.objects.count(), 0)
        self.assertEqual(record.students_assigned, stats['students_assigned'])
        self.assertEqual(AllocationRun.objects.count(), 1)

    def test_apply_creates_confirmed_places_from_allocation(self):
        self.wish(self.alice, self.chess)
        self.wish(self.bob, self.art)
        allocate.run('optimal', apply=True)
        self.assertEqual(confirmed(self.chess).get().source, Enrolment.Source.ALLOCATION)
        self.assertEqual(Activity.objects.get(pk=self.chess.pk).seats_taken, 1)
        self.assertEqual(Activity.objects.get(pk=self.art.pk).seats_taken, 1)
        self.assertEqual(booking.audit_seats(), [])

    def test_optimal_places_everyone_where_arrival_order_would_not(self):
        self.wish(self.alice, self.chess, self.art)   # arrives first, would take Chess
        self.wish(self.bob, self.chess)               # only wants Chess
        allocate.run('optimal', max_activities=1, apply=True)
        self.assertTrue(confirmed(self.chess).filter(student=self.bob).exists())
        self.assertTrue(confirmed(self.art).filter(student=self.alice).exists())

    def test_students_nobody_can_place_join_the_waiting_list_for_their_favourite(self):
        self.wish(self.alice, self.chess)
        self.wish(self.bob, self.chess)
        allocate.run('optimal', max_activities=1, apply=True)
        self.assertEqual(confirmed(self.chess).count(), 1)
        self.assertEqual(waitlisted(self.chess).count(), 1)

    def test_respects_year_group_eligibility(self):
        senior = make_activity(name='Senior club', min_year=11, max_year=13, day='Wednesday')
        self.wish(self.alice, senior)  # alice is in year 9
        record, _ = allocate.run('optimal', apply=True)
        self.assertEqual(record.students_considered, 0)
        self.assertEqual(Enrolment.objects.count(), 0)

    def test_existing_places_reduce_what_a_student_can_still_receive(self):
        booking.book(self.alice, self.art.pk)
        self.wish(self.alice, self.chess)
        record, _ = allocate.run('optimal', max_activities=1, apply=True)
        self.assertEqual(record.students_considered, 0)  # her one place is already used

    def test_wishes_that_clash_with_a_confirmed_place_are_dropped(self):
        booking.book(self.alice, self.chess.pk)
        overlapping = make_activity(name='Robotics', start=(15, 30), end=(16, 30), capacity=3)
        self.wish(self.alice, overlapping)
        record, _ = allocate.run('optimal', max_activities=2, apply=True)
        self.assertEqual(record.students_considered, 0)

    def test_running_twice_does_not_duplicate_places(self):
        self.wish(self.alice, self.art)
        allocate.run('optimal', apply=True)
        allocate.run('optimal', apply=True)
        self.assertEqual(Enrolment.objects.filter(student=self.alice).count(), 1)

    def test_fcfs_method_is_recorded(self):
        self.wish(self.alice, self.art)
        record, stats = allocate.run('fcfs', apply=False)
        self.assertEqual(record.method, AllocationRun.Method.FCFS)
        self.assertEqual(stats['solver_status'], allocation.STATUS_FCFS)

    def test_closed_and_full_activities_are_not_offered(self):
        closed = make_activity(name='Closed', is_open=False, day='Friday')
        self.wish(self.alice, closed)
        record, _ = allocate.run('optimal', apply=True)
        self.assertEqual(record.students_assigned, 0)
