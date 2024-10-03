from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth import authenticate, login as auth_login, logout
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.utils import timezone
from django.http import HttpResponse, JsonResponse
from django.middleware.csrf import get_token
from django.contrib.auth import update_session_auth_hash
from datetime import datetime, timedelta
import logging
from django.http import JsonResponse
from .models import Department, Option, ClassAndLevel
from .models import ClassSession, Department, Option, Attendance, CustomUser
from .forms import LoginForm, UserRegistrationForm, UserProfileForm, PasswordUpdateForm, DepartmentForm, OptionForm
# from attendance.reports import generate_report
from .utils import send_notification_email
from attendance import models


logger = logging.getLogger(__name__)


def register(request):
    if request.user.is_authenticated:
        messages.info(request, "You are already registered and logged in.")
        return redirect('home')
    
    if request.method == 'POST':
        form = UserRegistrationForm(request.POST)
        logger.info(f"Registration form data: {request.POST}")
        if form.is_valid():
            try:
                user = form.save()
                        # Send welcome email
                subject = "Welcome to the Attendance System"
                message = f"Hello {user.get_full_name()},\n\nWelcome to the Attendance System. Your account has been successfully created."
                send_notification_email(subject, message, [user.email])
                logger.info(f"New user created: {user.username}, role: {user.role}")
                messages.success(request, "Registration successful. Please log in to continue.")
                return redirect('login')
            except Exception as e:
                logger.error(f"Error creating user: {str(e)}")
                messages.error(request, "An error occurred during registration. Please try again.")
        else:
            logger.error(f"Registration form errors: {form.errors}")
            for field, errors in form.errors.items():
                for error in errors:
                    messages.error(request, f"{field}: {error}")
    else:
        form = UserRegistrationForm()
    
    
    departments = Department.objects.all()  # Add this line to get all departments
    return render(request, 'attendance/register.html', {'form': form, 'departments': departments}) 

def login_view(request):
    if request.method == 'POST':
        form = LoginForm(request.POST)
        logger.info(f"Login form data: {request.POST}")
        if form.is_valid():
            username = form.cleaned_data['username']
            password = form.cleaned_data['password']
            logger.info(f"Attempting login with username: {username}")
            user = authenticate(request, username=username, password=password)
            if user is not None:
                logger.info(f"User authenticated: {user.username}")
                auth_login(request, user)
                if user.role == 'admin':
                    return redirect('admin_dashboard')
                elif user.role == 'staff':
                    return redirect('staff_dashboard')
                elif user.role == 'student':
                    return redirect('student_dashboard')
                else:
                    return redirect('home')
            else:
                logger.error(f"Authentication failed for username: {username}")
                messages.error(request, 'Invalid username or password')
        else:
            logger.error(f"Login form errors: {form.errors}")
    else:
        form = LoginForm()

    return render(request, 'attendance/login.html', {'form': form})

def home(request):
    if not request.user.is_authenticated:
        return redirect('register')
    
    if request.user.role == 'admin':
        return redirect('admin_dashboard')
    elif request.user.role == 'staff':
        return redirect('staff_dashboard')
    else:  # student
        return redirect('student_dashboard')

def logout_view(request):
    logout(request)
    messages.info(request, "You have been logged out successfully.")
    return redirect('login')

@login_required
def mark_attendance(request, session_id, session_token):
    try:
        # Fetch the session based on session ID and token
        session = ClassSession.objects.get(id=session_id, session_token=session_token)
        current_time = timezone.now()

        # Check if the student's profile is incomplete
        if request.user.department is None or request.user.option is None or request.user.class_and_level is None:
            # Log the incomplete profile for the admin
            missing_fields = []
            if not request.user.department:
                missing_fields.append("Department")
            if not request.user.option:
                missing_fields.append("Option")
            if not request.user.class_and_level:
                missing_fields.append("Class and Level")

            logger.warning(f"Student {request.user.username} was prevented from marking attendance. Missing fields: {', '.join(missing_fields)}")
            
            # Notify the student
            messages.error(request, "Your profile is incomplete (Missing: " + ", ".join(missing_fields) + "). Please contact the admin.")
            return render(request, 'error.html', {'message': 'Your profile is incomplete. Please contact the admin.'})

        # Check if the session is active (within the scheduled time)
        if not session.is_active():
            logger.warning(f"Session {session_id} is not currently active. Student: {request.user.username}")
            messages.error(request, "This session is not active or has expired.")
            return render(request, 'error.html', {'message': 'This session is not active or has expired.'})

        # Prevent duplicate attendance records
        existing_attendance = Attendance.objects.filter(
            student=request.user,
            session=session
        ).first()

        if existing_attendance:
            logger.info(f"Student {request.user.username} has already marked attendance for session {session.course_name}.")
            messages.warning(request, "You have already marked attendance for this session.")
            return render(request, 'error.html', {'message': 'You have already marked attendance for this session.'})

        # Mark attendance
        attendance = Attendance.objects.create(
            student=request.user,
            session=session,
            status='Present',
            entry_time=current_time
        )
        logger.info(f"Attendance marked for {request.user.username} in session {session.course_name}")

        # Success message for the student
        messages.success(request, "Your attendance has been successfully recorded.")
        context = {
            'session': session,
            'attendance': attendance
        }
        return render(request, 'attendance/attendance_marked.html', context)

    except ClassSession.DoesNotExist:
        logger.error(f"Class session with ID {session_id} does not exist.")
        return render(request, 'error.html', {'message': 'Invalid session or QR code.'})

    except Exception as e:
        logger.error(f"Error in mark_attendance: {str(e)}")
        return render(request, 'error.html', {'message': 'An error occurred while marking attendance.'})


