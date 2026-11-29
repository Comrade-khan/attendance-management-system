from datetime import date
from pathlib import Path
from xml.sax.saxutils import escape

from accounts.models import User, StudentProfile
from system_settings.utils import (
    can_students_export_reports,
    get_late_attendance_credit,
    get_attendance_threshold,
)

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import HttpResponse
from django.utils import timezone

from attendance.models import AttendanceRecord

from openpyxl import Workbook
from openpyxl.chart import DoughnutChart, Reference
from openpyxl.chart.shapes import GraphicalProperties
from openpyxl.drawing.image import Image as ExcelImage
from openpyxl.formatting.rule import CellIsRule
from openpyxl.styles import (
    Alignment,
    Border,
    Font,
    PatternFill,
    Side,
)
from openpyxl.utils import get_column_letter

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import (
    Image as PDFImage,
    KeepTogether,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)


# -----------------------------------------------------------------------------
# University identity and shared design palette
# -----------------------------------------------------------------------------

UNIVERSITY_NAME = 'The Islamia University of Bahawalpur'
CAMPUS_NAME = 'Bahawalnagar Campus'
DEFAULT_DEPARTMENT = 'Department of Software Engineering'
SYSTEM_NAME = 'Attendance Management System'
LOGO_PATH = Path(settings.BASE_DIR) / 'static' / 'images' / 'university_emblem.png'

FOREST = '263F32'
SIDEBAR_GREEN = '344C3E'
SAGE = '587967'
IVORY = 'F7F6F1'
ALT_ROW = 'EEF2EE'
GOLD = 'D8AF45'
PRESENT = '247A50'
LATE = 'D99A27'
ABSENT = 'C44747'
EXCUSED = '718096'
WHITE = 'FFFFFF'
INK = '26332B'
MUTED = '66746B'
BORDER = 'D5DED7'

STATUS_EXCEL_COLORS = {
    'Present': 'DCEFE3',
    'Late': 'FFF0C9',
    'Absent': 'F9DEDE',
    'Excused': 'E7ECF2',
}
STATUS_PDF_COLORS = {
    'Present': '#247A50',
    'Late': '#B77912',
    'Absent': '#C44747',
    'Excused': '#718096',
}


def get_filtered_attendance_records(request):
    """Return submitted records, restricted to the requesting user's permissions."""

    is_administrator = (
        request.user.is_superuser
        or request.user.role == User.Role.ADMINISTRATOR
    )

    is_student = request.user.role == User.Role.STUDENT

    if is_student:
        if not can_students_export_reports():
            raise PermissionDenied(
                'Student attendance report exports are disabled by the administrator.'
            )

        try:
            student_profile = request.user.student_profile
        except StudentProfile.DoesNotExist:
            raise PermissionDenied('Student profile not found.')

        records = AttendanceRecord.objects.filter(
            student_id=student_profile.pk,
            session__is_submitted=True,
        )

    elif is_administrator:
        records = AttendanceRecord.objects.filter(
            session__is_submitted=True,
        )

    else:
        raise PermissionDenied(
            'You are not authorized to export attendance reports.'
        )

    records = (
        records
        .select_related(
            'student__user',
            'session__timetable__semester_subject__subject',
            'session__timetable__semester_subject__semester__academic_session',
        )
        .order_by(
            '-session__date',
            'student__roll_number',
        )
    )

    filter_fields = {
        'academic_session': (
            'session__timetable__semester_subject__semester__academic_session_id'
        ),
        'semester': 'session__timetable__semester_subject__semester_id',
        'subject': 'session__timetable__semester_subject__subject_id',
    }

    # Student identity is enforced above. Never accept a student ID from GET
    # for student exports.
    if is_administrator:
        filter_fields['student'] = 'student_id'

    for parameter, field in filter_fields.items():
        try:
            value = int(request.GET.get(parameter, 0))
        except (TypeError, ValueError):
            value = 0

        if value > 0:
            records = records.filter(**{field: value})

    start_date_value = request.GET.get('start_date', '').strip()
    end_date_value = request.GET.get('end_date', '').strip()

    try:
        start_date = date.fromisoformat(start_date_value) if start_date_value else None
        end_date = date.fromisoformat(end_date_value) if end_date_value else None
    except ValueError:
        start_date = None
        end_date = None

    if start_date and end_date and start_date > end_date:
        start_date = None
        end_date = None

    if start_date:
        records = records.filter(session__date__gte=start_date)

    if end_date:
        records = records.filter(session__date__lte=end_date)

    return records


def get_export_rows(records):
    """Prepare common detail rows for PDF and Excel."""

    rows = []

    for record in records:
        student = record.student
        user = student.user
        semester_subject = record.session.timetable.semester_subject
        subject = semester_subject.subject
        semester = semester_subject.semester

        rows.append([
            user.get_full_name() or user.username,
            student.roll_number,
            student.registration_number,
            semester.academic_session.name,
            semester.name,
            subject.name,
            subject.code,
            record.session.date.strftime('%d-%m-%Y'),
            record.get_status_display(),
            record.remarks or '',
        ])

    return rows


def new_attendance_counts():
    return {
        'total': 0,
        'present': 0,
        'late': 0,
        'absent': 0,
        'excused': 0,
    }


def add_attendance_status(stats, status):
    stats['total'] += 1

    if status == AttendanceRecord.Status.PRESENT:
        stats['present'] += 1
    elif status == AttendanceRecord.Status.LATE:
        stats['late'] += 1
    elif status == AttendanceRecord.Status.ABSENT:
        stats['absent'] += 1
    elif status == AttendanceRecord.Status.EXCUSED:
        stats['excused'] += 1


def finalize_attendance_stats(stats, late_credit):
    """Apply the configured attendance policy to a group of records."""

    # Excused records are intentionally excluded from the denominator,
    # matching the existing attendance policy.
    countable = stats['present'] + stats['late'] + stats['absent']
    attendance_credits = stats['present'] + (stats['late'] * late_credit / 100)

    stats['countable'] = countable
    stats['attendance_credits'] = round(attendance_credits, 2)
    stats['percentage'] = (
        round((attendance_credits / countable) * 100, 1)
        if countable else 0
    )

    return stats


