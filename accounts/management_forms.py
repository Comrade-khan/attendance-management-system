from django import forms
from django.core.exceptions import ValidationError

from academics.models import SemesterSubject
from .forms import StudentCreationForm, TeacherCreationForm
from .models import (
    StudentProfile,
    StudentEnrollment,
    TeacherProfile,
    TeacherSubject,
    User,
)


class ManagementStudentCreationForm(StudentCreationForm):
    """Reuse the established student account workflow with unique-field checks."""

    def clean_roll_number(self):
        value = self.cleaned_data['roll_number'].strip()
        if StudentProfile.objects.filter(roll_number__iexact=value).exists():
            raise ValidationError('A student with this roll number already exists.')
        return value

    def clean_registration_number(self):
        value = self.cleaned_data['registration_number'].strip()
        if StudentProfile.objects.filter(registration_number__iexact=value).exists():
            raise ValidationError('A student with this registration number already exists.')
        return value


class ManagementTeacherCreationForm(TeacherCreationForm):
    """Reuse the existing teacher account and profile creation workflow."""


class StudentProfileUpdateForm(forms.Form):
    first_name = forms.CharField(max_length=150, label='First name')
    last_name = forms.CharField(max_length=150, required=False, label='Last name')
    email = forms.EmailField(required=True, label='Email address')
    roll_number = forms.CharField(max_length=30, label='Roll number')
    registration_number = forms.CharField(max_length=50, label='Registration number')

    def __init__(self, *args, student, **kwargs):
        self.student = student
        initial = kwargs.pop('initial', {})
        initial.update({
            'first_name': student.user.first_name,
            'last_name': student.user.last_name,
            'email': student.user.email,
            'roll_number': student.roll_number,
            'registration_number': student.registration_number,
        })
        super().__init__(*args, initial=initial, **kwargs)

    def clean_roll_number(self):
        value = self.cleaned_data['roll_number'].strip()
        exists = StudentProfile.objects.filter(roll_number__iexact=value).exclude(pk=self.student.pk).exists()
        if exists:
            raise ValidationError('This roll number is already assigned to another student.')
        return value

    def clean_registration_number(self):
        value = self.cleaned_data['registration_number'].strip()
        exists = StudentProfile.objects.filter(registration_number__iexact=value).exclude(pk=self.student.pk).exists()
        if exists:
            raise ValidationError('This registration number is already assigned to another student.')
        return value

    def clean_email(self):
        value = self.cleaned_data['email'].strip()
        exists = User.objects.filter(email__iexact=value).exclude(pk=self.student.user_id).exists()
        if exists:
            raise ValidationError('This email address is already used by another account.')
        return value

    def save(self):
        self.student.user.first_name = self.cleaned_data['first_name']
        self.student.user.last_name = self.cleaned_data['last_name']
        self.student.user.email = self.cleaned_data['email']
        self.student.user.save(update_fields=['first_name', 'last_name', 'email'])

        self.student.roll_number = self.cleaned_data['roll_number']
        self.student.registration_number = self.cleaned_data['registration_number']
        self.student.save(update_fields=['roll_number', 'registration_number'])
        return self.student


class TeacherProfileUpdateForm(forms.Form):
    first_name = forms.CharField(max_length=150, label='First name')
    last_name = forms.CharField(max_length=150, required=False, label='Last name')
    email = forms.EmailField(required=True, label='Email address')
    is_attendance_enabled = forms.BooleanField(required=False, label='Allow this teacher to mark attendance')

    def __init__(self, *args, teacher, **kwargs):
        self.teacher = teacher
        initial = kwargs.pop('initial', {})
        initial.update({
            'first_name': teacher.user.first_name,
            'last_name': teacher.user.last_name,
            'email': teacher.user.email,
            'is_attendance_enabled': teacher.is_attendance_enabled,
        })
        super().__init__(*args, initial=initial, **kwargs)

    def clean_email(self):
        value = self.cleaned_data['email'].strip()
        exists = User.objects.filter(email__iexact=value).exclude(pk=self.teacher.user_id).exists()
        if exists:
            raise ValidationError('This email address is already used by another account.')
        return value

    def save(self):
        self.teacher.user.first_name = self.cleaned_data['first_name']
        self.teacher.user.last_name = self.cleaned_data['last_name']
        self.teacher.user.email = self.cleaned_data['email']
        self.teacher.user.save(update_fields=['first_name', 'last_name', 'email'])

        self.teacher.is_attendance_enabled = self.cleaned_data['is_attendance_enabled']
        self.teacher.save(update_fields=['is_attendance_enabled'])
        return self.teacher


class StudentEnrollmentManagementForm(forms.ModelForm):
    class Meta:
        model = StudentEnrollment
        fields = ('student', 'semester_subject', 'is_active')
        widgets = {'is_active': forms.CheckboxInput()}
        help_texts = {
            'student': 'Only active student accounts are available.',
            'semester_subject': 'The offering must belong to the student\'s current semester.',
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['student'].queryset = (
            StudentProfile.objects.filter(user__is_active=True)
            .select_related('user', 'semester', 'department')
            .order_by('roll_number')
        )
        self.fields['semester_subject'].queryset = (
            SemesterSubject.objects.filter(is_active=True, semester__is_active=True, subject__is_active=True)
            .select_related('semester__academic_session', 'subject')
            .order_by('semester__start_date', 'subject__name')
        )

class TeacherSubjectManagementForm(forms.ModelForm):
    class Meta:
        model = TeacherSubject
        fields = ('teacher', 'semester_subject', 'is_active')
        widgets = {'is_active': forms.CheckboxInput()}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['teacher'].queryset = (
            TeacherProfile.objects.filter(user__is_active=True)
            .select_related('user', 'department')
            .order_by('user__first_name', 'user__last_name')
        )
        self.fields['semester_subject'].queryset = (
            SemesterSubject.objects.filter(is_active=True, semester__is_active=True, subject__is_active=True)
            .select_related('semester__academic_session', 'subject__department')
            .order_by('semester__start_date', 'subject__name')
        )

    def clean(self):
        cleaned = super().clean()
        teacher = cleaned.get('teacher')
        offering = cleaned.get('semester_subject')
        if teacher and offering:
            if teacher.department_id != offering.subject.department_id:
                self.add_error('semester_subject', 'The teacher and subject must belong to the same department.')
            if not teacher.user.is_active:
                self.add_error('teacher', 'A deactivated teacher cannot receive a subject assignment.')
        return cleaned
