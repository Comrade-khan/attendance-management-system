
from django import forms
from django.contrib.auth.forms import UserCreationForm
from django.core.exceptions import ValidationError

from .models import (
    User,
    StudentProfile,
    StudentSemesterHistory,
    TeacherProfile,
)
from academics.models import Department, Semester


class StudentCreationForm(UserCreationForm):

    email = forms.EmailField(
        required=True,
        label="Email Address"
    )

    department = forms.ModelChoiceField(
        queryset=Department.objects.filter(is_active=True)
    )
   
    semester = forms.ModelChoiceField(
        queryset=Semester.objects.filter(is_active=True)
    )
    roll_number = forms.CharField(max_length=30)
    registration_number = forms.CharField(max_length=50)

    class Meta:
        model = User
        fields = (
            'username',
            'first_name',
            'last_name',
            'email',
        )

    def clean(self):
        cleaned_data = super().clean()

        department = cleaned_data.get('department')
        semester = cleaned_data.get('semester')

        if department and semester:
            if semester.academic_session.department_id != department.id:
                raise ValidationError(
                    "The selected semester does not belong "
                    "to the selected department."
                )

        return cleaned_data

    def save(self, commit=True):
        user = super().save(commit=False)
        user.role = User.Role.STUDENT

        if commit:
            user.save()

            student = StudentProfile.objects.create(
                user=user,
                department=self.cleaned_data['department'],
                semester=self.cleaned_data['semester'],
                roll_number=self.cleaned_data['roll_number'],
                registration_number=self.cleaned_data[
                'registration_number'
                ],
            )
            StudentSemesterHistory.objects.create(
                student=student,
                semester=student.semester,
                enrolled_on=student.semester.start_date,
                status=StudentSemesterHistory.Status.CURRENT,
            )

        return user


class TeacherCreationForm(UserCreationForm):
    department = forms.ModelChoiceField(
        queryset=Department.objects.filter(is_active=True)
    )

    class Meta:
        model = User
        fields = (
            'username',
            'first_name',
            'last_name',
            'email',
        )

    def save(self, commit=True):
        user = super().save(commit=False)
        user.role = User.Role.TEACHER

        if commit:
            user.save()

            TeacherProfile.objects.create(
                user=user,
                department=self.cleaned_data['department'],
            )

        return user