def get_attendance_summaries(records, late_credit):
    """Build summaries while keeping lecture sessions separate from attendance records.

    ``total`` remains the number of individual AttendanceRecord rows. It is
    intentionally retained for student-wise totals and all existing status / 
    percentage calculations. ``total_lectures`` counts distinct AttendanceSession
    IDs and is used for overall and subject-wise lecture totals.
    """

    overall = new_attendance_counts()
    overall_session_ids = set()
    students = {}
    subjects = {}

    for record in records:
        add_attendance_status(overall, record.status)
        overall_session_ids.add(record.session_id)

        student = record.student
        semester_subject = record.session.timetable.semester_subject
        subject = semester_subject.subject
        semester = semester_subject.semester

        if student.id not in students:
            students[student.id] = {
                'student_name': student.user.get_full_name() or student.user.username,
                'roll_number': student.roll_number,
                **new_attendance_counts(),
            }

        # Keep each student's recorded attendance rows and percentage logic unchanged.
        add_attendance_status(students[student.id], record.status)

        if semester_subject.id not in subjects:
            subjects[semester_subject.id] = {
                'subject_name': subject.name,
                'subject_code': subject.code,
                'semester_name': f'{semester.academic_session.name} - {semester.name}',
                'lecture_session_ids': set(),
                **new_attendance_counts(),
            }

        subject_stats = subjects[semester_subject.id]
        subject_stats['lecture_session_ids'].add(record.session_id)
        add_attendance_status(subject_stats, record.status)

    overall['total_lectures'] = len(overall_session_ids)
    overall['attendance_records'] = overall['total']
    overall = finalize_attendance_stats(overall, late_credit)

    student_summary = []
    for stats in students.values():
        finalize_attendance_stats(stats, late_credit)
        # ``total`` is deliberately still the per-student number of records.
        stats['attendance_records'] = stats['total']
        student_summary.append(stats)

    student_summary.sort(key=lambda item: item['roll_number'])

    subject_summary = []
    for stats in subjects.values():
        stats['total_lectures'] = len(stats.pop('lecture_session_ids'))
        stats['attendance_records'] = stats['total']
        finalize_attendance_stats(stats, late_credit)
        subject_summary.append(stats)

    subject_summary.sort(key=lambda item: (item['semester_name'], item['subject_name']))

    return overall, student_summary, subject_summary


def check_report_permission(request):
    is_administrator = (
        request.user.is_superuser
        or request.user.role == User.Role.ADMINISTRATOR
    )
    is_student = request.user.role == User.Role.STUDENT

    if is_administrator:
        return

    if is_student:
        if not can_students_export_reports():
            raise PermissionDenied(
                'Student attendance report exports are disabled by the administrator.'
            )
        try:
            request.user.student_profile
        except StudentProfile.DoesNotExist:
            raise PermissionDenied('Student profile not found.')
        return

    raise PermissionDenied('You are not authorized to export attendance reports.')


def _unique_values(values):
    result = []
    for value in values:
        if value and value not in result:
            result.append(value)
    return result


def get_report_metadata(records, request):
    """Collect the selected academic/report context from the filtered records."""

    sessions = _unique_values([
        record.session.timetable.semester_subject.semester.academic_session.name
        for record in records
    ])
    semesters = _unique_values([
        record.session.timetable.semester_subject.semester.name
        for record in records
    ])
    subjects = _unique_values([
        f'{record.session.timetable.semester_subject.subject.name} '
        f'({record.session.timetable.semester_subject.subject.code})'
        for record in records
    ])
    teachers = []
    departments = []

    for record in records:
        timetable = record.session.timetable
        teacher_profile = getattr(timetable, 'teacher', None)
        teacher_user = getattr(teacher_profile, 'user', None)
        teacher_name = (
            teacher_user.get_full_name() or teacher_user.username
            if teacher_user else None
        )
        if teacher_name:
            teachers.append(teacher_name)

        department = getattr(timetable.semester_subject.subject, 'department', None)
        department_name = getattr(department, 'name', None)
        if department_name:
            departments.append(department_name)

    sessions = _unique_values(sessions)
    semesters = _unique_values(semesters)
    subjects = _unique_values(subjects)
    teachers = _unique_values(teachers)
    departments = _unique_values(departments)

    start_value = request.GET.get('start_date', '').strip()
    end_value = request.GET.get('end_date', '').strip()

    try:
        selected_start = date.fromisoformat(start_value) if start_value else None
    except ValueError:
        selected_start = None
    try:
        selected_end = date.fromisoformat(end_value) if end_value else None
    except ValueError:
        selected_end = None

    record_dates = [record.session.date for record in records]
    start_date = selected_start or (min(record_dates) if record_dates else None)
    end_date = selected_end or (max(record_dates) if record_dates else None)

    session_filter_selected = bool(request.GET.get('academic_session'))
    semester_filter_selected = bool(request.GET.get('semester'))
    subject_filter_selected = bool(request.GET.get('subject'))

    department_label = DEFAULT_DEPARTMENT
    if len(departments) == 1:
        department_label = departments[0]
        if not department_label.lower().startswith('department of '):
            department_label = f'Department of {department_label}'

    return {
        'university': UNIVERSITY_NAME,
        'campus': CAMPUS_NAME,
        'department': department_label,
        'academic_session': (
            ', '.join(sessions) if session_filter_selected and sessions
            else ('Selected Academic Session' if session_filter_selected else 'All Academic Sessions')
        ),
        'semester': (
            ', '.join(semesters) if semester_filter_selected and semesters
            else ('Selected Semester' if semester_filter_selected else 'All Semesters')
        ),
        'subject': (
            ', '.join(subjects) if subject_filter_selected and subjects
            else ('Selected Subject' if subject_filter_selected else 'All Subjects')
        ),
        'teacher': ', '.join(teachers) if teachers else 'All Teachers / Not Available',
        'report_date': timezone.localdate().strftime('%d-%m-%Y'),
        'date_range': (
            f'{start_date.strftime("%d-%m-%Y") if start_date else "Start not specified"}'
            f' to {end_date.strftime("%d-%m-%Y") if end_date else "End not specified"}'
        ),
    }


# -----------------------------------------------------------------------------
# Excel styling helpers
# -----------------------------------------------------------------------------


def _excel_fill(hex_color):
    return PatternFill(fill_type='solid', fgColor=hex_color)


