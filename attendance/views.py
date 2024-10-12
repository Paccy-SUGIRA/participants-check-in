import json
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth import authenticate, login as auth_login, logout
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.utils import timezone
from django.http import FileResponse, HttpResponse, JsonResponse, HttpResponseForbidden
from django.middleware.csrf import get_token
from django.contrib.auth import update_session_auth_hash
from datetime import datetime, timedelta
import logging
from django.db.models import Q, Count, Avg
from .models import Announcement
from .forms import AnnouncementForm
from .models import ClassSession, Department, Option, Attendance, CustomUser
from .forms import LoginForm, UserRegistrationForm, UserProfileForm, PasswordUpdateForm, DepartmentForm, OptionForm
from django.db.models import Count, Sum, F, Q, Case, When, IntegerField, FloatField, ExpressionWrapper
from django.db.models.functions import Cast
# from attendance.reports import generate_report
from .utils import send_notification_email
from attendance import models
from .models import ClassSession, Attendance, LecturerLocation, ClassAndLevel
from geopy.distance import geodesic
from io import BytesIO
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter, landscape
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer
from reportlab.lib.styles import getSampleStyleSheet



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
                elif user.is_frozen:
                 messages.error(request, "Your account has been frozen. Please contact the admin.")
               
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
        
           # Get student's location from request
        student_lat = request.POST.get('latitude')
        student_lon = request.POST.get('longitude')

        if not student_lat or not student_lon:
            messages.error(request, "Unable to get your location. Please enable location services and try again.")
            return render(request, 'error.html', {'message': 'Location data is missing.'})

        # Get lecturer's location
        lecturer_location = LecturerLocation.objects.filter(lecturer=session.lecturer).latest()
        if not lecturer_location:
            messages.error(request, "Lecturer's location is not available.")
            return render(request, 'error.html', {'message': 'Lecturer location is not available.'})

        # Calculate distance
        student_location = (float(student_lat), float(student_lon))
        lecturer_location_tuple = (lecturer_location.latitude, lecturer_location.longitude)
        distance = geodesic(student_location, lecturer_location_tuple).meters

        if distance > 50:
            messages.error(request, "You are too far from the lecture location.")
            return render(request, 'error.html', {'message': 'You are too far from the lecture location.'})

        # Prevent duplicate attendance records
        existing_attendance = Attendance.objects.filter(
            student=request.user,
            session=session
        ).first()

        if existing_attendance:
            logger.info(f"Student {request.user.username} has already marked attendance for session {session.course_name}.")
            messages.warning(request, "You have already marked attendance for this session.")
            return render(request, 'error.html', {'message': 'You have already marked attendance for this session.'})
        
           # Check location if latitude and longitude are provided
        if student_lat and student_lon:
                    staff_location = LecturerLocation.objects.filter(staff=session.lecturer).latest('timestamp')
                    if staff_location:
                        student_location = (float(student_lat), float(student_lon))
                        staff_location_tuple = (staff_location.latitude, staff_location.longitude)
                        distance = geodesic(student_location, staff_location_tuple).meters

                        if distance > 50:
                            return JsonResponse({'status': 'error', 'message': 'You are too far from the class location'}, status=400)
                    else:
                        logger.warning(f"Staff location not found for session {session.id}")
                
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

