"""Tests for recommendations, demand forecasting and the synthetic data they are measured on."""
from datetime import date, datetime, time, timedelta

import numpy as np
from django.test import SimpleTestCase, TestCase
from django.utils import timezone

from activities import synthetic
from activities.models import Enrolment
from activities.services import booking, forecast, recommend

from .helpers import make_activity, make_student


class SimilarityTests(SimpleTestCase):
    history = {1: {1, 2}, 2: {1, 2}, 3: {1, 3}, 4: {3}}

    def test_similarity_is_symmetric_with_a_zero_diagonal(self):
        sims = recommend.similarity(self.history, [1, 2, 3])
        np.testing.assert_allclose(sims, sims.T)
        np.testing.assert_allclose(np.diag(sims), 0)

    def test_activities_joined_by_the_same_students_are_most_similar(self):
        sims = recommend.similarity({1: {1, 2}, 2: {1, 2}, 3: {3}}, [1, 2, 3])
        self.assertAlmostEqual(sims[0, 1], 1.0)
        self.assertAlmostEqual(sims[0, 2], 0.0)

    def test_activity_nobody_joined_has_zero_similarity_without_error(self):
        sims = recommend.similarity({1: {1}}, [1, 2])
        self.assertEqual(sims[0, 1], 0.0)


class RecommendTests(SimpleTestCase):
    def test_suggests_the_activity_that_similar_students_joined(self):
        history = {1: {1, 2}, 2: {1, 2}, 3: {1, 2}, 4: {1}, 5: {3}, 6: {3}}
        top = recommend.recommend(history, 4, candidates={2, 3}, k=2)
        self.assertEqual(top[0].activity_id, 2)
        self.assertEqual(top[0].because, (1,))
        self.assertGreater(top[0].score, top[1].score)

    def test_cold_start_falls_back_to_popularity(self):
        history = {1: {1}, 2: {1}, 3: {2}}
        top = recommend.recommend(history, 99, candidates={1, 2}, k=2)
        self.assertEqual([r.activity_id for r in top], [1, 2])
        self.assertEqual(top[0].because, ())

    def test_only_candidates_are_returned(self):
        history = {1: {1, 2, 3}, 2: {1, 2, 3}}
        top = recommend.recommend(history, 1, candidates={2}, k=5)
        self.assertEqual([r.activity_id for r in top], [2])

    def test_no_candidates_gives_no_recommendations(self):
        self.assertEqual(recommend.recommend({1: {1}}, 1, candidates=set()), [])

    def test_result_is_deterministic(self):
        history = synthetic.make_history(80, seed=2)
        a = recommend.recommend(history, 5, candidates=set(range(1, 13)), k=4)
        b = recommend.recommend(history, 5, candidates=set(range(1, 13)), k=4)
        self.assertEqual(a, b)

    def test_model_beats_the_popularity_baseline_when_students_have_interests(self):
        report = recommend.evaluate_leave_one_out(synthetic.make_history(300, seed=1), k=3, seed=1)
        self.assertGreater(report['students_evaluated'], 200)
        self.assertGreater(report['model_hit_rate'], report['popularity_hit_rate'] + 15)

    def test_evaluation_skips_students_with_a_single_activity(self):
        report = recommend.evaluate_leave_one_out({1: {1}, 2: {2}}, k=1)
        self.assertEqual(report['students_evaluated'], 0)
        self.assertEqual(report['model_hit_rate'], 0.0)


class RecommendForStudentTests(TestCase):
    def test_only_actionable_activities_are_suggested(self):
        chess = make_activity(name='Chess', start=(15, 0), end=(16, 0), capacity=9)
        clash = make_activity(name='Clash', start=(15, 30), end=(16, 30), capacity=9)
        senior = make_activity(name='Senior', day='Tuesday', min_year=12, max_year=13)
        shut = make_activity(name='Shut', day='Wednesday', is_open=False)
        free = make_activity(name='Free', day='Thursday', capacity=9)
        me, others = make_student('me'), [make_student(f'o{i}') for i in range(3)]
        booking.book(me, chess.pk)
        for student in others:
            booking.book(student, clash.pk)  # popular, but overlaps Chess, which I attend
            booking.book(student, free.pk)

        names = [item['activity'].name for item in recommend.recommend_for_student(me, k=10)]

        self.assertEqual(names, ['Free'])
        for hidden in (clash, senior, shut, chess):
            self.assertNotIn(hidden.name, names)

    def test_suggestion_explains_why(self):
        chess = make_activity(name='Chess', capacity=9)
        go = make_activity(name='Go', day='Tuesday', capacity=9)
        me, friend = make_student('me'), make_student('friend')
        booking.book(me, chess.pk)
        booking.book(friend, chess.pk)
        booking.book(friend, go.pk)
        [item] = recommend.recommend_for_student(me, k=3)
        self.assertEqual(item['because'], ['Chess'])


