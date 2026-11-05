from rest_framework import serializers
from .models import Event

class EventSerializer(serializers.ModelSerializer):
    class Meta:
        model = Event
        # 'description' used to be listed here but Event has no such field, which made
        # the serializer raise as soon as there was at least one event to serialize.
        fields = ['id', 'title', 'start_date', 'end_date', 'created_by']
        # The view always sets created_by from the logged-in user. Left writable it
        # became a required input, so every create request without it failed with 400.
        read_only_fields = ['created_by']
