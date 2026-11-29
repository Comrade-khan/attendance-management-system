
from django.contrib import admin
from django.urls import path, include

from .service_worker import service_worker


urlpatterns = [
    path('admin/', admin.site.urls),

    path('accounts/', include('accounts.urls')),

    path('attendance/', include('attendance.urls')),

    path('service-worker.js', service_worker, name='service_worker'),

    path('', include('dashboard.urls')),

    path('settings/', include('system_settings.urls')),

    path('academic-management/', include('academics.urls')),
]