def _style_excel_title(worksheet, last_column, report_title):
    last_letter = get_column_letter(last_column)
    worksheet.sheet_view.showGridLines = False
    worksheet.merge_cells(start_row=1, start_column=2, end_row=1, end_column=last_column)
    worksheet.merge_cells(start_row=2, start_column=2, end_row=2, end_column=last_column)
    worksheet.merge_cells(start_row=3, start_column=2, end_row=3, end_column=last_column)
    worksheet.merge_cells(start_row=4, start_column=1, end_row=4, end_column=last_column)
    worksheet.merge_cells(start_row=5, start_column=1, end_row=5, end_column=last_column)

    if LOGO_PATH.exists():
        logo = ExcelImage(str(LOGO_PATH))
        logo.width = 58
        logo.height = 58
        worksheet.add_image(logo, 'A1')
    else:
        worksheet['A1'] = 'IUB'
        worksheet['A1'].font = Font(name='Aptos Display', size=17, bold=True, color=GOLD)
        worksheet['A1'].alignment = Alignment(horizontal='center', vertical='center')

    worksheet['B1'] = UNIVERSITY_NAME
    worksheet['B1'].font = Font(name='Aptos Display', size=17, bold=True, color=WHITE)
    worksheet['B1'].alignment = Alignment(horizontal='center', vertical='center')
    worksheet['B2'] = CAMPUS_NAME
    worksheet['B2'].font = Font(name='Aptos', size=13, bold=True, color=WHITE)
    worksheet['B2'].alignment = Alignment(horizontal='center', vertical='center')
    worksheet['B3'] = DEFAULT_DEPARTMENT
    worksheet['B3'].font = Font(name='Aptos', size=11, color=WHITE)
    worksheet['B3'].alignment = Alignment(horizontal='center', vertical='center')

    for row in range(1, 4):
        for column in range(1, last_column + 1):
            worksheet.cell(row=row, column=column).fill = _excel_fill(FOREST)

    worksheet.cell(row=4, column=1, value=SYSTEM_NAME)
    worksheet.cell(row=4, column=1).font = Font(name='Aptos', size=12, bold=True, color=INK)
    worksheet.cell(row=4, column=1).fill = _excel_fill(GOLD)
    worksheet.cell(row=4, column=1).alignment = Alignment(horizontal='center', vertical='center')

    worksheet.cell(row=5, column=1, value=report_title)
    worksheet.cell(row=5, column=1).font = Font(name='Aptos Display', size=15, bold=True, color=FOREST)
    worksheet.cell(row=5, column=1).fill = _excel_fill(IVORY)
    worksheet.cell(row=5, column=1).alignment = Alignment(horizontal='center', vertical='center')

    worksheet.row_dimensions[1].height = 27
    worksheet.row_dimensions[2].height = 23
    worksheet.row_dimensions[3].height = 21
    worksheet.row_dimensions[4].height = 25
    worksheet.row_dimensions[5].height = 29
    worksheet.sheet_properties.pageSetUpPr.fitToPage = True
    worksheet.page_setup.fitToWidth = 1
    worksheet.page_setup.fitToHeight = 0
    worksheet.page_setup.orientation = 'landscape'
    worksheet.page_setup.paperSize = worksheet.PAPERSIZE_A4
    worksheet.page_margins.left = 0.25
    worksheet.page_margins.right = 0.25
    worksheet.page_margins.top = 0.45
    worksheet.page_margins.bottom = 0.45
    worksheet.oddHeader.center.text = '&BThe Islamia University of Bahawalpur'
    worksheet.oddFooter.center.text = 'Attendance Management System  •  Page &P of &N'
    worksheet.oddFooter.center.size = 8
    worksheet.oddFooter.center.font = 'Arial,Regular'
    worksheet.freeze_panes = 'A8'


