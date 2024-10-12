from django.http import HttpResponse
from django.shortcuts import get_object_or_404, render, redirect
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.utils import timezone
from .models import ClassSession, Attendance, Course, CustomUser
from django.db.models import Count, Q
from django.contrib.auth import get_user_model
from datetime import timedelta
from django.utils.timezone import now
from django.core.exceptions import ValidationError
from django.utils.dateparse import parse_date
from reportlab.pdfgen import canvas
from reportlab.lib.pagesizes import A4
import logging

logger = logging.getLogger(__name__)

@login_required
def staff_dashboard(request):
    logger.debug(f"Accessing staff dashboard. User: {request.user.username}, Role: {request.user.role}")

    if request.user.role != 'staff':
        logger.warning(f"Unauthorized access attempt to staff dashboard by user: {request.user.username}")
        messages.error(request, "You don't have permission to access this page.")
        return redirect('home')

    try:
        logger.debug("Accessing staff dashboard")
        assigned_sessions = ClassSession.objects.filter(lecturer=request.user)
        now = timezone.now()
        logger.debug(f"Assigned sessions: {assigned_sessions}")

        upcoming_sessions = []
        past_sessions = []

        for session in assigned_sessions:
            logger.debug(f"Session ID: {session.id}, Course Name: {session.course_name}")
            session_end = timezone.make_aware(timezone.datetime.combine(session.date, session.end_time))
            if session_end > now:
                upcoming_sessions.append(session)
                logger.debug(f"Added to upcoming sessions: {session.course_name}")
            else:
                past_sessions.append(session)
                logger.debug(f"Added to past sessions: {session.course_name}")

        # Update the `is_qr_active` status based on the current time
        for session in upcoming_sessions:
            logger.debug(f"Session ID: {session.id}, QR Code: {session.qr_code}, Is QR Active: {session.is_qr_active}")
            session.update_qr_status()  # Update QR code status based on session time

        # Sort upcoming sessions by date and start time in ascending order
        upcoming_sessions.sort(key=lambda x: (x.date, x.start_time))

        # Sort past sessions by date and start time in descending order
        past_sessions.sort(key=lambda x: (x.date, x.start_time), reverse=True)

        # Calculate total attendance statistics for the staff user
        total_students_attended = Attendance.objects.filter(session__in=assigned_sessions).values('student').distinct().count()
        total_sessions = assigned_sessions.count()

        if total_sessions > 0 and total_students_attended > 0:
            total_attendances = Attendance.objects.filter(session__in=assigned_sessions).count()
            average_attendance_rate = (total_attendances / (total_sessions * total_students_attended)) * 100
        else:
            average_attendance_rate = 0

        # Annotate past sessions with attendance count
        for session in past_sessions:
            session.attendance_count = Attendance.objects.filter(session=session).count()

        # Prepare data for show more/less functionality
        upcoming_sessions_initial = upcoming_sessions[:3]
        past_sessions_initial = past_sessions[:3]
        
        show_more_upcoming = len(upcoming_sessions) > 3
        show_more_past = len(past_sessions) > 3

        context = {
            'upcoming_sessions': upcoming_sessions_initial,
            'past_sessions': past_sessions_initial,
            'show_more_upcoming': len(upcoming_sessions) > 3,
            'show_more_past': len(past_sessions) > 3,
            'total_upcoming_sessions': len(upcoming_sessions),
            'total_past_sessions': len(past_sessions),
            'total_assigned_sessions': total_sessions,
            'total_students_attended': total_students_attended,
            'average_attendance_rate': round(average_attendance_rate, 2),
        }

        return render(request, 'attendance/staff_dashboard.html', context)

    except Exception as e:
        logger.error(f"An error occurred: {str(e)}")
        messages.error(request, f"An error occurred: {str(e)}")
        return redirect('home')

@login_required
def staff_session_detail(request, session_id):
    if request.user.role != 'staff':
        messages.error(request, "You don't have permission to access this page.")
        return redirect('home')

    session = get_object_or_404(ClassSession, id=session_id, lecturer=request.user)
    attendances = Attendance.objects.filter(session=session)

    context = {
        'session': session,
        'attendances': attendances,
        'total_attendances': attendances.count(),
        'second_scan_enabled': session.second_scan_required,
    }

    return render(request, 'attendance/staff_session_detail.html', context)

