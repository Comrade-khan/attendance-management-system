from django.urls import path
from . import management_views as views

app_name = 'user_management'

urlpatterns = [
    path('', views.management_home, name='home'),
    path('accounts/', views.user_accounts, name='user_accounts'),
    path('users/<int:user_id>/toggle/', views.toggle_user_status, name='toggle_user_status'),
    path(
        'users/<int:user_id>/reset-password/',
        views.user_password_reset,
        name='user_password_reset',
    ),
    path('students/', views.student_list, name='students'),
    path('students/add/', views.student_create, name='student_create'),
    path('students/<int:student_id>/edit/', views.student_edit, name='student_edit'),

    path('teachers/', views.teacher_list, name='teachers'),
    path('teachers/add/', views.teacher_create, name='teacher_create'),
    path('teachers/<int:teacher_id>/edit/', views.teacher_edit, name='teacher_edit'),

    path('enrollments/', views.enrollment_list, name='enrollments'),
    path('enrollments/add/', views.enrollment_form, name='enrollment_create'),
    path('enrollments/<int:enrollment_id>/edit/', views.enrollment_form, name='enrollment_edit'),
    path('enrollments/<int:enrollment_id>/toggle/', views.toggle_enrollment, name='toggle_enrollment'),

    path('teacher-assignments/', views.teacher_assignment_list, name='teacher_assignments'),
    path('teacher-assignments/add/', views.teacher_assignment_form, name='teacher_assignment_create'),
    path('teacher-assignments/<int:assignment_id>/edit/', views.teacher_assignment_form, name='teacher_assignment_edit'),
    path('teacher-assignments/<int:assignment_id>/toggle/', views.toggle_teacher_assignment, name='toggle_teacher_assignment'),

    path('semester-history/', views.semester_history_list, name='semester_history'),
]