def _style_metadata_cells(worksheet, metadata, last_column):
    # Metadata occupies rows 6-7 in three paired label/value groups.
    fields = [
        ('Academic Session', metadata['academic_session']),
        ('Semester', metadata['semester']),
        ('Subject', metadata['subject']),
        ('Teacher', metadata['teacher']),
        ('Report Date', metadata['report_date']),
        ('Date Range', metadata['date_range']),
    ]
    group_count = 3
    for index, (label, value) in enumerate(fields):
        row = 6 + (index // group_count)
        group = index % group_count
        start_col = 1 + group * 4
        label_cell = worksheet.cell(row=row, column=start_col, value=label)
        value_cell = worksheet.cell(row=row, column=start_col + 1, value=value)
        worksheet.merge_cells(start_row=row, start_column=start_col + 1,
                              end_row=row, end_column=min(start_col + 3, last_column))
        label_cell.font = Font(name='Aptos', size=8, bold=True, color=FOREST)
        label_cell.fill = _excel_fill('E2EAE3')
        label_cell.alignment = Alignment(vertical='center', wrap_text=True)
        value_cell.font = Font(name='Aptos', size=8, color=INK)
        value_cell.fill = _excel_fill(IVORY)
        value_cell.alignment = Alignment(vertical='center', wrap_text=True)
        for col in range(start_col, min(start_col + 4, last_column + 1)):
            worksheet.cell(row=row, column=col).border = Border(
                bottom=Side(style='thin', color=BORDER)
            )
    worksheet.row_dimensions[6].height = 30
    worksheet.row_dimensions[7].height = 30


def _style_table_header(worksheet, row_number, first_col, last_col):
    for column in range(first_col, last_col + 1):
        cell = worksheet.cell(row=row_number, column=column)
        cell.font = Font(name='Aptos', size=9, bold=True, color=WHITE)
        cell.fill = _excel_fill(SAGE)
        cell.alignment = Alignment(horizontal='center', vertical='center', wrap_text=True)
        cell.border = Border(
            top=Side(style='thin', color=FOREST),
            bottom=Side(style='thin', color=FOREST),
        )
    worksheet.row_dimensions[row_number].height = 34


def _style_data_rows(worksheet, first_row, last_row, first_col, last_col):
    for row_number in range(first_row, last_row + 1):
        fill_color = WHITE if row_number % 2 else ALT_ROW
        for column in range(first_col, last_col + 1):
            cell = worksheet.cell(row=row_number, column=column)
            cell.fill = _excel_fill(fill_color)
            cell.font = Font(name='Aptos', size=9, color=INK)
            cell.alignment = Alignment(vertical='center', wrap_text=True)
            cell.border = Border(bottom=Side(style='hair', color=BORDER))
        worksheet.row_dimensions[row_number].height = 23


def _add_report_metadata_block(worksheet, metadata, last_column):
    _style_metadata_cells(worksheet, metadata, last_column)
    worksheet.cell(row=8, column=1, value=f"Department: {metadata['department']}")
    worksheet.merge_cells(start_row=8, start_column=1, end_row=8, end_column=last_column)
    cell = worksheet.cell(row=8, column=1)
    cell.font = Font(name='Aptos', size=8, italic=True, color=MUTED)
    cell.alignment = Alignment(vertical='center')
    worksheet.row_dimensions[8].height = 20


@login_required
def export_attendance_excel(request):
    check_report_permission(request)

    records = list(get_filtered_attendance_records(request))
    late_credit = get_late_attendance_credit()
    threshold = get_attendance_threshold()
    rows = get_export_rows(records)
    metadata = get_report_metadata(records, request)

    overall, student_summary, subject_summary = get_attendance_summaries(
        records, late_credit
    )

    workbook = Workbook()
    workbook.properties.title = 'University Attendance Report'
    workbook.properties.subject = 'Attendance summary and detailed records'
    workbook.properties.creator = SYSTEM_NAME
    workbook.properties.description = (
        f'{UNIVERSITY_NAME} - {CAMPUS_NAME} - Attendance Report'
    )

    # -----------------------------------------------------------------
    # Sheet 1: Attendance Summary dashboard
    # -----------------------------------------------------------------
    summary_sheet = workbook.active
    summary_sheet.title = 'Attendance Summary'
    _style_excel_title(summary_sheet, 12, 'ATTENDANCE REPORT DASHBOARD')
    _add_report_metadata_block(summary_sheet, metadata, 12)

    # Six matching KPI cards.
    kpis = [
        ('TOTAL LECTURES', overall['total_lectures'], FOREST, WHITE),
        ('PRESENT', overall['present'], PRESENT, WHITE),
        ('LATE', overall['late'], GOLD, INK),
        ('ABSENT', overall['absent'], ABSENT, WHITE),
        ('EXCUSED', overall['excused'], EXCUSED, WHITE),
        ('ATTENDANCE %', overall['percentage'] / 100, SAGE, WHITE),
    ]
    card_starts = [1, 3, 5, 7, 9, 11]
    for (label, value, fill_color, font_color), start_col in zip(kpis, card_starts):
        end_col = start_col + 1
        summary_sheet.merge_cells(start_row=10, start_column=start_col,
                                  end_row=10, end_column=end_col)
        summary_sheet.merge_cells(start_row=11, start_column=start_col,
                                  end_row=12, end_column=end_col)
        label_cell = summary_sheet.cell(row=10, column=start_col, value=label)
        value_cell = summary_sheet.cell(row=11, column=start_col, value=value)
        for row_num in range(10, 13):
            for col_num in range(start_col, end_col + 1):
                summary_sheet.cell(row=row_num, column=col_num).fill = _excel_fill(fill_color)
                summary_sheet.cell(row=row_num, column=col_num).border = Border(
                    left=Side(style='thin', color=WHITE),
                    right=Side(style='thin', color=WHITE),
                    top=Side(style='thin', color=WHITE),
                    bottom=Side(style='thin', color=WHITE),
                )
        label_cell.font = Font(name='Aptos', size=8, bold=True, color=font_color)
        label_cell.alignment = Alignment(horizontal='center', vertical='center')
        value_cell.font = Font(name='Aptos Display', size=19, bold=True, color=font_color)
        value_cell.alignment = Alignment(horizontal='center', vertical='center')
        if label == 'ATTENDANCE %':
            value_cell.number_format = '0.0%'

    summary_sheet.row_dimensions[10].height = 22
    summary_sheet.row_dimensions[11].height = 25
    summary_sheet.row_dimensions[12].height = 20

    # Detailed overall metrics table.
    summary_sheet.merge_cells('A14:C14')
    summary_sheet['A14'] = 'OVERALL ATTENDANCE BREAKDOWN'
    summary_sheet['A14'].font = Font(name='Aptos', size=10, bold=True, color=WHITE)
    summary_sheet['A14'].fill = _excel_fill(FOREST)
    summary_sheet['A14'].alignment = Alignment(horizontal='center', vertical='center')

    summary_headers = ['Metric', 'Value', 'Notes']
    for col, value in enumerate(summary_headers, start=1):
        summary_sheet.cell(row=15, column=col, value=value)
    _style_table_header(summary_sheet, 15, 1, 3)

    summary_data = [
        ('Total Recorded Lectures', overall['total_lectures'], 'Distinct lecture sessions'),
        ('Total Attendance Records', overall['attendance_records'], 'One student entry per lecture'),
        ('Countable Attendance Records', overall['countable'], 'Present + Late + Absent records'),
        ('Present', overall['present'], 'Full attendance credit'),
        ('Late', overall['late'], f'{late_credit}% attendance credit per late entry'),
        ('Absent', overall['absent'], 'No attendance credit'),
        ('Excused', overall['excused'], 'Excluded from percentage denominator'),
        ('Late Attendance Credit', f'{late_credit}%', 'Configured in System Settings'),
        ('Attendance Credits', overall['attendance_credits'], 'Present + weighted Late'),
        ('Attendance Percentage', overall['percentage'] / 100, 'Calculated using countable attendance records'),
        ('Required Attendance Threshold', threshold / 100, 'Configured in System Settings'),
    ]
    for item in summary_data:
        summary_sheet.append(list(item))
    _style_data_rows(summary_sheet, 16, 15 + len(summary_data), 1, 3)
    for row_num in (25, 26):
        summary_sheet.cell(row=row_num, column=2).number_format = '0.0%'
    summary_sheet.column_dimensions['A'].width = 23
    summary_sheet.column_dimensions['B'].width = 15
    summary_sheet.column_dimensions['C'].width = 36

    # Doughnut chart uses the same status counts as the report summary.
    chart_start_row = 15
    summary_sheet['N1'] = 'Status'
    summary_sheet['O1'] = 'Count'
    chart_statuses = [
        ('Present', overall['present']),
        ('Late', overall['late']),
        ('Absent', overall['absent']),
        ('Excused', overall['excused']),
    ]
    for index, (label, count) in enumerate(chart_statuses, start=2):
        summary_sheet.cell(row=index, column=14, value=label)
        summary_sheet.cell(row=index, column=15, value=count)
    chart = DoughnutChart()
    # The chart source values are intentionally stored in hidden columns N:O.
    # Include hidden cells so the chart remains visible in Excel and LibreOffice.
    chart.visible_cells_only = False
    chart.title = 'Attendance Status Distribution'
    chart.style = 10
    chart.holeSize = 58
    chart.height = 8.2
    chart.width = 15.5
    chart.add_data(Reference(summary_sheet, min_col=15, min_row=1, max_row=5), titles_from_data=True)
    chart.set_categories(Reference(summary_sheet, min_col=14, min_row=2, max_row=5))
    chart.legend.position = 'b'
    chart.dataLabels = None
    chart.series[0].data_points = []
    from openpyxl.chart.series import DataPoint
    chart.series[0].data_points = [
        DataPoint(idx=0, spPr=GraphicalProperties(solidFill=PRESENT)),
        DataPoint(idx=1, spPr=GraphicalProperties(solidFill=GOLD)),
        DataPoint(idx=2, spPr=GraphicalProperties(solidFill=ABSENT)),
        DataPoint(idx=3, spPr=GraphicalProperties(solidFill=EXCUSED)),
    ]
    summary_sheet.add_chart(chart, 'E14')
    summary_sheet.column_dimensions['D'].width = 3
    for column in range(5, 13):
        summary_sheet.column_dimensions[get_column_letter(column)].width = 13
    summary_sheet.column_dimensions['N'].hidden = True
    summary_sheet.column_dimensions['O'].hidden = True
    summary_sheet.freeze_panes = 'A10'
    summary_sheet.print_area = 'A1:L32'

    # -----------------------------------------------------------------
    # Sheet 2: Student Summary
    # -----------------------------------------------------------------
    student_sheet = workbook.create_sheet('Student Summary')
    _style_excel_title(student_sheet, 10, 'STUDENT-WISE ATTENDANCE SUMMARY')
    _add_report_metadata_block(student_sheet, metadata, 10)

    student_headers = [
        'Student Name', 'Roll Number', 'Recorded', 'Countable', 'Present',
        'Late', 'Absent', 'Excused', 'Attendance Credits', 'Percentage',
    ]
    header_row = 10
    for column, header in enumerate(student_headers, start=1):
        student_sheet.cell(row=header_row, column=column, value=header)
    _style_table_header(student_sheet, header_row, 1, len(student_headers))

    for stats in student_summary:
        student_sheet.append([
            stats['student_name'], stats['roll_number'], stats['total'],
            stats['countable'], stats['present'], stats['late'],
            stats['absent'], stats['excused'], stats['attendance_credits'],
            stats['percentage'] / 100,
        ])

    if student_summary:
        _style_data_rows(student_sheet, 11, student_sheet.max_row, 1, 10)
        for row_num in range(11, student_sheet.max_row + 1):
            student_sheet.cell(row=row_num, column=10).number_format = '0.0%'
            if student_sheet.cell(row=row_num, column=10).value < threshold / 100:
                student_sheet.cell(row=row_num, column=10).fill = _excel_fill('F9DEDE')
                student_sheet.cell(row=row_num, column=10).font = Font(
                    name='Aptos', size=9, bold=True, color=ABSENT
                )
    student_sheet.auto_filter.ref = f'A10:J{student_sheet.max_row}'
    student_sheet.freeze_panes = 'A11'
    student_widths = [28, 18, 13, 13, 12, 11, 11, 11, 20, 14]
    for index, width in enumerate(student_widths, start=1):
        student_sheet.column_dimensions[get_column_letter(index)].width = width
    if student_sheet.max_row >= 11:
        student_sheet.conditional_formatting.add(
            f'J11:J{student_sheet.max_row}',
            CellIsRule(operator='lessThan', formula=[str(threshold / 100)],
                       fill=_excel_fill('F9DEDE'),
                       font=Font(color=ABSENT, bold=True)),
        )
    student_sheet.print_title_rows = '1:10'

    # -----------------------------------------------------------------
    # Sheet 3: Subject Summary
    # -----------------------------------------------------------------
    subject_sheet = workbook.create_sheet('Subject Summary')
    _style_excel_title(subject_sheet, 12, 'SUBJECT-WISE ATTENDANCE SUMMARY')
    _add_report_metadata_block(subject_sheet, metadata, 12)

    subject_headers = [
        'Subject', 'Subject Code', 'Semester', 'Lectures', 'Attendance Records',
        'Countable Records', 'Present', 'Late', 'Absent', 'Excused',
        'Attendance Credits', 'Percentage',
    ]
    for column, header in enumerate(subject_headers, start=1):
        subject_sheet.cell(row=10, column=column, value=header)
    _style_table_header(subject_sheet, 10, 1, len(subject_headers))

    for stats in subject_summary:
        subject_sheet.append([
            stats['subject_name'], stats['subject_code'], stats['semester_name'],
            stats['total_lectures'], stats['attendance_records'],
            stats['countable'], stats['present'], stats['late'], stats['absent'],
            stats['excused'], stats['attendance_credits'], stats['percentage'] / 100,
        ])

    if subject_summary:
        _style_data_rows(subject_sheet, 11, subject_sheet.max_row, 1, 12)
        for row_num in range(11, subject_sheet.max_row + 1):
            subject_sheet.cell(row=row_num, column=12).number_format = '0.0%'
            if subject_sheet.cell(row=row_num, column=12).value < threshold / 100:
                subject_sheet.cell(row=row_num, column=12).fill = _excel_fill('F9DEDE')
                subject_sheet.cell(row=row_num, column=12).font = Font(
                    name='Aptos', size=9, bold=True, color=ABSENT
                )
    subject_sheet.auto_filter.ref = f'A10:L{subject_sheet.max_row}'
    subject_sheet.freeze_panes = 'A11'
    subject_widths = [25, 15, 27, 11, 17, 16, 11, 10, 11, 11, 19, 14]
    for index, width in enumerate(subject_widths, start=1):
        subject_sheet.column_dimensions[get_column_letter(index)].width = width
    subject_sheet.print_title_rows = '1:10'

    # -----------------------------------------------------------------
    # Sheet 4: Detailed Attendance Records
    # -----------------------------------------------------------------
    detail_sheet = workbook.create_sheet('Attendance Details')
    _style_excel_title(detail_sheet, 10, 'DETAILED ATTENDANCE RECORDS')
    _add_report_metadata_block(detail_sheet, metadata, 10)

    detail_headers = [
        'Student Name', 'Roll Number', 'Registration Number',
        'Academic Session', 'Semester', 'Subject', 'Subject Code',
        'Attendance Date', 'Status', 'Remarks',
    ]
    for column, header in enumerate(detail_headers, start=1):
        detail_sheet.cell(row=10, column=column, value=header)
    _style_table_header(detail_sheet, 10, 1, len(detail_headers))

    for row in rows:
        detail_sheet.append(row)

    if rows:
        _style_data_rows(detail_sheet, 11, detail_sheet.max_row, 1, 10)
        for row_num in range(11, detail_sheet.max_row + 1):
            status_cell = detail_sheet.cell(row=row_num, column=9)
            status_color = STATUS_EXCEL_COLORS.get(str(status_cell.value), None)
            if status_color:
                status_cell.fill = _excel_fill(status_color)
                status_cell.font = Font(name='Aptos', size=9, bold=True, color=INK)
                status_cell.alignment = Alignment(horizontal='center', vertical='center')

    detail_sheet.auto_filter.ref = f'A10:J{detail_sheet.max_row}'
    detail_sheet.freeze_panes = 'A11'
    detail_widths = [25, 17, 22, 18, 15, 24, 14, 17, 13, 32]
    for index, width in enumerate(detail_widths, start=1):
        detail_sheet.column_dimensions[get_column_letter(index)].width = width
    detail_sheet.print_title_rows = '1:10'

    response = HttpResponse(
        content_type=(
            'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
        )
    )
    response['Content-Disposition'] = (
        'attachment; filename="IUB_attendance_report.xlsx"'
    )
    workbook.save(response)
    return response


# -----------------------------------------------------------------------------
# PDF design helpers
# -----------------------------------------------------------------------------


def _pdf_para(value, style):
    return Paragraph(escape(str(value)), style)


def _pdf_section_heading(text, styles):
    heading = Paragraph(text.upper(), styles['section'])
    table = Table([[heading]], colWidths=[186 * mm])
    table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor('#263F32')),
        ('LEFTPADDING', (0, 0), (-1, -1), 8),
        ('RIGHTPADDING', (0, 0), (-1, -1), 8),
        ('TOPPADDING', (0, 0), (-1, -1), 6),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
    ]))
    return table


