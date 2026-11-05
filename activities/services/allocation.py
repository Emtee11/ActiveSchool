"""Preference based allocation of limited activity places.

Everything here is a pure function: plain data in, plain data out, no database.
That keeps the algorithm easy to unit test and to benchmark.

Two methods are provided so the improvement can be measured against the
behaviour a school gets without it:

``allocate_fcfs``
    First come, first served. Students are served in the order they submitted
    their wishes and each takes their best option that still has room. This is
    what happens when places are simply given to whoever clicks first.

``allocate_optimal``
    Models the whole cohort as one constraint problem and solves it with
    Google OR-Tools CP-SAT. The rules are:

    * an activity never receives more students than it has places;
    * a student receives at most ``slots`` activities;
    * a student is never given two activities that overlap in time;
    * the objective is lexicographic. First maximise the number of students who
      receive at least one place (fairness: nobody is left out while another
      student takes two options), then maximise the total preference score,
      where a student's rank 1 choice is worth the most.
"""
import time as clock
from collections import defaultdict
from dataclasses import dataclass
from datetime import time
from itertools import combinations

STATUS_FCFS = 'FCFS'
STATUS_FALLBACK = 'FALLBACK_FCFS'


@dataclass(frozen=True)
class ActivitySpec:
    id: int
    capacity: int  # places still available
    day: str
    start: time
    end: time

    def clashes_with(self, other: 'ActivitySpec') -> bool:
        return self.day == other.day and self.start < other.end and other.start < self.end


@dataclass(frozen=True)
class StudentSpec:
    id: int
    preferences: tuple  # activity ids, favourite first
    slots: int = 1  # how many more activities this student may receive


@dataclass
class Allocation:
    method: str
    assignments: dict  # student id -> list of activity ids
    status: str
    runtime_ms: float


def rank_weight(rank: int, max_rank: int) -> int:
    """Score for receiving a student's ``rank``-th choice (rank 1 is best)."""
    return max_rank - rank + 1


def _max_rank(students) -> int:
    return max((len(s.preferences) for s in students), default=0)


def _elapsed_ms(started: float) -> float:
    return (clock.perf_counter() - started) * 1000.0


def allocate_fcfs(students, activities: dict) -> Allocation:
    """Serve students in list order, each taking the best option still available."""
    started = clock.perf_counter()
    remaining = {a.id: a.capacity for a in activities.values()}
    assignments = {}
    for student in students:
        chosen = []
        for activity_id in student.preferences:
            if len(chosen) >= student.slots:
                break
            spec = activities.get(activity_id)
            if spec is None or remaining[activity_id] <= 0:
                continue
            if any(spec.clashes_with(activities[other]) for other in chosen):
                continue
            chosen.append(activity_id)
            remaining[activity_id] -= 1
        if chosen:
            assignments[student.id] = chosen
    return Allocation('fcfs', assignments, STATUS_FCFS, _elapsed_ms(started))


def _create_variables(model, students, activities):
    """One yes/no variable per (student, activity) the student asked for."""
    variables, by_activity = {}, defaultdict(list)
    for student in students:
        for activity_id in student.preferences:
            spec = activities.get(activity_id)
            if spec is None or spec.capacity <= 0 or (student.id, activity_id) in variables:
                continue
            variable = model.NewBoolVar(f'x_{student.id}_{activity_id}')
            variables[student.id, activity_id] = variable
            by_activity[activity_id].append(variable)
    return variables, by_activity


def _clash(cache: dict, activities: dict, first: int, second: int) -> bool:
    pair = (first, second) if first < second else (second, first)
    if pair not in cache:
        cache[pair] = activities[first].clashes_with(activities[second])
    return cache[pair]


def _constrain_student(model, student, activities, variables, clash_cache, max_rank):
    """Add one student's rules to the model.

    Returns ``(covered_variable, score_terms, best_possible_score)``; the
    variable is None when the student has nothing to be allocated.
    """
    own = [(a, variables[student.id, a]) for a in dict.fromkeys(student.preferences)
           if (student.id, a) in variables]
    if not own or student.slots <= 0:
        return None, [], 0
    model.Add(sum(var for _, var in own) <= student.slots)
    for (first, first_var), (second, second_var) in combinations(own, 2):
        if _clash(clash_cache, activities, first, second):
            model.Add(first_var + second_var <= 1)
    got_one = model.NewBoolVar(f'covered_{student.id}')
    model.Add(sum(var for _, var in own) >= got_one)
    terms = [
        rank_weight(rank, max_rank) * variables[student.id, activity_id]
        for rank, activity_id in enumerate(student.preferences, start=1)
        if (student.id, activity_id) in variables
    ]
    return got_one, terms, student.slots * max_rank


