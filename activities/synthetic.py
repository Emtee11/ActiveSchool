"""Reproducible SYNTHETIC data for demos, benchmarks and tests.

None of this is real student data. Every generator takes a seed, so a result
quoted in the report can be reproduced exactly. The generators plant realistic
structure on purpose (a few very popular activities, students who mostly stay in
their favourite category, demand that grows and peaks at term start). Results
measured on this data show how the methods behave when such structure exists;
they are not a claim about any particular school.
"""
from datetime import time

import numpy as np

from .services.allocation import ActivitySpec, StudentSpec

WEEKDAYS = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday']
# The third slot overlaps the first two, so some activities genuinely clash.
SLOTS = [((15, 30), (16, 30)), ((16, 30), (17, 30)), ((15, 45), (16, 45))]

CATALOGUE = [
    ('Football', 'sport'), ('Netball', 'sport'), ('Swimming', 'sport'), ('Athletics', 'sport'),
    ('Drama', 'arts'), ('Art studio', 'arts'), ('Photography', 'arts'), ('Creative writing', 'arts'),
    ('Robotics', 'tech'), ('Coding club', 'tech'), ('Chess', 'tech'), ('Science lab', 'tech'),
    ('Choir', 'music'), ('Orchestra', 'music'), ('Guitar', 'music'), ('Jazz band', 'music'),
]
CATEGORIES = ['sport', 'arts', 'tech', 'music']


def timetable_slot(index: int):
    """Day and (start, end) for the ``index``-th catalogue entry."""
    day = WEEKDAYS[index % len(WEEKDAYS)]
    (sh, sm), (eh, em) = SLOTS[(index // len(WEEKDAYS)) % len(SLOTS)]
    return day, time(sh, sm), time(eh, em)


def popularity_weights(count: int, rng) -> np.ndarray:
    """Zipf-like skew: a handful of activities attract most of the interest."""
    weights = 1.0 / np.arange(1, count + 1) ** 0.9
    rng.shuffle(weights)
    return weights / weights.sum()


def make_allocation_problem(n_students: int, seed: int = 0, n_activities: int = len(CATALOGUE),
                            fill_ratio: float = 0.9, slots: int = 1, choices: int = 5):
    """Build ``(students, activities)`` where demand is skewed and capacity is flat.

    Total places are ``fill_ratio`` times the number of places students want,
    spread evenly. Popular activities are therefore oversubscribed while unpopular
    ones stay empty, which is the situation where order of arrival matters most.
    """
    rng = np.random.default_rng(seed)
    n_activities = min(n_activities, len(CATALOGUE))
    weights = popularity_weights(n_activities, rng)
    categories = [CATALOGUE[i][1] for i in range(n_activities)]

    per_activity = max(1, round(fill_ratio * n_students * slots / n_activities))
    activities = {}
    for i in range(n_activities):
        day, start, end = timetable_slot(i)
        activities[i + 1] = ActivitySpec(i + 1, per_activity, day, start, end)

    students = []
    for student_id in range(1, n_students + 1):
        favourite = CATEGORIES[rng.integers(len(CATEGORIES))]
        boost = np.array([3.0 if c == favourite else 1.0 for c in categories])
        probabilities = weights * boost
        probabilities = probabilities / probabilities.sum()
        picks = rng.choice(n_activities, size=min(choices, n_activities), replace=False, p=probabilities)
        students.append(StudentSpec(student_id, tuple(int(p) + 1 for p in picks), slots))
    order = rng.permutation(len(students))  # order of arrival is random
    return [students[i] for i in order], activities


def make_history(n_students: int, seed: int = 0, n_activities: int = len(CATALOGUE),
                 stay_in_category: float = 0.85) -> dict:
    """Student to set of activities joined; students mostly stay in one category."""
    rng = np.random.default_rng(seed)
    n_activities = min(n_activities, len(CATALOGUE))
    weights = popularity_weights(n_activities, rng)
    by_category = {c: [i for i in range(n_activities) if CATALOGUE[i][1] == c] for c in CATEGORIES}
    history = {}
    for student_id in range(1, n_students + 1):
        favourite = CATEGORIES[rng.integers(len(CATEGORIES))]
        joined = set()
        for _ in range(int(rng.integers(2, 5))):
            if rng.random() < stay_in_category and by_category[favourite]:
                pool = by_category[favourite]
            else:
                pool = list(range(n_activities))
            p = weights[pool] / weights[pool].sum()
            joined.add(int(rng.choice(pool, p=p)) + 1)
        history[student_id] = joined
    return history


def make_weekly_series(weeks: int, seed: int = 0, base: float = None, trend: float = None,
                       peak: float = None) -> list:
    """Weekly booking requests: a level, a gentle trend, term-start peaks and noise."""
    rng = np.random.default_rng(seed)
    base = rng.uniform(4, 14) if base is None else base
    trend = rng.uniform(-0.05, 0.35) if trend is None else trend
    peak = rng.uniform(0.2, 0.9) if peak is None else peak
    series = []
    for week in range(weeks):
        term_start = peak if week % 12 in (0, 1) else 0.0  # busier at the start of each term
        expected = max(0.5, (base + trend * week) * (1 + term_start))
        series.append(int(rng.poisson(expected)))
    return series