def _pdf_table_style(header=True, font_size=6.5):
    commands = [
        ('GRID', (0, 0), (-1, -1), 0.35, colors.HexColor('#D5DED7')),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('LEFTPADDING', (0, 0), (-1, -1), 3),
        ('RIGHTPADDING', (0, 0), (-1, -1), 3),
        ('TOPPADDING', (0, 0), (-1, -1), 4),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1),
         [colors.white, colors.HexColor('#EEF2EE')]),
    ]
    if header:
        commands.extend([
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#587967')),
            ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
            ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
        ])
    return TableStyle(commands)


def _pdf_header_block(metadata, styles):
    if LOGO_PATH.exists():
        logo = PDFImage(str(LOGO_PATH), width=21 * mm, height=21 * mm)
    else:
        logo = Paragraph('<b>IUB</b>', styles['logo_fallback'])

    institution = [
        Paragraph(escape(UNIVERSITY_NAME), styles['university']),
        Paragraph(escape(CAMPUS_NAME), styles['campus']),
        Paragraph(escape(metadata['department']), styles['department']),
    ]
    header = Table([[logo, institution]], colWidths=[29 * mm, 157 * mm], rowHeights=[25 * mm])
    header.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor('#263F32')),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('ALIGN', (0, 0), (0, 0), 'CENTER'),
        ('LEFTPADDING', (0, 0), (0, 0), 5),
        ('RIGHTPADDING', (0, 0), (0, 0), 2),
        ('LEFTPADDING', (1, 0), (1, 0), 5),
        ('RIGHTPADDING', (1, 0), (1, 0), 5),
        ('TOPPADDING', (0, 0), (-1, -1), 5),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
        ('LINEBELOW', (0, 0), (-1, -1), 2.2, colors.HexColor('#D8AF45')),
    ]))
    return header


