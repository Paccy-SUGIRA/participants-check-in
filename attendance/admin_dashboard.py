
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, render, redirect
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.db import transaction
from django.utils import timezone
from .forms import ClassSessionForm, DepartmentForm, OptionForm, ClassAndLevelForm
from .models import Department, Option, CustomUser, ClassSession, Attendance, ClassAndLevel
from django.db.models import Count, Q, FloatField, F, ExpressionWrapper, Sum, Case, When, IntegerField
import logging
import json, qrcode, base64
from io import BytesIO
from django.core.files.uploadedfile import InMemoryUploadedFile
from django.contrib.auth import get_user_model
from django.db.models.functions import Cast
from django.core.cache import cache
from django.core.paginator import Paginator, EmptyPage, PageNotAnInteger
from .utils import send_notification_email


# Set up logging configuration
logger = logging.getLogger(__name__)

@login_required
def admin_dashboard(request):
    if request.user.role != 'admin':
        return redirect('login')

    # Collecting statistics
    user_counts = CustomUser.objects.values('role').annotate(count=Count('id'))

    # Filter out students without department, class, or option
    total_registered_students = CustomUser.objects.filter(
        role='student',
        department__isnull=False,
        option__isnull=False,
        class_and_level__isnull=False
    ).count()

    # Log the excluded students for better debugging
    excluded_students = CustomUser.objects.filter(
        role='student',
        department__isnull=True
    ) | CustomUser.objects.filter(
        role='student',
        option__isnull=True
    ) | CustomUser.objects.filter(
        role='student',
        class_and_level__isnull=True
    )

    # Admin log: which students were excluded and why
    logger.info(f"{excluded_students.count()} students were excluded from attendance calculations due to missing profile information.")
    
    for student in excluded_students:
        missing_fields = []
        if not student.department:
            missing_fields.append("Department")
        if not student.option:
            missing_fields.append("Option")
        if not student.class_and_level:
            missing_fields.append("Class and Level")

        logger.debug(f"Excluded student: {student.username}. Missing fields: {', '.join(missing_fields)}")

    # Total sessions
    total_sessions = ClassSession.objects.filter(date__lte=timezone.now().date()).count()

    # Attendance records
    total_attendance_records = Attendance.objects.filter(
        session__date__lte=timezone.now().date()
    ).count()

    present_attendance_records = Attendance.objects.filter(
        status='Present',
        session__date__lte=timezone.now().date()
    ).count()

    # Correct calculation of attendance rate
    avg_attendance_rate = (present_attendance_records / (total_registered_students * total_sessions) * 100) if total_sessions > 0 and total_registered_students > 0 else 0

    # Cap the attendance rate at 100%
    avg_attendance_rate = min(100, avg_attendance_rate)

    # Recent Sessions and Top Courses
    recent_sessions = ClassSession.objects.order_by('-date', '-start_time')[:2]
    top_courses = ClassSession.objects.annotate(
        attendance_count=Count('attendance', filter=Q(attendance__status='Present'))
    ).order_by('-attendance_count')[:5]

    staff_members = CustomUser.objects.filter(role='staff')
    deletion_requests = CustomUser.objects.filter(deletion_requested=True)
    # Fetch recent sessions with attendance rates
    recent_sessions = ClassSession.objects.annotate(
        total_students=Count('attendance', distinct=True),
        present_students=Count('attendance', filter=Q(attendance__status='Present'), distinct=True),
        attendance_rate=F('present_students') * 100.0 / F('total_students')
    ).order_by('-date', '-start_time')[:5]

    context = {
        'user_counts': user_counts,
        'total_sessions': total_sessions,
        'avg_attendance_rate': round(avg_attendance_rate, 2),
        'recent_sessions': recent_sessions,
        'top_courses': top_courses,
        'staff_members': staff_members,
        'deletion_requests': deletion_requests,
        'recent_sessions': recent_sessions,
    }

    return render(request, 'attendance/admin_dashboard.html', context)

