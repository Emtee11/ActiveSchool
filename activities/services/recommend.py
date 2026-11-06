import random
from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class Recommendation:
    activity_id: int
    score: float
    because: tuple


def _matrix(history: dict, activity_ids: list):
    index = {activity_id: column for column, activity_id in enumerate(activity_ids)}
    students = sorted(history)
    matrix = np.zeros((len(students), len(activity_ids)), dtype=float)
    for row, student_id in enumerate(students):
        for activity_id in history[student_id]:
            if activity_id in index:
                matrix[row, index[activity_id]] = 1.0
    return matrix, students


def similarity(history: dict, activity_ids: list) -> np.ndarray:
    matrix, _ = _matrix(history, activity_ids)
    co_occurrence = matrix.T @ matrix
    norms = np.sqrt(np.diag(co_occurrence))
    denominator = np.outer(norms, norms)
    with np.errstate(divide='ignore', invalid='ignore'):
        result = np.where(denominator > 0, co_occurrence / denominator, 0.0)
    np.fill_diagonal(result, 0.0)
    return result


def popularity(history: dict, activity_ids: list) -> dict:
    counts = {activity_id: 0 for activity_id in activity_ids}
    for joined in history.values():
        for activity_id in joined:
            if activity_id in counts:
                counts[activity_id] += 1
    return counts


def _score_candidate(candidate, own, sims, column):
    contributions = [(float(sims[column[a], column[candidate]]), a) for a in own]
    contributions = [c for c in contributions if c[0] > 0]
    because = tuple(a for _, a in sorted(contributions, reverse=True)[:2])
    return sum(value for value, _ in contributions), because


def recommend(history: dict, student_id: int, candidates, k: int = 3) -> list:
    candidates = sorted(set(candidates))
    if not candidates:
        return []
    activity_ids = sorted(set(candidates) | {a for joined in history.values() for a in joined})
    column = {activity_id: i for i, activity_id in enumerate(activity_ids)}
    sims = similarity(history, activity_ids)
    own = [a for a in sorted(history.get(student_id, ())) if a in column]
    counts = popularity(history, activity_ids)

    scored = []
    for candidate in candidates:
        score, because = _score_candidate(candidate, own, sims, column)
        scored.append((score, counts[candidate], candidate, because))
    scored.sort(key=lambda item: (-item[0], -item[1], item[2]))
    return [Recommendation(c, round(s, 4), b) for s, _, c, b in scored[:k]]


def popularity_ranking(history: dict, candidates, k: int = 3) -> list:
    counts = popularity(history, sorted(set(candidates)))
    return [a for a, _ in sorted(counts.items(), key=lambda item: (-item[1], item[0]))[:k]]


def _hold_out_one(history: dict, student_id: int, rng):
    joined = sorted(history[student_id])
    held_out = rng.choice(joined)
    reduced = {s: set(j) for s, j in history.items()}
    reduced[student_id] = set(joined) - {held_out}
    return reduced, held_out


def evaluate_leave_one_out(history: dict, k: int = 3, seed: int = 0) -> dict:
    rng = random.Random(seed)
    all_activities = sorted({a for joined in history.values() for a in joined})
    evaluated = model_hits = baseline_hits = 0
    for student_id in sorted(history):
        if len(history[student_id]) < 2:
            continue
        reduced, held_out = _hold_out_one(history, student_id, rng)
        candidates = [a for a in all_activities if a not in reduced[student_id]]
        top = [r.activity_id for r in recommend(reduced, student_id, candidates, k)]
        base = popularity_ranking(reduced, candidates, k)
        evaluated += 1
        model_hits += held_out in top
        baseline_hits += held_out in base
    return {
        'students_evaluated': evaluated,
        'k': k,
        'model_hit_rate': round(100.0 * model_hits / evaluated, 2) if evaluated else 0.0,
        'popularity_hit_rate': round(100.0 * baseline_hits / evaluated, 2) if evaluated else 0.0,
    }


def history_from_db() -> dict:
    from collections import defaultdict

    from ..models import Enrolment

    history = defaultdict(set)
    live = Enrolment.objects.exclude(status=Enrolment.Status.CANCELLED)
    for student_id, activity_id in live.values_list('student_id', 'activity_id'):
        history[student_id].add(activity_id)
    return dict(history)


def recommend_for_student(student, k: int = 3) -> list:
    from ..models import Activity, Enrolment
    from .booking import BookingError, check_eligibility

    held = set(
        Enrolment.objects.filter(student=student).exclude(status=Enrolment.Status.CANCELLED)
        .values_list('activity_id', flat=True)
    )
    confirmed = [
        e.activity for e in Enrolment.objects.filter(student=student, status=Enrolment.Status.CONFIRMED)
        .select_related('activity')
    ]
    candidates = {}
    for activity in Activity.objects.filter(is_open=True).exclude(pk__in=held):
        try:
            check_eligibility(student, activity)
        except BookingError:
            continue
        if any(activity.overlaps(other) for other in confirmed):
            continue
        candidates[activity.pk] = activity

    names = {a.pk: a.name for a in Activity.objects.all()}
    results = []
    for rec in recommend(history_from_db(), student.pk, candidates, k):
        results.append({
            'activity': candidates[rec.activity_id],
            'score': rec.score,
            'because': [names[a] for a in rec.because],
        })
    return results