@login_required
def edit_profile(request):
    if request.method == 'POST':
        profile_form = UserProfileForm(request.POST, instance=request.user)
        password_form = PasswordUpdateForm(user=request.user, data=request.POST)

        if profile_form.is_valid() and password_form.is_valid():
            profile_form.save()
            user = password_form.save()
            update_session_auth_hash(request, user)  # Keeps the user logged in after password change
            messages.success(request, 'Your profile and password were updated successfully!')
            return redirect('edit_profile')
        else:
            messages.error(request, 'Please correct the errors below.')

    else:
        profile_form = UserProfileForm(instance=request.user)
        password_form = PasswordUpdateForm(user=request.user)

    departments = Department.objects.all()

    context = {
        'profile_form': profile_form,
        'password_form': password_form,
        'departments': departments,
    }

    return render(request, 'attendance/edit_profile.html', context)

@login_required
def request_account_deletion(request):
    if request.method == 'POST':
        user = request.user
        user.deletion_requested = True
        user.save()
         # Notify admin about deletion request
        subject = "Account Deletion Request"
        message = f"User {user.get_full_name()} (ID: {user.id}) has requested account deletion."
        admin_emails = [admin.email for admin in CustomUser.objects.filter(role='admin')]
        send_notification_email(subject, message, admin_emails)
        messages.success(request, 'Your account deletion request has been submitted.')
        logout(request)
        return redirect('login')
    return render(request, 'attendance/request_account_deletion.html')

def get_csrf_token(request):
    token = get_token(request)
    return JsonResponse({'csrf_token': token})


def get_options(request):
    department_id = request.GET.get('department_id')
    options = Option.objects.filter(department_id=department_id).values('id', 'name')
    print(f"Options for department {department_id}: {list(options)}") 
    return JsonResponse(list(options), safe=False)

def get_class_and_levels(request):
    option_id = request.GET.get('option_id')
    class_and_levels = ClassAndLevel.objects.filter(option_id=option_id).values('id', 'name')
    print(f"Class and Levels for option {option_id}: {list(class_and_levels)}") 
    return JsonResponse(list(class_and_levels), safe=False)


from django.http import JsonResponse
from django.views.decorators.http import require_POST
from django.contrib.auth.decorators import login_required
from .utils import send_notification_email
import traceback

@login_required
@require_POST
def test_email(request):
    try:
        subject = "Test Email from Admin Dashboard"
        message = "This is a test email sent from the admin dashboard."
        recipient_list = [request.user.email]
        
        success = send_notification_email(subject, message, recipient_list)
        
        if success:
            return JsonResponse({'message': 'Test email sent successfully!'})
        else:
            return JsonResponse({'message': 'Failed to send test email.'}, status=500)
    except Exception as e:
        error_traceback = traceback.format_exc()
        print(f"Error in test_email view: {str(e)}")
        print(f"Traceback: {error_traceback}")
        return JsonResponse({'message': f'An error occurred: {str(e)}', 'traceback': error_traceback}, status=500)


##announcements

from django.contrib import messages
from .models import Announcement
from .forms import AnnouncementForm


@login_required
def view_announcements(request):
    # Fetch all admin announcements, visible to everyone (students, staff, admin)
    admin_announcements = Announcement.objects.filter(announcement_type='admin')

    # Initialize staff_announcements with an empty queryset
    staff_announcements = Announcement.objects.none()

    # Role-based filtering for announcements
    if request.user.role == 'student':
        # Students see only announcements specific to their department, option, and class_group
        staff_announcements = Announcement.objects.filter(
            announcement_type='staff',
            department=request.user.department,
            option=request.user.option,
            class_and_level=request.user.class_and_level  # Ensure this matches a Class/Level model, not a CustomUser instance
        )
    elif request.user.role == 'staff':
        # Staff can view announcements they created or relevant to their department
        staff_announcements = Announcement.objects.filter(created_by=request.user)
    elif request.user.role == 'admin':
        # Admins can view all staff announcements
        staff_announcements = Announcement.objects.filter(announcement_type='staff')

    # Handle marking announcements as read
    announcements_to_mark_read = Announcement.objects.none()  # Initialize as empty in case of no POST request
    if request.method == 'POST':  # When user clicks the bell or views
        announcements_to_mark_read = Announcement.objects.filter(
            announcement_type='admin'
        ).exclude(read_by=request.user)  # Get unread announcements

        # Mark each announcement as read by adding the current user to the read_by field
        for announcement in announcements_to_mark_read:
            announcement.read_by.add(request.user)  # Assuming `read_by` is a ManyToManyField
            announcement.save()

    context = {
        'admin_announcements': admin_announcements,
        'staff_announcements': staff_announcements,
        'unread_notifications': announcements_to_mark_read.count(),  # Pass unread notifications count to context
    }

    return render(request, 'attendance/view_announcements.html', context)

