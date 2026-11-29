from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from accounts.models import User

from .forms import (
    AcademicSessionForm,
    DepartmentForm,
    SemesterForm,
    SemesterSubjectForm,
    SubjectForm,
    TimetableForm,
)
from .models import (
    AcademicSession,
    Department,
    Semester,
    SemesterSubject,
    Subject,
    Timetable,
)

def administrator_required(view_func):
    """Require an authenticated administrator or superuser."""

    @login_required
    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        if not (
            request.user.is_superuser
            or getattr(request.user, "role", None) == User.Role.ADMINISTRATOR
        ):
            return HttpResponseForbidden(
                "You are not authorized to manage academic records."
            )
        return view_func(request, *args, **kwargs)

    return _wrapped


def _list_page(request, queryset, *, title, description, columns, row_builder, create_url_name):
    search_query = request.GET.get("q", "").strip()
    paginator = Paginator(queryset, 15)
    page_obj = paginator.get_page(request.GET.get("page"))
    rows = [row_builder(obj) for obj in page_obj.object_list]

    context = {
        "page_title": title,
        "page_description": description,
        "columns": columns,
        "rows": rows,
        "page_obj": page_obj,
        "search_query": search_query,
        "total_count": paginator.count,
        "create_url": reverse(create_url_name),
        "active_module": "academic",
    }
    return render(request, "academics/academic_list.html", context)


def _form_page(request, *, form_class, title, description, list_url_name, instance=None):
    is_edit = instance is not None
    form = form_class(request.POST or None, instance=instance)

    if request.method == "POST" and form.is_valid():
        saved_object = form.save()
        action = "updated" if is_edit else "created"
        messages.success(request, f"{title} was {action} successfully.")
        return redirect(list_url_name)

    return render(
        request,
        "academics/academic_form.html",
        {
            "page_title": f"{'Edit' if is_edit else 'Add'} {title}",
            "page_description": description,
            "form": form,
            "list_url": reverse(list_url_name),
            "submit_label": "Save changes" if is_edit else f"Create {title}",
            "active_module": "academic",
        },
    )


def _toggle_status(request, obj, list_url_name, label):
    obj.is_active = not obj.is_active
    obj.save(update_fields=["is_active"])
    state = "activated" if obj.is_active else "deactivated"
    messages.success(request, f"{label} was {state} successfully.")
    return redirect(list_url_name)


@administrator_required
def department_list(request):
    queryset = Department.objects.all()
    q = request.GET.get("q", "").strip()
    if q:
        queryset = queryset.filter(Q(name__icontains=q) | Q(code__icontains=q))
    return _list_page(
        request, queryset, title="Departments",
        description="Create and maintain the departments that own academic sessions and subjects.",
        columns=["Department", "Code", "Created", "Status"],
        row_builder=lambda obj: {
            "values": [obj.name, obj.code, obj.created_at.strftime("%d %b %Y"), "Active" if obj.is_active else "Inactive"],
            "is_active": obj.is_active,
            "edit_url": reverse("academics:department_edit", args=[obj.pk]),
            "toggle_url": reverse("academics:department_toggle", args=[obj.pk]),
            "toggle_label": "Deactivate" if obj.is_active else "Activate",
        },
        create_url_name="academics:department_create",
    )


@administrator_required
def department_create(request):
    return _form_page(request, form_class=DepartmentForm, title="Department", description="Enter the department name and unique department code.", list_url_name="academics:department_list")


@administrator_required
def department_edit(request, pk):
    obj = get_object_or_404(Department, pk=pk)
    return _form_page(request, form_class=DepartmentForm, title="Department", description="Update the department details and active status.", list_url_name="academics:department_list", instance=obj)


@administrator_required
@require_POST
def department_toggle(request, pk):
    obj = get_object_or_404(Department, pk=pk)
    return _toggle_status(request, obj, "academics:department_list", "Department")


@administrator_required
def academic_session_list(request):
    queryset = AcademicSession.objects.select_related("department").all()
    q = request.GET.get("q", "").strip()
    if q:
        queryset = queryset.filter(Q(name__icontains=q) | Q(department__name__icontains=q) | Q(department__code__icontains=q))
    return _list_page(
        request, queryset, title="Academic Sessions",
        description="Manage academic years, their owning department and date ranges.",
        columns=["Session", "Department", "Start date", "End date", "Status"],
        row_builder=lambda obj: {
            "values": [obj.name, obj.department.name, obj.start_date.strftime("%d %b %Y"), obj.end_date.strftime("%d %b %Y"), "Active" if obj.is_active else "Inactive"],
            "is_active": obj.is_active,
            "edit_url": reverse("academics:academic_session_edit", args=[obj.pk]),
            "toggle_url": reverse("academics:academic_session_toggle", args=[obj.pk]),
            "toggle_label": "Deactivate" if obj.is_active else "Activate",
        },
        create_url_name="academics:academic_session_create",
    )