def _pdf_metadata_table(metadata, styles):
    labels = [
        ('Academic Session', metadata['academic_session']),
        ('Semester', metadata['semester']),
        ('Subject', metadata['subject']),
        ('Teacher', metadata['teacher']),
        ('Report Date', metadata['report_date']),
        ('Date Range', metadata['date_range']),
    ]
    data = []
    for index in range(0, len(labels), 2):
        first = labels[index]
        second = labels[index + 1]
        data.append([
            Paragraph(f'<b>{escape(first[0])}</b>', styles['meta_label']),
            Paragraph(escape(first[1]), styles['meta_value']),
            Paragraph(f'<b>{escape(second[0])}</b>', styles['meta_label']),
            Paragraph(escape(second[1]), styles['meta_value']),
        ])
    table = Table(data, colWidths=[24 * mm, 69 * mm, 24 * mm, 69 * mm])
    table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor('#F7F6F1')),
        ('GRID', (0, 0), (-1, -1), 0.45, colors.HexColor('#D5DED7')),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('LEFTPADDING', (0, 0), (-1, -1), 5),
        ('RIGHTPADDING', (0, 0), (-1, -1), 5),
        ('TOPPADDING', (0, 0), (-1, -1), 5),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
        ('BACKGROUND', (0, 0), (0, -1), colors.HexColor('#E2EAE3')),
        ('BACKGROUND', (2, 0), (2, -1), colors.HexColor('#E2EAE3')),
    ]))
    return table


def _pdf_kpi_cards(overall, styles):
    values = [
        ('TOTAL LECTURES', overall['total_lectures'], '#263F32', '#FFFFFF'),
        ('PRESENT', overall['present'], '#247A50', '#FFFFFF'),
        ('LATE', overall['late'], '#D8AF45', '#26332B'),
        ('ABSENT', overall['absent'], '#C44747', '#FFFFFF'),
        ('EXCUSED', overall['excused'], '#718096', '#FFFFFF'),
        ('ATTENDANCE', f"{overall['percentage']}%", '#587967', '#FFFFFF'),
    ]
    cells = []
    for label, value, background, foreground in values:
        content = [
            Paragraph(escape(label), ParagraphStyle(
                f'kpi_label_{label}', parent=styles['kpi_label'], textColor=colors.HexColor(foreground)
            )),
            Paragraph(escape(str(value)), ParagraphStyle(
                f'kpi_value_{label}', parent=styles['kpi_value'], textColor=colors.HexColor(foreground)
            )),
        ]
        cells.append(content)
    table = Table([cells], colWidths=[31 * mm] * 6, rowHeights=[22 * mm])
    commands = [
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
        ('LEFTPADDING', (0, 0), (-1, -1), 2),
        ('RIGHTPADDING', (0, 0), (-1, -1), 2),
        ('TOPPADDING', (0, 0), (-1, -1), 4),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
    ]
    for index, (_, _, background, _) in enumerate(values):
        commands.append(('BACKGROUND', (index, 0), (index, 0), colors.HexColor(background)))
        commands.append(('BOX', (index, 0), (index, 0), 0.7, colors.white))
    table.setStyle(TableStyle(commands))
    return table


