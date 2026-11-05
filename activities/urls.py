from django.urls import path

from . import api, views

app_name = 'activities'

urlpatterns = [
    # Pages
    path('', views.activity_list_view, name='list'),
    path('mine/', views.my_activities_view, name='mine'),
    path('mine/preferences/', views.save_preferences_view, name='save-preferences'),
    path('<int:pk>/book/', views.book_view, name='book'),
    path('enrolments/<int:pk>/cancel/', views.cancel_view, name='cancel'),
    path('manage/', views.manage_view, name='manage'),
    path('manage/allocate/', views.allocate_view, name='allocate'),
    # JSON API
    path('api/activities/', api.activity_list, name='api-activities'),
    path('api/availability/', api.availability, name='api-availability'),
    path('api/activities/<int:pk>/book/', api.book_activity, name='api-book'),
    path('api/enrolments/mine/', api.my_enrolments, name='api-my-enrolments'),
    path('api/enrolments/mine/calendar.ics', api.my_calendar, name='api-calendar'),
    path('api/enrolments/<int:pk>/cancel/', api.cancel_enrolment, name='api-cancel'),
    path('api/preferences/', api.preferences, name='api-preferences'),
    path('api/recommendations/', api.recommendations, name='api-recommendations'),
    path('api/allocate/', api.run_allocation, name='api-allocate'),
    path('api/forecast/', api.demand_forecast, name='api-forecast'),
]
