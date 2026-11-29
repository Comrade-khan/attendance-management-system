
from django.urls import path
from . import views
from . import reports_views
from . import export_views

app_name = 'dashboard'

urlpatterns = [
    path('', views.dashboard_home, name='home'),

    path(
        'reports/',
        reports_views.attendance_reports,
        name='attendance_reports'
    ),

    path(
        'reports/export/excel/',
        export_views.export_attendance_excel,
        name='export_attendance_excel'
    ),

    path(
        'reports/export/pdf/',
        export_views.export_attendance_pdf,
        name='export_attendance_pdf'
    ),
    path(
    'modules/<slug:module_slug>/',
    views.admin_module_page,
    name='admin_module_page'
    ),
]