def calculate_attendance_stats(queryset, attendance_related_name):
    return queryset.annotate(
        total_students=Count('customuser', filter=Q(customuser__role='student'), distinct=True),
        total_sessions=Count(f'{attendance_related_name}__classsession', distinct=True),
        present_attendance=Sum(Case(
            When(**{f'{attendance_related_name}__classsession__attendance__status': 'Present'}, then=1),
            default=0,
            output_field=IntegerField()
        )),
        total_registered_students=F('total_students'),  # Registered students per class/session
        attendance_rate=ExpressionWrapper(
            Case(
                When(total_registered_students__gt=0,
                     then=Cast(F('present_attendance') * 100.0, FloatField()) / Cast(F('total_registered_students'), FloatField())),
                default=0.0,
                output_field=FloatField()
            ),
            output_field=FloatField()
        )
    )

@login_required
def recent_sessions(request):
    if request.user.role != 'admin':
        return redirect('login')

    sessions = ClassSession.objects.order_by('-date', '-start_time')
    paginator = Paginator(sessions, 10)  # Show 10 sessions per page

    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)

    context = {
        'page_obj': page_obj,
    }

    return render(request, 'attendance/recent_sessions.html', context)

@login_required
def create_class_session(request):
    if request.user.role != 'admin':
        messages.error(request, "You don't have permission to create class sessions.")
        return redirect('login')

    User = get_user_model()

    if request.method == 'POST':
        form = ClassSessionForm(request.POST)
        if form.is_valid():
            try:
                with transaction.atomic():
                    session = form.save(commit=False)

                    # Assign the session to the selected staff member
                    staff_member_id = request.POST.get('staff_member')
                    if staff_member_id:
                        staff_member = User.objects.get(id=staff_member_id)
                        session.lecturer = staff_member

                    # Save the session, QR code will be generated automatically
                    session.save()

                    # Notify staff about new session
                    subject = "New Class Session Created"
                    message = (f"A new class session for {session.course_name} has been created for "
                               f"{session.date} from {session.start_time} to {session.end_time}.")
                    staff_emails = [staff.email for staff in CustomUser.objects.filter(role='staff')]
                    send_notification_email(subject, message, staff_emails)

                messages.success(request, "Session created successfully with QR code.")
                return redirect('admin_dashboard')

            except Exception as e:
                messages.error(request, f"Error creating session: {str(e)}")
    else:
        form = ClassSessionForm()
    
    # Get all staff members (lecturers)
    staff_members = User.objects.filter(role='staff')

    return render(request, 'attendance/create_class_session.html', {
        'form': form,
        'staff_members': staff_members
    })

def parse_date_range(date_range):
    start, end = date_range.split(' to ')
    return timezone.datetime.strptime(start, '%Y-%m-%d').date(), timezone.datetime.strptime(end, '%Y-%m-%d').date()

def generate_qr_code(self):
    try:
        # logger.debug(f"Generating QR code for session: {self.id}")

        qr = qrcode.QRCode(version=1, box_size=10, border=5)
        data = f"session_id:{self.id}|session_token:{self.session_token}|course:{self.course_name}|date:{self.date}|time:{self.start_time}-{self.end_time}"
        # logger.debug(f"QR Code Data: {data}")

        qr.add_data(data)
        qr.make(fit=True)
        img = qr.make_image(fill_color="black", back_color="white")

        buffer = BytesIO()
        img.save(buffer, format='PNG')
        buffer.seek(0)

        file_size = buffer.getbuffer().nbytes
        logger.debug(f"Generated QR code file size: {file_size} bytes")

        file = InMemoryUploadedFile(
            buffer,
            None,
            f'session_{self.id}_qr.png',
            'image/png',
            file_size,
            None
        )
        return file

    except Exception as e:
        logger.error(f"QR code generation failed: {e}")
        raise

