from rest_framework import serializers
from .models import Event

class EventSerializer(serializers.ModelSerializer):
    class Meta:
        model = Event
        # Event has no description field, so listing it broke serialization
        fields = ['id', 'title', 'start_date', 'end_date', 'created_by']
        # set from the logged-in user in the view, so not a required input
        read_only_fields = ['created_by']