@login_required
def view_announcements(request):
    
    # Calculate the expiration date (15 days ago from now)
    expiration_date = timezone.now() - timedelta(days=15)

    # Step 1: Delete announcements older than 15 days and not pinned
    Announcement.objects.filter(is_pinned=False, created_at__lt=expiration_date).delete()

    # Step 2: Fetch the non-expired admin announcements (pinned or created within the last 15 days)
    admin_announcements = Announcement.objects.filter(
        announcement_type='admin'
    ).filter(
        Q(is_pinned=True) | Q(created_at__gte=expiration_date)
    ).order_by('-created_at')

    # Initialize staff_announcements with an empty queryset
    staff_announcements = Announcement.objects.none()

    # Step 3: Role-based filtering for announcements (students, staff, admin)
    if request.user.role == 'student':
        # Students can only see announcements created by staff in their department, option, and class level
        staff_announcements = Announcement.objects.filter(
            announcement_type='staff',
            department=request.user.department,
            option=request.user.option,
            class_and_level=request.user.class_and_level
        ).filter(
            Q(is_pinned=True) | Q(created_at__gte=expiration_date)
        ).order_by('-created_at')
    
    elif request.user.role == 'staff':
        # Staff only see the announcements they created
        staff_announcements = Announcement.objects.filter(
            created_by=request.user
        ).filter(
            Q(is_pinned=True) | Q(created_at__gte=expiration_date)
        ).order_by('-created_at')

    # Admins should not see any staff announcements (Remove this part)
    # elif request.user.role == 'admin':
    #     staff_announcements = Announcement.objects.filter(
    #         announcement_type='staff'
    #     ).filter(
    #         Q(is_pinned=True) | Q(created_at__gte=expiration_date)
    #     ).order_by('-created_at')

    context = {
        'admin_announcements': admin_announcements,
        'staff_announcements': staff_announcements,
    }

    return render(request, 'attendance/view_announcements.html', context)

@login_required
def create_announcement(request):
    if request.method == 'POST':
        # Pass 'user' when form is submitted with data
        form = AnnouncementForm(request.POST, user=request.user)
        if form.is_valid():
            announcement = form.save(commit=False)
            announcement.created_by = request.user

            # Assign appropriate announcement type
            if request.user.role == 'admin':
                announcement.announcement_type = 'admin'
            elif request.user.role == 'staff':
                announcement.announcement_type = 'staff'

            announcement.save()
            # messages.success(request, 'Announcement created successfully!')
            return redirect('view_announcements')
        else:
            messages.error(request, 'Error in form submission. Please check the details.')
    else:
        # Pass 'user' when rendering the form initially
        form = AnnouncementForm(user=request.user)

    return render(request, 'attendance/create_announcement.html', {'form': form})

@login_required
def admin_dashboard(request):
    # Fetch unread admin announcements (those not read by the current user)
    unread_notifications = Announcement.objects.filter(
        announcement_type='admin'
    ).exclude(read_by=request.user).count()

    # Fetch recent announcements, ordered by creation date, limit to the latest 5
    notifications = Announcement.objects.filter(
        announcement_type='admin'
    ).order_by('-created_at')[:5]  # Only show the latest 5

    context = {
        'unread_notifications': unread_notifications,  # Red notification count
        'notifications': notifications,  # List of recent announcements
    }
    
    return render(request, 'attendance/admin_dashboard.html', context)

###reports