@administrator_required
def academic_session_create(request):
    return _form_page(request, form_class=AcademicSessionForm, title="Academic Session", description="Create an academic session and set its department and date range.", list_url_name="academics:academic_session_list")


@administrator_required
def academic_session_edit(request, pk):
    obj = get_object_or_404(AcademicSession, pk=pk)
    return _form_page(request, form_class=AcademicSessionForm, title="Academic Session", description="Update the session details and date range.", list_url_name="academics:academic_session_list", instance=obj)


@administrator_required
@require_POST
def academic_session_toggle(request, pk):
    obj = get_object_or_404(AcademicSession, pk=pk)
    return _toggle_status(request, obj, "academics:academic_session_list", "Academic session")


@administrator_required
def semester_list(request):
    queryset = Semester.objects.select_related("academic_session", "academic_session__department").all()
    q = request.GET.get("q", "").strip()
    if q:
        queryset = queryset.filter(Q(name__icontains=q) | Q(academic_session__name__icontains=q) | Q(academic_session__department__name__icontains=q))
    return _list_page(
        request, queryset, title="Semesters",
        description="Manage semesters and connect them to their academic sessions.",
        columns=["Semester", "Academic session", "Start date", "End date", "Status"],
        row_builder=lambda obj: {
            "values": [obj.name, obj.academic_session.name, obj.start_date.strftime("%d %b %Y"), obj.end_date.strftime("%d %b %Y"), "Active" if obj.is_active else "Inactive"],
            "is_active": obj.is_active,
            "edit_url": reverse("academics:semester_edit", args=[obj.pk]),
            "toggle_url": reverse("academics:semester_toggle", args=[obj.pk]),
            "toggle_label": "Deactivate" if obj.is_active else "Activate",
        },
        create_url_name="academics:semester_create",
    )


@administrator_required
def semester_create(request):
    return _form_page(request, form_class=SemesterForm, title="Semester", description="Create a semester within an existing academic session.", list_url_name="academics:semester_list")


@administrator_required
def semester_edit(request, pk):
    obj = get_object_or_404(Semester, pk=pk)
    return _form_page(request, form_class=SemesterForm, title="Semester", description="Update the semester details and date range.", list_url_name="academics:semester_list", instance=obj)


@administrator_required
@require_POST
def semester_toggle(request, pk):
    obj = get_object_or_404(Semester, pk=pk)
    return _toggle_status(request, obj, "academics:semester_list", "Semester")


@administrator_required
def subject_list(request):
    queryset = Subject.objects.select_related("department").all()
    q = request.GET.get("q", "").strip()
    if q:
        queryset = queryset.filter(Q(name__icontains=q) | Q(code__icontains=q) | Q(department__name__icontains=q))
    return _list_page(
        request, queryset, title="Subjects",
        description="Maintain the department subject catalogue, codes and credit hours.",
        columns=["Subject", "Code", "Department", "Credit hours", "Status"],
        row_builder=lambda obj: {
            "values": [obj.name, obj.code, obj.department.name, obj.credit_hours, "Active" if obj.is_active else "Inactive"],
            "is_active": obj.is_active,
            "edit_url": reverse("academics:subject_edit", args=[obj.pk]),
            "toggle_url": reverse("academics:subject_toggle", args=[obj.pk]),
            "toggle_label": "Deactivate" if obj.is_active else "Activate",
        },
        create_url_name="academics:subject_create",
    )


@administrator_required
def subject_create(request):
    return _form_page(request, form_class=SubjectForm, title="Subject", description="Create a subject and define its code and credit hours.", list_url_name="academics:subject_list")


@administrator_required
def subject_edit(request, pk):
    obj = get_object_or_404(Subject, pk=pk)
    return _form_page(request, form_class=SubjectForm, title="Subject", description="Update the subject details and active status.", list_url_name="academics:subject_list", instance=obj)


@administrator_required
@require_POST
def subject_toggle(request, pk):
    obj = get_object_or_404(Subject, pk=pk)
    return _toggle_status(request, obj, "academics:subject_list", "Subject")


