from django.shortcuts import get_object_or_404, render, redirect
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.utils import timezone
from .models import ClassSession, Attendance, Course, CustomUser
from django.db.models import Count, Q
from django.contrib.auth import get_user_model
from .models import ClassSession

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

        context = {
            'upcoming_sessions': upcoming_sessions,
            'past_sessions': past_sessions,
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