def _pdf_draw_page(canvas, document):
    """Draw the gold/green corner motif and university-style footer on each page."""
    canvas.saveState()
    page_width, page_height = A4

    # Subtle upper-right diagonal ribbons, matching the approved mockup.
    canvas.setFillColor(colors.HexColor('#D8AF45'))
    path = canvas.beginPath()
    path.moveTo(page_width - 48 * mm, page_height)
    path.lineTo(page_width, page_height)
    path.lineTo(page_width, page_height - 13 * mm)
    path.lineTo(page_width - 35 * mm, page_height - 13 * mm)
    path.close()
    canvas.drawPath(path, fill=1, stroke=0)

    canvas.setFillColor(colors.HexColor('#263F32'))
    path = canvas.beginPath()
    path.moveTo(page_width - 30 * mm, page_height)
    path.lineTo(page_width, page_height)
    path.lineTo(page_width, page_height - 20 * mm)
    path.close()
    canvas.drawPath(path, fill=1, stroke=0)

    # Branded footer curve and gold accent.
    canvas.setFillColor(colors.HexColor('#263F32'))
    path = canvas.beginPath()
    path.moveTo(0, 0)
    path.lineTo(page_width, 0)
    path.lineTo(page_width, 13 * mm)
    path.curveTo(page_width * 0.72, 9 * mm, page_width * 0.34, 17 * mm, 0, 11 * mm)
    path.close()
    canvas.drawPath(path, fill=1, stroke=0)

    canvas.setStrokeColor(colors.HexColor('#D8AF45'))
    canvas.setLineWidth(1.6)
    path = canvas.beginPath()
    path.moveTo(0, 11 * mm)
    path.curveTo(page_width * 0.34, 17 * mm, page_width * 0.72, 9 * mm, page_width, 13 * mm)
    canvas.drawPath(path, stroke=1, fill=0)

    canvas.setFillColor(colors.white)
    canvas.setFont('Helvetica', 7)
    canvas.drawString(14 * mm, 5.5 * mm, 'Knowledge  •  Innovation  •  Excellence')
    canvas.drawRightString(page_width - 14 * mm, 5.5 * mm, f'Page {document.page}')
    canvas.restoreState()


