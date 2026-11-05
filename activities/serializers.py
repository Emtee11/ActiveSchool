from rest_framework import serializers

from .models import Activity, Enrolment


class ActivitySerializer(serializers.ModelSerializer):
    free_seats = serializers.IntegerField(read_only=True)
    waitlist_length = serializers.SerializerMethodField()
    classroom_name = serializers.CharField(source='classroom.name', read_only=True, default=None)

    class Meta:
        model = Activity
        fields = [
            'id', 'name', 'description', 'day', 'start_time', 'end_time', 'classroom_name',
            'capacity', 'seats_taken', 'free_seats', 'waitlist_length', 'min_year', 'max_year', 'is_open',
        ]

    def get_waitlist_length(self, obj) -> int:
        # The list view annotates this to avoid one query per row; fall back otherwise.
        annotated = getattr(obj, 'waiting', None)
        return annotated if annotated is not None else obj.waitlist_length


class EnrolmentSerializer(serializers.ModelSerializer):
    activity = serializers.SerializerMethodField()
    waitlist_position = serializers.IntegerField(read_only=True)

    class Meta:
        model = Enrolment
        fields = ['id', 'activity', 'status', 'source', 'waitlist_position', 'created_at', 'confirmed_at']

    def get_activity(self, obj) -> dict:
        activity = obj.activity
        return {
            'id': activity.pk,
            'name': activity.name,
            'day': activity.day,
            'start_time': activity.start_time.strftime('%H:%M'),
            'end_time': activity.end_time.strftime('%H:%M'),
        }