@login_required
def generate_reports(request):
    logger.info(f"generate_reports view called by {request.user}")

    # Check if the user has a role attribute
    if not hasattr(request.user, 'role'):
        logger.error(f"User {request.user} does not have a role attribute.")
        return HttpResponseForbidden("User role not defined.")
    
    # Role-based access control
    if request.user.role not in ['admin', 'staff']:
        return HttpResponseForbidden("Only admin and staff users can access this page.")
    
    # Admin: retrieve all records
    if request.user.role == 'admin':
        departments = Department.objects.all()
        options = Option.objects.all()
        class_and_levels = ClassAndLevel.objects.all()

    else:  # Staff: filter based on lecturer
        logger.info(f"Fetching data for staff {request.user}")
        departments = Department.objects.filter(classsession__lecturer=request.user).distinct()
        options = Option.objects.filter(classsession__lecturer=request.user).distinct()
        class_and_levels = ClassAndLevel.objects.filter(classsession__lecturer=request.user).distinct()
        
        # Log results for staff
        logger.info(f"Departments found for staff: {departments}")
        logger.info(f"Options found for staff: {options}")
        logger.info(f"Class and levels found for staff: {class_and_levels}")
        
        if not departments.exists():
            logger.warning(f"No departments found for user {request.user}")
        if not options.exists():
            logger.warning(f"No options found for user {request.user}")
        if not class_and_levels.exists():
            logger.warning(f"No class and levels found for user {request.user}")

    # Prepare the context
    context = {
        'departments': departments if departments.exists() else None,
        'options': options if options.exists() else None,
        'class_and_levels': class_and_levels if class_and_levels.exists() else None,
        'is_admin': request.user.role == 'admin',
    }
    
    # Add date range to the context
    context['start_date'] = (datetime.now() - timedelta(days=30)).strftime('%Y-%m-%d')
    context['end_date'] = datetime.now().strftime('%Y-%m-%d')
    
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
    
    if request.user.role not in ['admin', 'staff']:
        return JsonResponse({"error": "Only admin and staff users can access this data."}, status=403)

    department_id = request.GET.get('department')
    option_id = request.GET.get('option')
    class_level_id = request.GET.get('class_level')
    course_name = request.GET.get('course')
    start_date = request.GET.get('start_date')
    end_date = request.GET.get('end_date')

    queryset = ClassSession.objects.all()

    if request.user.role == 'staff':
        queryset = queryset.filter(lecturer=request.user)

    if department_id and department_id != 'all':
        queryset = queryset.filter(department_id=department_id)
    if option_id and option_id != 'all':
        queryset = queryset.filter(option_id=option_id)
    if class_level_id and class_level_id != 'all':
        queryset = queryset.filter(class_and_level_id=class_level_id)
    if course_name and course_name != 'all':
        queryset = queryset.filter(course_name=course_name)
    if start_date and end_date:
        queryset = queryset.filter(date__range=[start_date, end_date])

    # Calculate overall statistics
    total_sessions = queryset.count()
    total_students = CustomUser.objects.filter(role='student', attendance__session__in=queryset).distinct().count()
    present_attendances = Attendance.objects.filter(session__in=queryset, status='Present').count()
    
    average_attendance_rate = (present_attendances / (total_sessions * total_students)) * 100 if total_sessions * total_students > 0 else 0

    department_stats = []
    for class_level in ClassAndLevel.objects.filter(classsession__in=queryset).distinct():
        class_sessions = queryset.filter(class_and_level=class_level)
        class_students = CustomUser.objects.filter(role='student', attendance__session__in=class_sessions).distinct().count()
        class_present = Attendance.objects.filter(session__in=class_sessions, status='Present').count()
        class_rate = (class_present / (class_sessions.count() * class_students)) * 100 if class_sessions.count() * class_students > 0 else 0
        department_stats.append({
            'department__name': str(class_level),  # Using class level name instead of department
            'total_students': class_students,
            'present_students': class_present,
            'attendance_rate': round(class_rate, 2)
        })

    course_stats = []
    for course in queryset.values('course_name').distinct():
        course_sessions = queryset.filter(course_name=course['course_name'])
        course_students = CustomUser.objects.filter(role='student', attendance__session__in=course_sessions).distinct().count()
        course_present = Attendance.objects.filter(session__in=course_sessions, status='Present').count()
        course_rate = (course_present / (course_sessions.count() * course_students)) * 100 if course_sessions.count() * course_students > 0 else 0
        course_stats.append({
            'course_name': course['course_name'],
            'total_students': course_students,
            'present_students': course_present,
            'attendance_rate': round(course_rate, 2)
        })

    data = {
        'totalSessions': total_sessions,
        'totalStudents': total_students,
        'averageAttendance': round(average_attendance_rate, 2),
        'departmentStats': department_stats,
        'courseStats': course_stats,
    }

    logger.info(f"Returning data: {data}")
    return JsonResponse(data)

