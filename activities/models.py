from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import F, Q

from classroom.models import Classroom
from timetable.models import Timetable

YEAR_MIN = 1
YEAR_MAX = 13


class Activity(models.Model):
    """A weekly extracurricular session with a fixed number of places.

    ``seats_taken`` is a counter that is only ever changed by a single atomic
    conditional UPDATE (see ``services.booking.claim_seat``). The CHECK
    constraints below mean the database itself refuses to overbook, even if
    application code has a bug.
    """

    name = models.CharField(max_length=120)
    description = models.TextField(blank=True)
    organiser = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL, related_name='organised_activities'
    )
    classroom = models.ForeignKey(
        Classroom, null=True, blank=True, on_delete=models.SET_NULL, related_name='activities'
    )
    day = models.CharField(max_length=10, choices=Timetable.DAY_CHOICES)
    start_time = models.TimeField()
    end_time = models.TimeField()
    capacity = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    seats_taken = models.PositiveIntegerField(default=0, editable=False)
    min_year = models.PositiveSmallIntegerField(
        default=YEAR_MIN, validators=[MinValueValidator(YEAR_MIN), MaxValueValidator(YEAR_MAX)]
    )
    max_year = models.PositiveSmallIntegerField(
        default=YEAR_MAX, validators=[MinValueValidator(YEAR_MIN), MaxValueValidator(YEAR_MAX)]
    )
    is_open = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['name']
        verbose_name_plural = 'activities'
        constraints = [
            models.CheckConstraint(condition=Q(capacity__gte=1), name='activity_capacity_positive'),
            models.CheckConstraint(
                condition=Q(seats_taken__lte=F('capacity')), name='activity_never_overbooked'
            ),
            models.CheckConstraint(
                condition=Q(min_year__lte=F('max_year')), name='activity_year_range_valid'
            ),
            models.CheckConstraint(
                condition=Q(end_time__gt=F('start_time')), name='activity_times_valid'
            ),
        ]

    def __str__(self):
        return f'{self.name} ({self.day} {self.start_time:%H:%M}-{self.end_time:%H:%M})'

    @property
    def free_seats(self) -> int:
        return max(self.capacity - self.seats_taken, 0)

    @property
    def is_full(self) -> bool:
        return self.free_seats == 0

    @property
    def waitlist_length(self) -> int:
        return self.enrolments.filter(status=Enrolment.Status.WAITLISTED).count()

    def accepts_year(self, year_group: int) -> bool:
        return self.min_year <= year_group <= self.max_year

    def overlaps(self, other: 'Activity') -> bool:
        return (
            self.day == other.day
            and self.start_time < other.end_time
            and other.start_time < self.end_time
        )

    def clean(self):
        if self.start_time and self.end_time and self.end_time <= self.start_time:
            raise ValidationError('The end time must be after the start time.')
        if self.min_year > self.max_year:
            raise ValidationError('The minimum year cannot be above the maximum year.')
        if self.capacity is not None and self.capacity < self.seats_taken:
            raise ValidationError(
                f'Capacity cannot be lowered below the {self.seats_taken} places already taken.'
            )


class Enrolment(models.Model):
    """A student's place (or waiting list position) on an activity."""

    class Status(models.TextChoices):
        CONFIRMED = 'confirmed', 'Confirmed'
        WAITLISTED = 'waitlisted', 'Waitlisted'
        CANCELLED = 'cancelled', 'Cancelled'

    class Source(models.TextChoices):
        SELF = 'self', 'Booked directly'
        WAITLIST = 'waitlist', 'Promoted from waiting list'
        ALLOCATION = 'allocation', 'Allocated from preferences'

    activity = models.ForeignKey(Activity, on_delete=models.CASCADE, related_name='enrolments')
    student = models.ForeignKey(User, on_delete=models.CASCADE, related_name='enrolments')
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.WAITLISTED)
    source = models.CharField(max_length=12, choices=Source.choices, default=Source.SELF)
    created_at = models.DateTimeField(auto_now_add=True)
    confirmed_at = models.DateTimeField(null=True, blank=True)
    cancelled_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['created_at', 'id']
        constraints = [
            # A student holds at most one live enrolment (confirmed or waiting)
            # per activity. Cancelled rows are kept as history, so they are excluded.
            models.UniqueConstraint(
                fields=['activity', 'student'],
                condition=~Q(status='cancelled'),
                name='one_live_enrolment_per_student_and_activity',
            ),
        ]
        indexes = [models.Index(fields=['activity', 'status'])]

    def __str__(self):
        return f'{self.student.username} on {self.activity.name} ({self.status})'

    @property
    def waitlist_position(self):
        """1-based place in the queue, or None when not waitlisted."""
        if self.status != self.Status.WAITLISTED:
            return None
        ahead = Enrolment.objects.filter(
            activity_id=self.activity_id, status=self.Status.WAITLISTED
        ).filter(Q(created_at__lt=self.created_at) | Q(created_at=self.created_at, id__lt=self.id))
        return ahead.count() + 1


class Preference(models.Model):
    """A student's ranked wish (rank 1 is the favourite) used by the allocator."""

    student = models.ForeignKey(User, on_delete=models.CASCADE, related_name='activity_preferences')
    activity = models.ForeignKey(Activity, on_delete=models.CASCADE, related_name='preferences')
    rank = models.PositiveSmallIntegerField(validators=[MinValueValidator(1)])

    class Meta:
        ordering = ['student_id', 'rank']
        constraints = [
            models.UniqueConstraint(fields=['student', 'activity'], name='one_preference_per_activity'),
            models.UniqueConstraint(fields=['student', 'rank'], name='one_activity_per_rank'),
        ]

    def __str__(self):
        return f'{self.student.username}: #{self.rank} {self.activity.name}'


class AllocationRun(models.Model):
    """Audit record of one allocation, so results can be compared and explained."""

    class Method(models.TextChoices):
        OPTIMAL = 'optimal', 'Optimised (constraint solver)'
        FCFS = 'fcfs', 'First come, first served'

    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL)
    method = models.CharField(max_length=10, choices=Method.choices)
    solver_status = models.CharField(max_length=30, blank=True)
    applied = models.BooleanField(default=False)
    students_considered = models.PositiveIntegerField(default=0)
    students_assigned = models.PositiveIntegerField(default=0)
    places_assigned = models.PositiveIntegerField(default=0)
    first_choice_rate = models.FloatField(default=0.0)
    mean_rank = models.FloatField(null=True, blank=True)
    satisfaction_percent = models.FloatField(default=0.0)
    runtime_ms = models.FloatField(default=0.0)

    class Meta:
        ordering = ['-created_at', '-id']

    def __str__(self):
        return f'{self.get_method_display()} run #{self.pk}'