@login_required
def create_announcement(request):
    if request.method == 'POST':
        form = AnnouncementForm(request.POST or None, user=request.user)
        if form.is_valid():
            announcement = form.save(commit=False)
            announcement.created_by = request.user

            # Assign appropriate announcement type
            if request.user.role == 'admin':
                announcement.announcement_type = 'admin'
            elif request.user.role == 'staff':
                announcement.announcement_type = 'staff'

            announcement.save()
            messages.success(request, 'Announcement created successfully!')
            return redirect('view_announcements')
        else:
            messages.error(request, 'Error in form submission. Please check the details.')
    else:
        form = AnnouncementForm()

    return render(request, 'attendance/create_announcement.html', {'form': form})

from .models import Announcement

@login_required
def admin_dashboard(request):
    # Fetch the unread announcements (or notifications)
    unread_notifications = Announcement.objects.filter(announcement_type='admin').exclude(read_by=request.user).count()

    
    # Fetch recent announcements (or notifications)
    notifications = Announcement.objects.filter(announcement_type='admin').order_by('-created_at')[:5]  # Get the latest 5 announcements
    
    context = {
        'unread_notifications': unread_notifications,
        'notifications': notifications,
        # Other context variables like user stats, etc.
    }
    
    return render(request, 'attendance/admin_dashboard.html', context)


###reports

from django.shortcuts import render
from django.http import JsonResponse, HttpResponseForbidden
from django.contrib.auth.decorators import login_required
from .models import Department, Option, ClassAndLevel, Attendance, ClassSession
from django.db.models import Count
from datetime import datetime, timedelta

@login_required
def generate_reports(request):
    
    logger.info("generate_reports view called")
    if request.user.role not in ['admin', 'staff']:
        return HttpResponseForbidden("Only admin and staff users can access this page.")
    
    if request.user.role == 'admin':
        departments = Department.objects.all()
        options = Option.objects.all()
        class_and_levels = ClassAndLevel.objects.all()
    else:  # Staff
        departments = Department.objects.filter(classsession__lecturer=request.user).distinct()
        options = Option.objects.filter(classsession__lecturer=request.user).distinct()
        class_and_levels = ClassAndLevel.objects.filter(classsession__lecturer=request.user).distinct()
    
    context = {
        'departments': departments,
        'options': options,
        'class_and_levels': class_and_levels,
        'is_admin': request.user.role == 'admin',
    }
    return render(request, 'attendance/generate_reports.html', context)
@login_required
def get_filtered_options(request):
    department_id = request.GET.get('department')
    options = Option.objects.filter(department_id=department_id).values('id', 'name')
    return JsonResponse(list(options), safe=False)

@login_required
def get_filtered_classes(request):
    option_id = request.GET.get('option')
    classes = ClassAndLevel.objects.filter(option_id=option_id).values('id', 'name')
    return JsonResponse(list(classes), safe=False)


@login_required
def get_attendance_stats(request):
    logger.info("get_attendance_stats view called")
    logger.info(f"GET parameters: {request.GET}")

    
    if request.user.role not in ['admin', 'staff']:
        return JsonResponse({"error": "Only admin and staff users can access this data."}, status=403)

    department_id = request.GET.get('department')
    option_id = request.GET.get('option')
    class_level_id = request.GET.get('class_level')
    course_name = request.GET.get('course')

    queryset = Attendance.objects.all()

    if request.user.role == 'staff':
        queryset = queryset.filter(session__lecturer=request.user)

    if department_id and department_id != 'all':
        queryset = queryset.filter(session__department_id=department_id)
    if option_id and option_id != 'all':
        queryset = queryset.filter(session__option_id=option_id)
    if class_level_id and class_level_id != 'all':
        queryset = queryset.filter(session__class_and_level_id=class_level_id)
    if course_name and course_name != 'all':
        queryset = queryset.filter(session__course_name=course_name)

    # Calculate statistics
    total_sessions = ClassSession.objects.filter(
        date__gte=datetime.now() - timedelta(days=30)
    )
    if request.user.role == 'staff':
        total_sessions = total_sessions.filter(lecturer=request.user)
    total_sessions = total_sessions.count()

    present_count = queryset.filter(status='Present').count()
    average_attendance = (present_count / total_sessions * 100) if total_sessions > 0 else 0

    department_stats = list(queryset.values('session__department__name')
                           .annotate(count=Count('id'))
                           .values('session__department__name', 'count'))
    
    course_stats = list(queryset.values('session__course_name')
                        .annotate(count=Count('id'))
                        .values('session__course_name', 'count'))

    data = {
        'totalSessions': total_sessions,
        'averageAttendance': round(average_attendance, 2),
        'departmentStats': department_stats,
        'courseStats': course_stats,
    }
    
    logger.info(f"Returning data: {data}")
    return JsonResponse(data)