class ForecastModelTests(SimpleTestCase):
    def test_flat_series_forecasts_the_same_level(self):
        for model in (forecast.naive, forecast.moving_average):
            self.assertEqual(model([5, 5, 5, 5], 3), [5.0, 5.0, 5.0])
        self.assertAlmostEqual(forecast.exponential_smoothing([5] * 6, 2, 0.5)[0], 5.0)

    def test_naive_repeats_the_last_value(self):
        self.assertEqual(forecast.naive([1, 2, 9], 2), [9.0, 9.0])

    def test_moving_average_uses_the_last_three_weeks(self):
        self.assertEqual(forecast.moving_average([100, 3, 6, 9], 1), [6.0])

    def test_damped_trend_continues_a_rising_series_but_flattens(self):
        series = [2, 4, 6, 8, 10, 12, 14]
        out = forecast.holt_damped(series, 6, alpha=0.6, beta=0.3)
        self.assertGreater(out[0], series[-1] - 1)
        gaps = np.diff(out)
        self.assertTrue(all(gaps[i + 1] <= gaps[i] + 1e-9 for i in range(len(gaps) - 1)))  # damping

    def test_forecasts_never_go_below_zero(self):
        out = forecast.holt_damped([20, 10, 5, 2, 1, 0, 0], 8, alpha=0.6, beta=0.3)
        self.assertTrue(all(v >= 0 for v in out))

    def test_selection_prefers_a_trend_model_on_a_clear_trend(self):
        name, _, mae, naive_mae = forecast.select_model([float(i * 2) for i in range(20)])
        self.assertLess(mae, naive_mae)
        self.assertIn('trend', name)

    def test_selection_is_never_worse_than_naive_on_its_own_backtest(self):
        for seed in range(10):
            _, _, mae, naive_mae = forecast.select_model(synthetic.make_weekly_series(40, seed=seed))
            self.assertLessEqual(mae, naive_mae + 1e-9)

    def test_forecast_demand_reports_error_and_baseline(self):
        result = forecast.forecast_demand(synthetic.make_weekly_series(40, seed=1), horizon=4)
        self.assertEqual(len(result.values), 4)
        self.assertFalse(result.low_confidence)
        self.assertIsNotNone(result.mae)
        self.assertIsNotNone(result.baseline_mae)
        self.assertAlmostEqual(result.total, sum(result.values), places=1)

    def test_short_history_is_flagged_low_confidence(self):
        result = forecast.forecast_demand([3, 4, 5], horizon=2)
        self.assertTrue(result.low_confidence)
        self.assertIsNone(result.mae)
        self.assertEqual(len(result.values), 2)

    def test_no_history_forecasts_zero(self):
        result = forecast.forecast_demand([], horizon=3)
        self.assertEqual(result.values, (0.0, 0.0, 0.0))
        self.assertTrue(result.low_confidence)


class WeeklyDemandTests(TestCase):
    today = date(2026, 11, 11)  # a Wednesday; this week began on Monday 9 November

    def stamp(self, day):
        return timezone.make_aware(datetime.combine(day, time(10, 0)))

    def add(self, activity, day, n=1):
        rows = Enrolment.objects.bulk_create(
            Enrolment(activity=activity, student=make_student(f'{activity.pk}-{day}-{i}'), status='cancelled')
            for i in range(n)
        )
        Enrolment.objects.filter(pk__in=[r.pk for r in rows]).update(created_at=self.stamp(day))

    def test_series_counts_requests_per_completed_week_with_gaps_filled(self):
        activity = make_activity()
        self.add(activity, date(2026, 10, 19), 3)   # week of 19 Oct
        self.add(activity, date(2026, 11, 3), 2)    # week of 2 Nov (26 Oct week has none)
        self.add(activity, date(2026, 11, 10), 9)   # current week: excluded
        self.assertEqual(forecast.weekly_demand(activity, today=self.today), [3, 0, 2])

    def test_no_history_gives_an_empty_series(self):
        self.assertEqual(forecast.weekly_demand(make_activity(), today=self.today), [])

    def test_activities_likely_to_fill_are_flagged(self):
        busy, quiet = make_activity(name='Busy', capacity=4), make_activity(name='Quiet', capacity=50)
        monday = self.today - timedelta(days=self.today.weekday())
        for week in range(1, 13):
            self.add(busy, monday - timedelta(weeks=week), 6)
            self.add(quiet, monday - timedelta(weeks=week), 1)
        rows = {r['activity'].name: r for r in forecast.forecast_activities(today=self.today)}
        self.assertTrue(rows['Busy']['suggest_extra_session'])
        self.assertGreater(rows['Busy']['shortfall'], 0)
        self.assertFalse(rows['Quiet']['suggest_extra_session'])

    def test_activity_with_little_history_is_not_flagged(self):
        activity = make_activity(capacity=1)
        self.add(activity, date(2026, 11, 3), 20)
        [row] = forecast.forecast_activities(today=self.today)
        self.assertTrue(row['low_confidence'])
        self.assertFalse(row['suggest_extra_session'])


class SyntheticDataTests(SimpleTestCase):
    def test_generators_are_reproducible_by_seed(self):
        self.assertEqual(synthetic.make_weekly_series(30, seed=5), synthetic.make_weekly_series(30, seed=5))
        self.assertEqual(synthetic.make_history(40, seed=5), synthetic.make_history(40, seed=5))
        a, _ = synthetic.make_allocation_problem(40, seed=5)
        b, _ = synthetic.make_allocation_problem(40, seed=5)
        self.assertEqual(a, b)
        self.assertNotEqual(synthetic.make_weekly_series(30, seed=5), synthetic.make_weekly_series(30, seed=6))

    def test_allocation_problem_is_oversubscribed_where_it_should_be(self):
        students, activities = synthetic.make_allocation_problem(200, seed=1)
        demand = {}
        for s in students:
            demand[s.preferences[0]] = demand.get(s.preferences[0], 0) + 1
        self.assertTrue(any(demand.get(a, 0) > spec.capacity for a, spec in activities.items()))
        self.assertEqual(len({s.id for s in students}), 200)
        self.assertTrue(all(len(set(s.preferences)) == len(s.preferences) for s in students))

    def test_some_activities_genuinely_clash(self):
        _, activities = synthetic.make_allocation_problem(50, seed=1)
        specs = list(activities.values())
        self.assertTrue(any(a.clashes_with(b) for i, a in enumerate(specs) for b in specs[i + 1:]))
