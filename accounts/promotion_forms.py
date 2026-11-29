
from django import forms

from academics.models import Semester


class StudentPromotionForm(forms.Form):

    destination_semester = forms.ModelChoiceField(
        queryset=Semester.objects.none(),
        label="Destination Semester",
        empty_label="Select a semester",
    )

    def __init__(self, *args, student, **kwargs):
        super().__init__(*args, **kwargs)

        self.student = student

        self.fields['destination_semester'].queryset = (
            Semester.objects.filter(
                is_active=True,
                academic_session__department=student.department,
            ).select_related('academic_session')
        )

    def clean_destination_semester(self):
        semester = self.cleaned_data['destination_semester']

        if semester.pk == self.student.semester_id:
            raise forms.ValidationError(
                "The student is already assigned to this semester."
            )

        return semester

class BulkStudentPromotionForm(forms.Form):

    destination_semester = forms.ModelChoiceField(
        queryset=Semester.objects.none(),
        label="Destination Semester",
        empty_label="Select a semester",
    )

    def __init__(self, *args, department, **kwargs):
        super().__init__(*args, **kwargs)

        self.fields['destination_semester'].queryset = (
            Semester.objects.filter(
                is_active=True,
                academic_session__department=department,
            ).select_related('academic_session')
        )