def _solve(model, time_limit: float):
    from ortools.sat.python import cp_model

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = time_limit
    solver.parameters.num_workers = 1  # single worker keeps results reproducible
    solver.parameters.random_seed = 0
    # Use the full LP relaxation. This is an assignment style problem, which the LP
    # solves almost exactly: without it a single worker was still searching after
    # 20 seconds on 200 students, with it the optimum is proven in about 0.2 seconds.
    solver.parameters.linearization_level = 2
    status = solver.Solve(model)
    return solver, status, status in (cp_model.OPTIMAL, cp_model.FEASIBLE)


def allocate_optimal(students, activities: dict, time_limit: float = 10.0) -> Allocation:
    """Solve the whole allocation at once with CP-SAT (see module docstring)."""
    from ortools.sat.python import cp_model  # imported lazily: it is slow to load

    started = clock.perf_counter()
    model = cp_model.CpModel()
    max_rank = _max_rank(students)

    variables, by_activity = _create_variables(model, students, activities)
    for activity_id, on_activity in by_activity.items():
        model.Add(sum(on_activity) <= activities[activity_id].capacity)

    clash_cache = {}
    covered, score_terms, best_possible = [], [], 0
    for student in students:
        got_one, terms, best = _constrain_student(model, student, activities, variables, clash_cache, max_rank)
        if got_one is not None:
            covered.append(got_one)
            score_terms.extend(terms)
            best_possible += best

    # Coverage outweighs any possible change in total score, so it is optimised first.
    model.Maximize((best_possible + 1) * sum(covered) + sum(score_terms))

    solver, status, solved = _solve(model, time_limit)
    if not solved:
        fallback = allocate_fcfs(students, activities)
        return Allocation('optimal', fallback.assignments, STATUS_FALLBACK, _elapsed_ms(started))

    assignments = defaultdict(list)
    for (student_id, activity_id), variable in variables.items():
        if solver.Value(variable):
            assignments[student_id].append(activity_id)
    return Allocation('optimal', dict(assignments), solver.StatusName(status), _elapsed_ms(started))


def _score_assignments(allocation: Allocation, by_id: dict, max_rank: int):
    """Return ``(ranks_received, total_score, students_given_their_first_choice)``."""
    ranks, score, first_choice = [], 0, 0
    for student_id, activity_ids in allocation.assignments.items():
        preferences = by_id[student_id].preferences
        for activity_id in activity_ids:
            rank = preferences.index(activity_id) + 1
            ranks.append(rank)
            score += rank_weight(rank, max_rank)
        if preferences and preferences[0] in activity_ids:
            first_choice += 1
    return ranks, score, first_choice


def _best_possible_score(wanting, max_rank: int) -> int:
    """Score if every student received their top choices, ignoring capacity."""
    return sum(
        sum(rank_weight(r, max_rank) for r in range(1, min(s.slots, len(s.preferences)) + 1))
        for s in wanting
    )


def _percent(part, whole) -> float:
    return round(100.0 * part / whole, 2) if whole else 0.0


def summarise(allocation: Allocation, students) -> dict:
    """Measure how good an allocation is, so methods can be compared fairly."""
    by_id = {s.id: s for s in students}
    wanting = [s for s in students if s.preferences and s.slots > 0]
    max_rank = _max_rank(students)
    ranks, score, first_choice = _score_assignments(allocation, by_id, max_rank)

    assigned = sum(1 for ids in allocation.assignments.values() if ids)
    total = len(wanting)
    return {
        'method': allocation.method,
        'solver_status': allocation.status,
        'students_considered': total,
        'students_assigned': assigned,
        'unassigned_students': total - assigned,
        'coverage_percent': _percent(assigned, total),
        'places_assigned': sum(len(ids) for ids in allocation.assignments.values()),
        'first_choice_rate': _percent(first_choice, total),
        'mean_rank': round(sum(ranks) / len(ranks), 3) if ranks else None,
        'satisfaction_percent': _percent(score, _best_possible_score(wanting, max_rank)),
        'runtime_ms': round(allocation.runtime_ms, 2),
    }