@login_required
def enable_second_scan(request, session_id):
    if request.user.role != 'staff':
        messages.error(request, "You don't have permission to perform this action.")
        return redirect('home')

    session = get_object_or_404(ClassSession, id=session_id, lecturer=request.user)
    
    if request.method == 'POST':
        session.second_scan_required = True
        session.second_scan_start_time = timezone.now().time()
        session.save()

        messages.success(request, 'Second scan has been enabled for this session.')
    else:
        messages.error(request, 'Invalid request method.')

    return redirect('staff_session_detail', session_id=session_id)

@login_required
def course_attendance_overview(request):
    if request.user.role != 'staff':
        messages.error(request, "You don't have permission to access this page.")
        return redirect('home')

    lecturer = request.user
    logger.debug(f"Lecturer: {lecturer}")
    logger.debug(f"Lecturer Department: {lecturer.department}")
    logger.debug(f"Lecturer Option: {lecturer.option}")

    # Get unique course names from ClassSession objects associated with the lecturer
    courses = ClassSession.objects.filter(lecturer=lecturer).values_list('course_name', flat=True).distinct()
    logger.debug(f"Courses: {courses}")

    class_sessions = ClassSession.objects.filter(lecturer=lecturer)
    logger.debug(f"Class Sessions: {class_sessions}")

    selected_course = request.GET.get('course_name')
    if selected_course:
        logger.debug(f"Selected course: {selected_course}")
        sessions = ClassSession.objects.filter(lecturer=lecturer, course_name=selected_course)
        logger.debug(f"Sessions for selected course: {sessions}")
        
        session_stats = []
        total_students = 0
        overall_attendance_count = 0
        overall_session_count = 0

        for session in sessions:
            logger.debug(f"Processing session: {session}")
            # Get the total students for this specific session
            session_students = CustomUser.objects.filter(
                role='student',
                department=session.department,
                option=session.option,
                class_and_level=session.class_and_level
            )
            session_student_count = session_students.count()
            logger.debug(f"Students for session: {session_student_count}")
            
            attendance_count = Attendance.objects.filter(session=session).count()
            logger.debug(f"Attendance count: {attendance_count}")
            
            attendance_rate = (attendance_count / session_student_count) * 100 if session_student_count > 0 else 0
            
            session_stats.append({
                'session': session,
                'attendance_count': attendance_count,
                'total_students': session_student_count,
                'attendance_rate': round(attendance_rate, 2),
            })
            
            overall_attendance_count += attendance_count
            overall_session_count += 1
            total_students = max(total_students, session_student_count)

        overall_attendance_rate = (overall_attendance_count / (total_students * overall_session_count)) * 100 if overall_session_count > 0 and total_students > 0 else 0
        logger.debug(f"Overall attendance rate: {overall_attendance_rate}")

        context = {
            'courses': courses,
            'selected_course': selected_course,
            'session_stats': session_stats,
            'overall_attendance_rate': round(overall_attendance_rate, 2),
            'total_students': total_students,
        }
    else:
        context = {
            'courses': courses,
        }

    return render(request, 'attendance/course_overview.html', context)

@login_required
def past_session_attendance(request, session_id):
    if request.user.role != 'staff':
        messages.error(request, "You don't have permission to access this page.")
        return redirect('home')

    session = get_object_or_404(ClassSession, id=session_id, lecturer=request.user)
    attendances = Attendance.objects.filter(session=session)

    User = get_user_model()
    all_students = User.objects.filter(
        role='student',
        department=session.department,
        option=session.option,
        class_and_level=session.class_and_level
    )

    attended_students = [attendance.student for attendance in attendances]
    absent_students = [student for student in all_students if student not in attended_students]

    context = {
        'session': session,
        'attended_students': attended_students,
        'absent_students': absent_students,
        'total_attendances': len(attended_students),
        'total_absences': len(absent_students),
    }
    print(f"Session: {session}")
    print(f"Department: {session.department}")
    print(f"Option: {session.option}")
    print(f"Class and Level: {session.class_and_level}")
    print(f"All Students Count: {all_students.count()}")
    print(f"Attended Students Count: {len(attended_students)}")
    print(f"Absent Students Count: {len(absent_students)}")

    return render(request, 'attendance/past_session_attendance.html', context)