@login_required
def manage_deletion_requests(request):
    if request.user.role != 'admin':
        return redirect('login')

    action = None  # Initialize action to avoid UnboundLocalError

    if request.method == 'POST':
        user_ids = request.POST.getlist('user_ids')
        action = request.POST.get('action')

        if action == 'delete':
            deleted_users = CustomUser.objects.filter(id__in=user_ids, deletion_requested=True)
            for user in deleted_users:
                subject = "Account Deletion Confirmation"
                message = "Your account has been deleted as per your request."
                send_notification_email(subject, message, [user.email])
            deleted_users.delete()

        elif action == 'reject':
            rejected_users = CustomUser.objects.filter(id__in=user_ids, deletion_requested=True)
            for user in rejected_users:
                subject = "Account Deletion Request Rejected"
                message = "Your account deletion request has been rejected. If you have any questions, please contact the administrator."
                send_notification_email(subject, message, [user.email])
            rejected_users.update(deletion_requested=False)

    # Handle GET requests or simply render the page with current deletion requests
    deletion_requests = CustomUser.objects.filter(deletion_requested=True)
    return render(request, 'attendance/manage_deletion_requests.html', {'deletion_requests': deletion_requests})


def admin_user_list(request):
    # Check if the user is authenticated
    if not request.user.is_authenticated or request.user.role != 'admin':
        return redirect('login')  # Redirect to the login page if the user is not admin

    users = CustomUser.objects.all()

    # Get the search query from the request
    query = request.GET.get('q', '')

    # Filter users based on the search query
    if query:
        users = CustomUser.objects.filter(
            Q(username__icontains=query) | 
            Q(email__icontains=query) | 
            Q(role__icontains=query)  # Ensure 'role' is a field in your CustomUser model
        )

    return render(request, 'attendance/admin_user_list.html', {'users': users, 'query': query})

@login_required
def adjust_class_sessions(request):
    if request.user.role != 'admin':
        messages.error(request, "You don't have permission to adjust class sessions.")
        return redirect('login')

    if request.method == 'POST':
        session_id = request.POST.get('session_id')
        action = request.POST.get('action')
        session = get_object_or_404(ClassSession, id=session_id)

        if action == 'update':
            # Update session logic
            session.course_name = request.POST.get('course_name')
            session.date = request.POST.get('date')
            session.start_time = request.POST.get('start_time')
            session.end_time = request.POST.get('end_time')
            session.save()
            messages.success(request, "Class session updated successfully.")
        elif action == 'delete':
            # Delete session logic
            session.delete()
            messages.success(request, "Class session deleted successfully.")

        return redirect('adjust_class_sessions')

    # Fetch all class sessions
    sessions = ClassSession.objects.all().order_by('-date', '-start_time')
    return render(request, 'attendance/adjust_class_sessions.html', {'sessions': sessions})

@login_required
def manage_departments(request):
    if request.user.role != 'admin':
        return redirect('login')

    departments = Department.objects.all()
    form = DepartmentForm()

    if request.method == 'POST':
        form = DepartmentForm(request.POST)
        if form.is_valid():
            form.save()
            messages.success(request, "Department added successfully.")
            return redirect('manage_departments')

    context = {
        'departments': departments,
        'form': form,
    }
    return render(request, 'attendance/manage_departments.html', context)

@login_required
def manage_options(request):
    if request.user.role != 'admin':
        return redirect('login')

    options = Option.objects.all()
    form = OptionForm()

    if request.method == 'POST':
        form = OptionForm(request.POST)
        if form.is_valid():
            form.save()
            messages.success(request, "Option added successfully.")
            return redirect('manage_options')

    context = {
        'options': options,
        'form': form,
    }
    return render(request, 'attendance/manage_options.html', context)

@login_required
def manage_class_and_levels(request):
    if request.user.role != 'admin':
        return redirect('login')

    class_and_levels = ClassAndLevel.objects.all()
    form = ClassAndLevelForm()

    if request.method == 'POST':
        form = ClassAndLevelForm(request.POST)
        if form.is_valid():
            form.save()
            messages.success(request, "Class and Level added successfully.")
            return redirect('manage_class_and_levels')

    context = {
        'class_and_levels': class_and_levels,
        'form': form,
    }
    return render(request, 'attendance/manage_class_and_levels.html', context)