@login_required
def export_pdf_report(request):
    # Get the data
    department_id = request.GET.get('department', 'all')
    option_id = request.GET.get('option', 'all')
    class_level_id = request.GET.get('class_level', 'all')
    course_name = request.GET.get('course', 'all')
    start_date = request.GET.get('start_date')
    end_date = request.GET.get('end_date')

    # Call get_attendance_stats to get the data
    data = json.loads(get_attendance_stats(request).content)

    # Create a file-like buffer to receive PDF data
    buffer = BytesIO()

    # Create the PDF object, using the buffer as its "file."
    doc = SimpleDocTemplate(buffer, pagesize=landscape(letter))

    # Container for the 'Flowable' objects
    elements = []

    # Add title
    styles = getSampleStyleSheet()
    elements.append(Paragraph("Attendance Report", styles['Title']))
    elements.append(Spacer(1, 12))

    # Add date range
    elements.append(Paragraph(f"Date Range: {start_date} to {end_date}", styles['Normal']))
    elements.append(Spacer(1, 12))

    # Add overall statistics
    elements.append(Paragraph("Overall Statistics", styles['Heading2']))
    overall_data = [
        ["Total Sessions", "Total Students", "Average Attendance"],
        [data['totalSessions'], data['totalStudents'], f"{data['averageAttendance']}%"]
    ]
    t = Table(overall_data)
    t.setStyle(TableStyle([('BACKGROUND', (0, 0), (-1, 0), colors.grey),
                           ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
                           ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
                           ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
                           ('FONTSIZE', (0, 0), (-1, 0), 14),
                           ('BOTTOMPADDING', (0, 0), (-1, 0), 12),
                           ('BACKGROUND', (0, 1), (-1, -1), colors.beige),
                           ('TEXTCOLOR', (0, 1), (-1, -1), colors.black),
                           ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
                           ('FONTNAME', (0, 1), (-1, -1), 'Helvetica'),
                           ('FONTSIZE', (0, 1), (-1, -1), 12),
                           ('TOPPADDING', (0, 1), (-1, -1), 6),
                           ('BOTTOMPADDING', (0, 1), (-1, -1), 6),
                           ('GRID', (0, 0), (-1, -1), 1, colors.black)]))
    elements.append(t)
    elements.append(Spacer(1, 12))

    # Add department statistics
    elements.append(Paragraph("Department Statistics", styles['Heading2']))
    dept_data = [["Department", "Total Students", "Present Students", "Attendance Rate"]]
    for dept in data['departmentStats']:
        dept_data.append([dept['department__name'], dept['total_students'], 
                          dept['present_students'], f"{dept['attendance_rate']}%"])
    t = Table(dept_data)
    t.setStyle(TableStyle([('BACKGROUND', (0, 0), (-1, 0), colors.grey),
                           ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
                           ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
                           ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
                           ('FONTSIZE', (0, 0), (-1, 0), 12),
                           ('BOTTOMPADDING', (0, 0), (-1, 0), 12),
                           ('BACKGROUND', (0, 1), (-1, -1), colors.beige),
                           ('TEXTCOLOR', (0, 1), (-1, -1), colors.black),
                           ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
                           ('FONTNAME', (0, 1), (-1, -1), 'Helvetica'),
                           ('FONTSIZE', (0, 1), (-1, -1), 10),
                           ('TOPPADDING', (0, 1), (-1, -1), 6),
                           ('BOTTOMPADDING', (0, 1), (-1, -1), 6),
                           ('GRID', (0, 0), (-1, -1), 1, colors.black)]))
    elements.append(t)
    elements.append(Spacer(1, 12))

    # Add course statistics
    elements.append(Paragraph("Course Statistics", styles['Heading2']))
    course_data = [["Course", "Total Students", "Present Students", "Attendance Rate"]]
    for course in data['courseStats']:
        course_data.append([course['course_name'], course['total_students'], 
                            course['present_students'], f"{course['attendance_rate']}%"])
    t = Table(course_data)
    t.setStyle(TableStyle([('BACKGROUND', (0, 0), (-1, 0), colors.grey),
                           ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
                           ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
                           ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
                           ('FONTSIZE', (0, 0), (-1, 0), 12),
                           ('BOTTOMPADDING', (0, 0), (-1, 0), 12),
                           ('BACKGROUND', (0, 1), (-1, -1), colors.beige),
                           ('TEXTCOLOR', (0, 1), (-1, -1), colors.black),
                           ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
                           ('FONTNAME', (0, 1), (-1, -1), 'Helvetica'),
                           ('FONTSIZE', (0, 1), (-1, -1), 10),
                           ('TOPPADDING', (0, 1), (-1, -1), 6),
                           ('BOTTOMPADDING', (0, 1), (-1, -1), 6),
                           ('GRID', (0, 0), (-1, -1), 1, colors.black)]))
    elements.append(t)

    # Build the PDF
    doc.build(elements)

    # FileResponse sets the Content-Disposition header so that browsers
    # present the option to save the file.
    buffer.seek(0)
    return FileResponse(buffer, as_attachment=True, filename='attendance_report.pdf')