@administrator_required
def semester_subject_list(request):
    queryset = SemesterSubject.objects.select_related(
        "semester", "semester__academic_session", "subject", "subject__department"
    ).all()
    q = request.GET.get("q", "").strip()
    if q:
        queryset = queryset.filter(
            Q(semester__name__icontains=q)
            | Q(semester__academic_session__name__icontains=q)
            | Q(subject__name__icontains=q)
            | Q(subject__code__icontains=q)
        )
    return _list_page(
        request, queryset, title="Semester Subjects",
        description="Offer existing subjects in the relevant semesters. A subject can be offered once per semester.",
        columns=["Subject", "Subject code", "Semester", "Academic session", "Status"],
        row_builder=lambda obj: {
            "values": [obj.subject.name, obj.subject.code, obj.semester.name, obj.semester.academic_session.name, "Active" if obj.is_active else "Inactive"],
            "is_active": obj.is_active,
            "edit_url": reverse("academics:semester_subject_edit", args=[obj.pk]),
            "toggle_url": reverse("academics:semester_subject_toggle", args=[obj.pk]),
            "toggle_label": "Deactivate" if obj.is_active else "Activate",
        },
        create_url_name="academics:semester_subject_create",
    )
@administrator_required
def timetable_list(request):
    queryset = Timetable.objects.select_related(
        "semester_subject",
        "semester_subject__semester",
        "semester_subject__semester__academic_session",
        "semester_subject__subject",
        "teacher",
        "teacher__user",
    ).all()

    q = request.GET.get("q", "").strip()
    if q:
        queryset = queryset.filter(
            Q(semester_subject__semester__name__icontains=q)
            | Q(semester_subject__subject__name__icontains=q)
            | Q(semester_subject__subject__code__icontains=q)
            | Q(teacher__user__first_name__icontains=q)
            | Q(teacher__user__last_name__icontains=q)
            | Q(classroom__icontains=q)
        )

    return _list_page(
        request,
        queryset,
        title="Timetable",
        description="Schedule classes, assign teachers, and manage weekly lecture times.",
        columns=[
            "Subject",
            "Semester",
            "Teacher",
            "Day",
            "Start time",
            "End time",
            "Classroom",
            "Status",
        ],
        row_builder=lambda obj: {
            "values": [
                obj.semester_subject.subject.name,
                obj.semester_subject.semester.name,
                obj.teacher.user.get_full_name() or obj.teacher.user.username,
                obj.get_day_display(),
                obj.start_time.strftime("%I:%M %p"),
                obj.end_time.strftime("%I:%M %p"),
                obj.classroom or "Not assigned",
                "Active" if obj.is_active else "Inactive",
            ],
            "is_active": obj.is_active,
            "edit_url": reverse(
                "academics:timetable_edit", args=[obj.pk]
            ),
            "toggle_url": reverse(
                "academics:timetable_toggle", args=[obj.pk]
            ),
            "toggle_label": "Deactivate" if obj.is_active else "Activate",
        },
        create_url_name="academics:timetable_create",
    )


@administrator_required
def timetable_create(request):
    return _form_page(
        request,
        form_class=TimetableForm,
        title="Timetable Entry",
        description="Schedule a subject, assign its teacher, and define the lecture time.",
        list_url_name="academics:timetable_list",
    )


@administrator_required
def timetable_edit(request, pk):
    obj = get_object_or_404(Timetable, pk=pk)

    return _form_page(
        request,
        form_class=TimetableForm,
        title="Timetable Entry",
        description="Update the scheduled class, assigned teacher, and lecture details.",
        list_url_name="academics:timetable_list",
        instance=obj,
    )


@administrator_required
@require_POST
def timetable_toggle(request, pk):
    obj = get_object_or_404(Timetable, pk=pk)

    return _toggle_status(
        request,
        obj,
        "academics:timetable_list",
        "Timetable entry",
    )

@administrator_required
def semester_subject_create(request):
    return _form_page(request, form_class=SemesterSubjectForm, title="Semester Subject", description="Connect an existing subject to an existing semester.", list_url_name="academics:semester_subject_list")


@administrator_required
def semester_subject_edit(request, pk):
    obj = get_object_or_404(SemesterSubject, pk=pk)
    return _form_page(request, form_class=SemesterSubjectForm, title="Semester Subject", description="Update the semester subject offering and active status.", list_url_name="academics:semester_subject_list", instance=obj)


@administrator_required
@require_POST
def semester_subject_toggle(request, pk):
    obj = get_object_or_404(SemesterSubject, pk=pk)
    return _toggle_status(request, obj, "academics:semester_subject_list", "Semester subject offering")
