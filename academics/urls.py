from django.urls import path

from . import views

app_name = "academics"

urlpatterns = [
    path("departments/", views.department_list, name="department_list"),
    path("departments/add/", views.department_create, name="department_create"),
    path("departments/<int:pk>/edit/", views.department_edit, name="department_edit"),
    path("departments/<int:pk>/toggle-status/", views.department_toggle, name="department_toggle"),

    path("sessions/", views.academic_session_list, name="academic_session_list"),
    path("sessions/add/", views.academic_session_create, name="academic_session_create"),
    path("sessions/<int:pk>/edit/", views.academic_session_edit, name="academic_session_edit"),
    path("sessions/<int:pk>/toggle-status/", views.academic_session_toggle, name="academic_session_toggle"),

    path("semesters/", views.semester_list, name="semester_list"),
    path("semesters/add/", views.semester_create, name="semester_create"),
    path("semesters/<int:pk>/edit/", views.semester_edit, name="semester_edit"),
    path("semesters/<int:pk>/toggle-status/", views.semester_toggle, name="semester_toggle"),

    path("subjects/", views.subject_list, name="subject_list"),
    path("subjects/add/", views.subject_create, name="subject_create"),
    path("subjects/<int:pk>/edit/", views.subject_edit, name="subject_edit"),
    path("subjects/<int:pk>/toggle-status/", views.subject_toggle, name="subject_toggle"),

    path("semester-subjects/", views.semester_subject_list, name="semester_subject_list"),
    path("semester-subjects/add/", views.semester_subject_create, name="semester_subject_create"),
    path("semester-subjects/<int:pk>/edit/", views.semester_subject_edit, name="semester_subject_edit"),
    path("semester-subjects/<int:pk>/toggle-status/", views.semester_subject_toggle, name="semester_subject_toggle"),
    
    path("timetable/", views.timetable_list, name="timetable_list"),
    path("timetable/add/", views.timetable_create, name="timetable_create"),
    path("timetable/<int:pk>/edit/", views.timetable_edit, name="timetable_edit"),
    path("timetable/<int:pk>/toggle-status/", views.timetable_toggle, name="timetable_toggle"),
]