@login_required
def delete_department(request, pk):
    if request.user.role != 'admin':
        return redirect('login')

    department = get_object_or_404(Department, pk=pk)
    if request.method == 'POST':
        department.delete()
        messages.success(request, "Department deleted successfully.")
    return redirect('manage_departments')

@login_required
def delete_option(request, pk):
    if request.user.role != 'admin':
        return redirect('login')

    option = get_object_or_404(Option, pk=pk)
    if request.method == 'POST':
        option.delete()
        messages.success(request, "Option deleted successfully.")
    return redirect('manage_options')

@login_required
def delete_class_and_level(request, pk):
    if request.user.role != 'admin':
        return redirect('login')

    class_and_level = get_object_or_404(ClassAndLevel, pk=pk)
    if request.method == 'POST':
        class_and_level.delete()
        messages.success(request, "Class and Level deleted successfully.")
    return redirect('manage_class_and_levels')

def get_cached_user_counts():
    cache_key = 'user_counts'
    user_counts = cache.get(cache_key)
    if user_counts is None:
        user_counts = CustomUser.objects.values('role').annotate(count=Count('id'))
        cache.set(cache_key, user_counts, 3600)  # Cache for 1 hour
    return user_counts

def toggle_freeze_user(request, user_id):
    user = get_object_or_404(CustomUser, id=user_id)
    user.is_frozen = not user.is_frozen  # Toggle frozen status
    user.save()
    
    status = "frozen" if user.is_frozen else "unfrozen"
    messages.success(request, f"User {user.username} account has been {status}.")
    
    return redirect('admin_user_list')

@login_required
def session_attendance_detail(request, session_id):
    if request.user.role != 'admin':
        return redirect('login')

    session = get_object_or_404(ClassSession, id=session_id)

    all_students = CustomUser.objects.filter(
        role='student',
        department=session.department,
        option=session.option,
        class_and_level=session.class_and_level
    )

    attendances = Attendance.objects.filter(session=session).select_related('student')

    attendance_status = {attendance.student_id: attendance.status for attendance in attendances}

    students = []
    present_count = 0
    for student in all_students:
        status = attendance_status.get(student.id, 'Absent')
        if status == 'Present':
            present_count += 1
        students.append({
            'student': student,
            'status': status
        })

    total_students = all_students.count()
    attendance_rate = (present_count / total_students) * 100 if total_students > 0 else 0

    context = {
        'session': session,
        'students': students,
        'total_students': total_students,
        'present_students': present_count,
        'attendance_rate': round(attendance_rate, 2)
    }

    return render(request, 'attendance/session_attendance_detail.html', context)

def load_sessions(request):
    show_all = request.GET.get('show_all', 'false') == 'true'  # Check if "See All" is clicked
    search_term = request.GET.get('search', '')
    courses_per_page = 10  # Number of courses per page for "See All"
    
    # Get the sessions and filter by search term if provided
    if search_term:
        sessions = ClassSession.objects.filter(course_name__icontains=search_term).order_by('-date')
    else:
        sessions = ClassSession.objects.all().order_by('-date')

    if show_all:
        # Paginated view when "See All" is clicked
        paginator = Paginator(sessions, courses_per_page)  # Paginate by 10 per page
        page = request.GET.get('page', 1)  # Default to page 1
        try:
            sessions_page = paginator.page(page)
        except PageNotAnInteger:
            sessions_page = paginator.page(1)
        except EmptyPage:
            sessions_page = paginator.page(paginator.num_pages)
        
        context = {
            'sessions': sessions_page,
            'is_paginated': True,  # To show pagination controls
            'has_more': False,  # Hide "See More" button when in paginated view
        }
    else:
        # Show 5 random sessions initially
        sessions = sessions.order_by('?')[:5]  # Random ordering, limit to 5
        context = {
            'sessions': sessions,
            'is_paginated': False,  # No pagination in "See Less"
            'has_more': True,  # Show "See All" button
        }

    return render(request, 'attendance/session_list.html', context)


