"""Weekly demand forecasting so staff can add sessions before a waiting list forms.

The series is "new booking requests per week" for one activity. Several small,
well understood models compete and the one with the lowest rolling-origin
(one step ahead) error wins:

* naive              : next week equals last week
* moving average     : mean of the last three weeks
* simple exponential smoothing (several smoothing weights)
* Holt damped trend  : level plus a trend that fades out over time

The naive error is always reported next to the winner's, because a forecast is
only worth using if it beats "same as last week". Short series are flagged as
low confidence instead of pretending to be precise.
"""
from dataclasses import dataclass

MIN_POINTS_FOR_SELECTION = 6
MOVING_AVERAGE_WINDOW = 3


@dataclass(frozen=True)
class Forecast:
    method: str
    values: tuple  # predicted requests for each of the next weeks
    mae: float  # backtest error of the chosen method (None when too little data)
    baseline_mae: float  # backtest error of the naive method
    low_confidence: bool

    @property
    def total(self) -> float:
        return round(sum(self.values), 2)


def _floor(values):
    return [max(0.0, float(v)) for v in values]


def naive(series, horizon):
    return _floor([series[-1]] * horizon)


def moving_average(series, horizon, window=MOVING_AVERAGE_WINDOW):
    tail = series[-window:]
    return _floor([sum(tail) / len(tail)] * horizon)


def exponential_smoothing(series, horizon, alpha):
    level = series[0]
    for value in series[1:]:
        level = alpha * value + (1 - alpha) * level
    return _floor([level] * horizon)


def holt_damped(series, horizon, alpha, beta, phi=0.9):
    level, trend = series[0], (series[1] - series[0]) if len(series) > 1 else 0.0
    for value in series[1:]:
        previous = level
        level = alpha * value + (1 - alpha) * (previous + phi * trend)
        trend = beta * (level - previous) + (1 - beta) * phi * trend
    out, damp = [], 0.0
    for step in range(1, horizon + 1):
        damp += phi ** step
        out.append(level + damp * trend)
    return _floor(out)


def _candidates():
    models = {
        'naive': naive,
        'moving average': moving_average,
    }
    for alpha in (0.2, 0.4, 0.6, 0.8):
        models[f'exponential smoothing (alpha {alpha})'] = (
            lambda s, h, a=alpha: exponential_smoothing(s, h, a)
        )
    for alpha in (0.3, 0.6):
        for beta in (0.1, 0.3):
            models[f'damped trend (alpha {alpha}, beta {beta})'] = (
                lambda s, h, a=alpha, b=beta: holt_damped(s, h, a, b)
            )
    return models


def one_step_mae(model, series, start: int) -> float:
    """Mean absolute error of predicting each point from the points before it."""
    errors = [abs(series[t] - model(series[:t], 1)[0]) for t in range(start, len(series))]
    return sum(errors) / len(errors)


def select_model(series):
    """Pick the candidate with the lowest rolling one-step error.

    Returns ``(name, function, mae, naive_mae)``.
    """
    start = max(3, len(series) // 2)
    models = _candidates()
    scored = {name: one_step_mae(fn, series, start) for name, fn in models.items()}
    best = min(scored, key=lambda name: (scored[name], name))
    return best, models[best], scored[best], scored['naive']


def forecast_demand(series, horizon: int = 4) -> Forecast:
    """Forecast the next ``horizon`` weeks of requests from a weekly series."""
    series = [float(v) for v in series]
    if not series:
        return Forecast('no data', tuple([0.0] * horizon), None, None, True)
    if len(series) < MIN_POINTS_FOR_SELECTION:
        return Forecast('moving average', tuple(moving_average(series, horizon)), None, None, True)
    name, model, mae, naive_mae = select_model(series)
    return Forecast(name, tuple(round(v, 2) for v in model(series, horizon)), round(mae, 3),
                    round(naive_mae, 3), False)


# --- database layer -------------------------------------------------------

def weekly_demand(activity, today=None) -> list:
    """Booking requests per completed week, oldest first, gaps filled with zero."""
    from datetime import timedelta

    from django.utils import timezone

    from ..models import Enrolment

    today = today or timezone.localdate()
    this_monday = today - timedelta(days=today.weekday())
    stamps = Enrolment.objects.filter(activity=activity).values_list('created_at', flat=True)
    counts = {}
    for stamp in stamps:
        day = timezone.localtime(stamp).date() if timezone.is_aware(stamp) else stamp.date()
        monday = day - timedelta(days=day.weekday())
        if monday < this_monday:  # the current week is incomplete, so leave it out
            counts[monday] = counts.get(monday, 0) + 1
    if not counts:
        return []
    first = min(counts)
    weeks = (this_monday - first).days // 7
    return [counts.get(first + timedelta(weeks=i), 0) for i in range(weeks)]


def forecast_activities(horizon: int = 4, today=None) -> list:
    """One row per open activity: expected requests against free places."""
    from ..models import Activity

    rows = []
    for activity in Activity.objects.filter(is_open=True):
        series = weekly_demand(activity, today=today)
        result = forecast_demand(series, horizon)
        shortfall = round(result.total - activity.free_seats, 2)
        rows.append({
            'activity': activity,
            'weeks_of_history': len(series),
            'expected_requests': result.total,
            'free_seats': activity.free_seats,
            'shortfall': shortfall,
            'suggest_extra_session': shortfall > 0 and not result.low_confidence,
            'method': result.method,
            'mae': result.mae,
            'baseline_mae': result.baseline_mae,
            'low_confidence': result.low_confidence,
        })
    rows.sort(key=lambda row: (-row['shortfall'], row['activity'].name))
    return rows