@login_required
def detailed_attendance_report(request):
    start_date_str = request.GET.get('start_date')
    end_date_str = request.GET.get('end_date')

    # Parse dates or set default to last 7 days if not provided
    if start_date_str and end_date_str:
        try:
            start_date = parse_date(start_date_str)
            end_date = parse_date(end_date_str)
            if not start_date or not end_date:
                raise ValidationError("Invalid date format")
        except ValidationError:
            messages.error(request, "Please provide valid start and end dates.")
            return redirect('staff_dashboard')
    else:
        # Default to last 7 days if no date provided
        end_date = now().date()
        start_date = end_date - timedelta(days=7)

    # Filter sessions for the staff (lecturer) based on the date range
    lecturer = request.user
    if lecturer.role == 'staff':
        class_sessions = ClassSession.objects.filter(
            lecturer=lecturer,
            date__range=[start_date, end_date]
        )

        # Get the course name and lecturer name
        course_name = class_sessions.first().course_name if class_sessions.exists() else "N/A"
        lecturer_name = lecturer.get_username()
   

        session_stats = []
        for session in class_sessions:
            # Get students in the same department, option, and class for the session
            students = CustomUser.objects.filter(
                role='student',
                department=session.department,
                option=session.option,
                class_and_level=session.class_and_level
            )
            total_students = students.count()
            attendance_count = Attendance.objects.filter(session=session, status='Present').count()
            attendance_rate = (attendance_count / total_students * 100) if total_students > 0 else 0

            session_stats.append({
                'session': session,
                'total_students': total_students,
                'attendance_count': attendance_count,
                'attendance_rate': round(attendance_rate, 2),
            })
    else:
        messages.error(request, "You don't have permission to view this report.")
        return redirect('staff_dashboard')

    context = {
        'start_date': start_date,
        'end_date': end_date,
        'session_stats': session_stats,
        'course_name': course_name,
        'lecturer_name': lecturer_name,
    }
    return render(request, 'attendance/detailed_report.html', context)

@login_required
def export_pdf_report(request):
    if request.user.role != 'staff':
        return HttpResponse("Unauthorized", status=403)

    lecturer = request.user

    # Get the date range from the request
    start_date = request.GET.get('start_date', timezone.now().date())
    end_date = request.GET.get('end_date', timezone.now().date())

    # Filter class sessions by the date range and lecturer
    class_sessions = ClassSession.objects.filter(
        lecturer=lecturer,
        date__range=[start_date, end_date]
    )

    # Get the course name
    course_name = class_sessions.first().course_name if class_sessions.exists() else "N/A"

    # Create the HttpResponse object with PDF headers
    response = HttpResponse(content_type='application/pdf')
    response['Content-Disposition'] = f'attachment; filename="attendance_report_{start_date}_to_{end_date}.pdf"'

    # Create a PDF canvas
    p = canvas.Canvas(response, pagesize=A4)
    width, height = A4

    # Title
    p.setFont("Helvetica-Bold", 14)
    p.drawString(100, height - 50, f"Attendance Report ({start_date} to {end_date})")

    # Subtitle
    p.setFont("Helvetica", 12)
    p.drawString(100, height - 80, f"Course: {course_name}")
    p.drawString(100, height - 100, f"Lecturer: {lecturer.get_username()}")

    y_position = height - 140  # Starting Y position for content

    # Table headers
    p.setFont("Helvetica-Bold", 10)
    p.drawString(100, y_position, "Date")
    p.drawString(200, y_position, "Total Students")
    p.drawString(300, y_position, "Attendance Count")
    p.drawString(400, y_position, "Attendance Rate (%)")

    y_position -= 20  # Move down for data rows

    # Loop through sessions and add to the PDF
    total_students = 0
    overall_attendance_count = 0
    overall_session_count = 0

    for session in class_sessions:
        session_students = CustomUser.objects.filter(
            role='student',
            department=session.department,
            option=session.option,
            class_and_level=session.class_and_level
        )
        session_student_count = session_students.count()
        attendance_count = Attendance.objects.filter(session=session, status='Present').count()
        attendance_rate = (attendance_count / session_student_count) * 100 if session_student_count > 0 else 0

        # Fill table rows
        p.setFont("Helvetica", 10)
        p.drawString(100, y_position, session.date.strftime('%Y-%m-%d'))
        p.drawString(200, y_position, str(session_student_count))
        p.drawString(300, y_position, str(attendance_count))
        p.drawString(400, y_position, f"{round(attendance_rate, 2)}%")

        # Update counters
        overall_attendance_count += attendance_count
        overall_session_count += 1
        total_students = max(total_students, session_student_count)

        y_position -= 20  # Move down for next row

    # Overall Attendance Rate
    overall_attendance_rate = (overall_attendance_count / (total_students * overall_session_count)) * 100 if overall_session_count > 0 and total_students > 0 else 0
    p.setFont("Helvetica-Bold", 12)
    p.drawString(100, y_position - 20, f"Overall Attendance Rate: {round(overall_attendance_rate, 2)}%")

    # Finish the PDF
    p.showPage()
    p.save()

    return response
