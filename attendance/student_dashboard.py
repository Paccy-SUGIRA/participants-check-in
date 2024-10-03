
import datetime
from pyexpat.errors import messages
from django.shortcuts import redirect, render
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from .models import ClassSession, Attendance
from django.utils import timezone
import json
import logging




logger = logging.getLogger(__name__)


@csrf_exempt
@login_required
def student_dashboard(request):
    logger.debug(f"Accessing student dashboard. User: {request.user.username}")

    if request.user.role != 'student':
        logger.warning(f"Unauthorized access attempt to student dashboard by user: {request.user.username}")
        messages.error(request, "You don't have permission to access this page.")
        return redirect('home')

    if request.method == 'POST' and request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        try:
            data = json.loads(request.body)
            qr_data_string = data.get('qr_data')
            
            logger.debug(f"Raw QR data received: {qr_data_string}")

            if not qr_data_string:
                return JsonResponse({'status': 'error', 'message': 'No QR data received'}, status=400)

            # Parse the pipe-separated string
            qr_data = {}
            for item in qr_data_string.split('|'):
                key, value = item.split(':', 1)
                qr_data[key] = value if value != 'None' else None

            logger.debug(f"Parsed QR data: {qr_data}")

            # Validate QR data structure
            required_fields = ['session_id', 'session_token', 'course', 'date', 'time']
            if not all(field in qr_data for field in required_fields):
                return JsonResponse({'status': 'error', 'message': 'Missing required fields'}, status=400)

            # Extract start_time and end_time from the 'time' field
            start_time, end_time = qr_data['time'].split('-')
            qr_data['start_time'] = start_time
            qr_data['end_time'] = end_time

            session_token = qr_data['session_token']

            try:
                # Find the session by token instead of ID
                session = ClassSession.objects.get(session_token=session_token)

                if not session.is_qr_active:
                    return JsonResponse({'status': 'error', 'message': 'QR code is not active'}, status=400)

                if not session.is_session_time():
                    return JsonResponse({'status': 'error', 'message': 'Not within session time'}, status=400)

                # Mark attendance
                attendance, created = Attendance.objects.get_or_create(
                    student=request.user,
                    session=session,
                    defaults={'entry_time': timezone.now()}
                )

                if created:
                    message = "Attendance marked successfully."
                else:
                    if session.second_scan_required and not attendance.exit_time:
                        attendance.exit_time = timezone.now()
                        attendance.save()
                        message = "Exit time recorded successfully."
                    else:
                        message = "Attendance already marked for this session."

                # Calculate attendance duration and percentage
                if attendance.exit_time:
                    duration = (attendance.exit_time - attendance.entry_time).total_seconds() / 60  # in minutes
                    session_duration = (datetime.combine(session.date, session.end_time) - 
                                        datetime.combine(session.date, session.start_time)).total_seconds() / 60
                    percentage = min(100, (duration / session_duration) * 100)
                    attendance.status = 'Present' if percentage >= 50 else 'Absent'
                    attendance.save()

                return JsonResponse({'status': 'success', 'message': message})
            
            except ClassSession.DoesNotExist:
                return JsonResponse({'status': 'error', 'message': 'Invalid session'}, status=400)
        
        except Exception as e:
            logger.error(f"Unexpected error in student_dashboard: {str(e)}")
            return JsonResponse({'status': 'error', 'message': 'An unexpected error occurred'}, status=500)

    # Handle GET request
    try:
        logger.debug("Accessing student dashboard")
        associated_sessions = ClassSession.objects.filter(
            department=request.user.department,
            option=request.user.option,
            class_and_level=request.user.class_and_level
        )
        now = timezone.now()
        logger.debug(f"Associated sessions: {associated_sessions}")

        upcoming_sessions = []
        past_sessions = []

        for session in associated_sessions:
            logger.debug(f"Session ID: {session.id}, Course Name: {session.course_name}")
            session_end = timezone.make_aware(timezone.datetime.combine(session.date, session.end_time))
            if session_end > now:
                upcoming_sessions.append(session)
                logger.debug(f"Added to upcoming sessions: {session.course_name}")
            else:
                past_sessions.append(session)
                logger.debug(f"Added to past sessions: {session.course_name}")

        # Sort upcoming sessions by date and start time in ascending order
        upcoming_sessions.sort(key=lambda x: (x.date, x.start_time))

        # Sort past sessions by date and start time in descending order
        past_sessions.sort(key=lambda x: (x.date, x.start_time), reverse=True)

        # Calculate total attendance statistics for the student
        total_sessions = associated_sessions.count()
        attended_sessions = Attendance.objects.filter(
            student=request.user,
            session__in=associated_sessions,
            status='Present'
        ).count()

        if total_sessions > 0:
            attendance_rate = (attended_sessions / total_sessions) * 100
        else:
            attendance_rate = 0

        # Annotate past sessions with attendance status
        for session in past_sessions:
            try:
                attendance = Attendance.objects.get(student=request.user, session=session)
                session.attendance_status = attendance.status
            except Attendance.DoesNotExist:
                session.attendance_status = 'Absent'

        context = {
            'upcoming_sessions': upcoming_sessions,
            'past_sessions': past_sessions,
            'total_sessions': total_sessions,
            'attended_sessions': attended_sessions,
            'attendance_rate': round(attendance_rate, 2),
        }

        return render(request, 'attendance/student_dashboard.html', context)

    except Exception as e:
        logger.error(f"An error occurred: {str(e)}")
        messages.error(request, f"An error occurred: {str(e)}")
        return redirect('home')

@login_required
def student_course_attendance_overview(request):
    if request.user.role != 'student':
        messages.error(request, "You don't have permission to access this page.")
        return redirect('home')


    student = request.user
    logger.debug(f"Student: {student}")
    logger.debug(f"Student Department: {student.department}")
    logger.debug(f"Student Option: {student.option}")


    # Get unique course names from ClassSession objects associated with the student
    courses = ClassSession.objects.filter(
        department=student.department,
        option=student.option,
        class_and_level=student.class_and_level
    ).values_list('course_name', flat=True).distinct()
    logger.debug(f"Courses: {courses}")


    class_sessions = ClassSession.objects.filter(
        department=student.department,
        option=student.option,
        class_and_level=student.class_and_level
    )
    logger.debug(f"Class Sessions: {class_sessions}")


    selected_course = request.GET.get('course_name')
    if selected_course:
        logger.debug(f"Selected course: {selected_course}")
        sessions = class_sessions.filter(course_name=selected_course)
        logger.debug(f"Sessions for selected course: {sessions}")
        
        session_stats = []
        overall_attendance_count = 0
        overall_session_count = 0


        for session in sessions:
            logger.debug(f"Processing session: {session}")
            
            attendance = Attendance.objects.filter(session=session, student=student).first()
            attendance_status = 'Present' if attendance and attendance.status == 'Present' else 'Absent'
            
            session_stats.append({
                'session': session,
                'attendance_status': attendance_status,
            })
            
            if attendance_status == 'Present':
                overall_attendance_count += 1
            overall_session_count += 1


        overall_attendance_rate = (overall_attendance_count / overall_session_count) * 100 if overall_session_count > 0 else 0
        logger.debug(f"Overall attendance rate: {overall_attendance_rate}")


        context = {
            'courses': courses,
            'selected_course': selected_course,
            'session_stats': session_stats,
            'overall_attendance_rate': round(overall_attendance_rate, 2),
            'total_sessions': overall_session_count,
            'attended_sessions': overall_attendance_count,
        }
    else:
        context = {
            'courses': courses,
        }


    return render(request, 'attendance/student_course_overview.html', context)
