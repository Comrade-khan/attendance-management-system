
from django.urls import path
from . import views

app_name = 'system_settings'

urlpatterns = [
    path(
        '',
        views.system_settings_view,
        name='settings'
    ),
]
