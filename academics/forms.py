from django import forms

from .models import (
    AcademicSession,
    Department,
    Semester,
    SemesterSubject,
    Subject,
)
from .models import (
    AcademicSession,
    Department,
    Semester,
    SemesterSubject,
    Subject,
    Timetable,
)
from accounts.models import TeacherProfile, TeacherSubject


class StyledModelForm(forms.ModelForm):
    """Apply consistent form styling to all academic management forms."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            widget = field.widget
            css_class = "academic-form-control"
            if isinstance(widget, forms.CheckboxInput):
                css_class = "academic-form-checkbox"
            existing = widget.attrs.get("class", "")
            widget.attrs["class"] = f"{existing} {css_class}".strip()


class DepartmentForm(StyledModelForm):
    class Meta:
        model = Department
        fields = ["name", "code", "is_active"]
        labels = {
            "name": "Department name",
            "code": "Department code",
            "is_active": "Department is active",
        }
        widgets = {
            "name": forms.TextInput(attrs={"placeholder": "e.g. Software Engineering"}),
            "code": forms.TextInput(attrs={"placeholder": "e.g. SE"}),
        }


class AcademicSessionForm(StyledModelForm):
    class Meta:
        model = AcademicSession
        fields = ["department", "name", "start_date", "end_date", "is_active"]
        labels = {
            "department": "Department",
            "name": "Academic session name",
            "start_date": "Start date",
            "end_date": "End date",
            "is_active": "Academic session is active",
        }
        widgets = {
            "name": forms.TextInput(attrs={"placeholder": "e.g. 2026-2027"}),
            "start_date": forms.DateInput(attrs={"type": "date"}),
            "end_date": forms.DateInput(attrs={"type": "date"}),
        }

    def clean(self):
        cleaned_data = super().clean()
        start_date = cleaned_data.get("start_date")
        end_date = cleaned_data.get("end_date")
        if start_date and end_date and end_date < start_date:
            self.add_error("end_date", "End date must be on or after the start date.")
        return cleaned_data


class SemesterForm(StyledModelForm):
    class Meta:
        model = Semester
        fields = ["academic_session", "name", "start_date", "end_date", "is_active"]
        labels = {
            "academic_session": "Academic session",
            "name": "Semester name",
            "start_date": "Start date",
            "end_date": "End date",
            "is_active": "Semester is active",
        }
        widgets = {
            "name": forms.TextInput(attrs={"placeholder": "e.g. Semester 1"}),
            "start_date": forms.DateInput(attrs={"type": "date"}),
            "end_date": forms.DateInput(attrs={"type": "date"}),
        }

    def clean(self):
        cleaned_data = super().clean()
        start_date = cleaned_data.get("start_date")
        end_date = cleaned_data.get("end_date")
        if start_date and end_date and end_date < start_date:
            self.add_error("end_date", "End date must be on or after the start date.")
        return cleaned_data


class SubjectForm(StyledModelForm):
    class Meta:
        model = Subject
        fields = ["department", "name", "code", "credit_hours", "is_active"]
        labels = {
            "department": "Department",
            "name": "Subject name",
            "code": "Subject code",
            "credit_hours": "Credit hours",
            "is_active": "Subject is active",
        }
        widgets = {
            "name": forms.TextInput(attrs={"placeholder": "e.g. Programming Fundamentals"}),
            "code": forms.TextInput(attrs={"placeholder": "e.g. SE-101"}),
            "credit_hours": forms.NumberInput(attrs={"min": "1", "max": "12"}),
        }


class SemesterSubjectForm(StyledModelForm):
    class Meta:
        model = SemesterSubject
        fields = ["semester", "subject", "is_active"]
        labels = {
            "semester": "Semester",
            "subject": "Subject",
            "is_active": "Offering is active",
        }

class TimetableForm(StyledModelForm):
    class Meta:
        model = Timetable
        fields = [
            "semester_subject",
            "teacher",
            "day",
            "start_time",
            "end_time",
            "classroom",
            "is_active",
        ]

        labels = {
            "semester_subject": "Semester and Subject",
            "teacher": "Assigned Teacher",
            "day": "Day",
            "start_time": "Start Time",
            "end_time": "End Time",
            "classroom": "Classroom",
            "is_active": "Timetable entry is active",
        }

        widgets = {
            "start_time": forms.TimeInput(attrs={"type": "time"}),
            "end_time": forms.TimeInput(attrs={"type": "time"}),
            "classroom": forms.TextInput(
                attrs={"placeholder": "e.g. Room 101"}
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        self.fields["semester_subject"].queryset = (
            SemesterSubject.objects.filter(
                is_active=True,
                semester__is_active=True,
                subject__is_active=True,
            ).select_related("semester", "subject")
        )

        active_teacher_ids = TeacherSubject.objects.filter(
            is_active=True
        ).values_list("teacher_id", flat=True)

        self.fields["teacher"].queryset = TeacherProfile.objects.filter(
            pk__in=active_teacher_ids
        ).select_related("user")