@login_required
def export_attendance_pdf(request):
    check_report_permission(request)

    records = list(get_filtered_attendance_records(request))
    late_credit = get_late_attendance_credit()
    threshold = get_attendance_threshold()
    rows = get_export_rows(records)
    metadata = get_report_metadata(records, request)

    overall, student_summary, subject_summary = get_attendance_summaries(
        records, late_credit
    )

    response = HttpResponse(content_type='application/pdf')
    response['Content-Disposition'] = (
        'attachment; filename="IUB_attendance_report.pdf"'
    )

    document = SimpleDocTemplate(
        response,
        pagesize=A4,
        rightMargin=12 * mm,
        leftMargin=12 * mm,
        topMargin=15 * mm,
        bottomMargin=19 * mm,
        title='University Attendance Report',
        author=UNIVERSITY_NAME,
    )

    base_styles = getSampleStyleSheet()
    styles = {
        'university': ParagraphStyle(
            'IUBUniversity', parent=base_styles['Title'], fontName='Helvetica-Bold',
            fontSize=13, leading=15, alignment=TA_CENTER,
            textColor=colors.white, spaceAfter=1,
        ),
        'campus': ParagraphStyle(
            'IUBCampus', parent=base_styles['Normal'], fontName='Helvetica-Bold',
            fontSize=10, leading=12, alignment=TA_CENTER,
            textColor=colors.white,
        ),
        'department': ParagraphStyle(
            'IUBDepartment', parent=base_styles['Normal'], fontSize=8.5,
            leading=10, alignment=TA_CENTER, textColor=colors.HexColor('#F7F6F1'),
        ),
        'logo_fallback': ParagraphStyle(
            'IUBLogoFallback', parent=base_styles['Title'], fontSize=15,
            textColor=colors.HexColor('#D8AF45'), alignment=TA_CENTER,
        ),
        'report_title': ParagraphStyle(
            'IUBReportTitle', parent=base_styles['Heading1'], fontName='Helvetica-Bold',
            fontSize=15, leading=18, alignment=TA_CENTER,
            textColor=colors.HexColor('#263F32'), spaceBefore=5, spaceAfter=5,
        ),
        'section': ParagraphStyle(
            'IUBSection', parent=base_styles['Heading3'], fontName='Helvetica-Bold',
            fontSize=8.5, leading=10, textColor=colors.white,
        ),
        'meta_label': ParagraphStyle(
            'IUBMetaLabel', parent=base_styles['Normal'], fontSize=6.6,
            leading=8, textColor=colors.HexColor('#263F32'),
        ),
        'meta_value': ParagraphStyle(
            'IUBMetaValue', parent=base_styles['Normal'], fontSize=6.5,
            leading=8, textColor=colors.HexColor('#26332B'),
        ),
        'kpi_label': ParagraphStyle(
            'IUBKpiLabel', parent=base_styles['Normal'], fontName='Helvetica-Bold',
            fontSize=5.6, leading=7, alignment=TA_CENTER,
        ),
        'kpi_value': ParagraphStyle(
            'IUBKpiValue', parent=base_styles['Normal'], fontName='Helvetica-Bold',
            fontSize=13, leading=15, alignment=TA_CENTER,
        ),
        'table_cell': ParagraphStyle(
            'IUBTableCell', parent=base_styles['Normal'], fontSize=6.2,
            leading=7.4, textColor=colors.HexColor('#26332B'),
        ),
        'table_header': ParagraphStyle(
            'IUBTableHeader', parent=base_styles['Normal'], fontName='Helvetica-Bold',
            fontSize=5.9, leading=7, textColor=colors.white, alignment=TA_CENTER,
        ),
        'note': ParagraphStyle(
            'IUBNote', parent=base_styles['Normal'], fontSize=6.5,
            leading=8, textColor=colors.HexColor('#66746B'),
        ),
    }

    story = [
        _pdf_header_block(metadata, styles),
        Paragraph('ATTENDANCE REPORT', styles['report_title']),
        _pdf_metadata_table(metadata, styles),
        Spacer(1, 4 * mm),
        _pdf_section_heading('Overall Attendance Summary', styles),
        Spacer(1, 2 * mm),
        _pdf_kpi_cards(overall, styles),
        Spacer(1, 3 * mm),
    ]

    # Additional policy metrics: the same denominator/credit policy as before.
    policy_data = [
        [
            Paragraph('<b>Countable Records</b>', styles['meta_label']),
            Paragraph(str(overall['countable']), styles['meta_value']),
            Paragraph('<b>Late Attendance Credit</b>', styles['meta_label']),
            Paragraph(f'{late_credit}%', styles['meta_value']),
            Paragraph('<b>Attendance Credits</b>', styles['meta_label']),
            Paragraph(str(overall['attendance_credits']), styles['meta_value']),
            Paragraph('<b>Required Threshold</b>', styles['meta_label']),
            Paragraph(f'{threshold}%', styles['meta_value']),
        ]
    ]
    policy_table = Table(policy_data, colWidths=[22 * mm, 17 * mm, 25 * mm, 15 * mm,
                                                 23 * mm, 17 * mm, 24 * mm, 18 * mm])
    policy_table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor('#F7F6F1')),
        ('GRID', (0, 0), (-1, -1), 0.35, colors.HexColor('#D5DED7')),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('LEFTPADDING', (0, 0), (-1, -1), 3),
        ('RIGHTPADDING', (0, 0), (-1, -1), 3),
        ('TOPPADDING', (0, 0), (-1, -1), 5),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
    ]))
    story.extend([policy_table, Spacer(1, 4 * mm)])

    # Student-wise table.
    story.extend([
        _pdf_section_heading('Student-wise Attendance Summary', styles),
        Spacer(1, 2 * mm),
    ])
    student_headers = [
        'Student Name', 'Roll Number', 'Recorded', 'Countable', 'Present',
        'Late', 'Absent', 'Excused', 'Credits', 'Attendance %',
    ]
    student_data = [[_pdf_para(item, styles['table_header']) for item in student_headers]]
    for stats in student_summary:
        values = [
            stats['student_name'], stats['roll_number'], stats['total'],
            stats['countable'], stats['present'], stats['late'], stats['absent'],
            stats['excused'], stats['attendance_credits'], f"{stats['percentage']}%",
        ]
        student_data.append([_pdf_para(value, styles['table_cell']) for value in values])
    if len(student_data) == 1:
        student_data.append([_pdf_para('No attendance records match these filters.', styles['table_cell'])]
                            + [''] * (len(student_headers) - 1))
    student_table = Table(
        student_data, repeatRows=1,
        colWidths=[31 * mm, 21 * mm, 14 * mm, 16 * mm, 15 * mm,
                   12 * mm, 14 * mm, 14 * mm, 22 * mm, 27 * mm],
        hAlign='LEFT',
    )
    student_table.setStyle(_pdf_table_style())
    story.extend([student_table, Spacer(1, 4 * mm)])

    # Subject-wise table.
    story.extend([
        _pdf_section_heading('Subject-wise Attendance Summary', styles),
        Spacer(1, 2 * mm),
    ])
    subject_headers = [
        'Subject', 'Code', 'Semester', 'Lectures', 'Records', 'Countable',
        'Present', 'Late', 'Absent', 'Excused', 'Credits', 'Attendance %',
    ]
    subject_data = [[_pdf_para(item, styles['table_header']) for item in subject_headers]]
    for stats in subject_summary:
        values = [
            stats['subject_name'], stats['subject_code'], stats['semester_name'],
            stats['total_lectures'], stats['attendance_records'], stats['countable'],
            stats['present'], stats['late'], stats['absent'], stats['excused'],
            stats['attendance_credits'], f"{stats['percentage']}%",
        ]
        subject_data.append([_pdf_para(value, styles['table_cell']) for value in values])
    if len(subject_data) == 1:
        subject_data.append([_pdf_para('No subject summary is available.', styles['table_cell'])]
                            + [''] * (len(subject_headers) - 1))
    subject_table = Table(
        subject_data, repeatRows=1,
        colWidths=[28 * mm, 14 * mm, 25 * mm, 12 * mm, 12 * mm, 14 * mm,
                   13 * mm, 11 * mm, 11 * mm, 11 * mm, 20 * mm, 15 * mm],
        hAlign='LEFT',
    )
    subject_table.setStyle(_pdf_table_style())
    story.append(subject_table)

    # Detailed records start on a fresh page, as in the approved design.
    story.append(PageBreak())
    story.extend([
        Paragraph('DETAILED ATTENDANCE RECORDS', styles['report_title']),
        Paragraph(
            f'Total attendance records: <b>{len(rows)}</b>  •  '
            f'Academic Session: {escape(metadata["academic_session"])}  •  '
            f'Subject: {escape(metadata["subject"])}',
            styles['note'],
        ),
        Spacer(1, 3 * mm),
    ])

    detail_headers = [
        'Student Name', 'Roll Number', 'Registration No.', 'Academic Session',
        'Semester', 'Subject', 'Subject Code', 'Date', 'Status', 'Remarks',
    ]
    detail_data = [[_pdf_para(item, styles['table_header']) for item in detail_headers]]
    for row in rows:
        formatted_row = []
        for index, value in enumerate(row):
            if index == 8:
                status = str(value)
                color = STATUS_PDF_COLORS.get(status, '#26332B')
                formatted_row.append(Paragraph(
                    f'<font color="{color}"><b>{escape(status)}</b></font>',
                    styles['table_cell'],
                ))
            else:
                formatted_row.append(_pdf_para(value, styles['table_cell']))
        detail_data.append(formatted_row)

    if len(detail_data) == 1:
        detail_data.append([
            _pdf_para('No attendance records match these filters.', styles['table_cell'])
        ] + [''] * (len(detail_headers) - 1))

    detail_table = Table(
        detail_data,
        repeatRows=1,
        colWidths=[27 * mm, 17 * mm, 22 * mm, 18 * mm, 15 * mm,
                   23 * mm, 14 * mm, 16 * mm, 14 * mm, 20 * mm],
        hAlign='LEFT',
    )
    detail_table.setStyle(_pdf_table_style())
    story.append(detail_table)

    document.build(story, onFirstPage=_pdf_draw_page, onLaterPages=_pdf_draw_page)
    return response
