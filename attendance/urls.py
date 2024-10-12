###
from django.urls import path
from . import views
from . import admin_dashboard
from . import staff_dashboard
from . import student_dashboard
from django.conf import settings
from django.conf.urls.static import static
from attendance.views import mark_attendance
from .forms import CustomPasswordResetForm
from django.contrib.auth import views as auth_views

####

urlpatterns = [
    path('', views.home, name='home'),
    path('login/', views.login_view, name='login'),
    path('register/', views.register, name='register'),
    path('logout/', views.logout_view, name='logout'),

    path('edit-profile/', views.edit_profile, name='edit_profile'),
    path('request-account-deletion/', views.request_account_deletion, name='request_account_deletion'),
    path('profile/password/', views.edit_profile, name='change_password'),
    # path('generate-reports/', views.generate_reports_view, name='generate_reports'),
    path('get_options/', views.get_options, name='get_options'),
    path('get_class_and_levels/', views.get_class_and_levels, name='get_class_and_levels'),
     path('export-pdf-report/', views.export_pdf_report, name='export_pdf_report'),

    # Admin routes
    path('admin-dashboard/', admin_dashboard.admin_dashboard, name='admin_dashboard'),
    path('create-class-session/', admin_dashboard.create_class_session, name='create_class_session'),
    path('adjust_class_sessions/', admin_dashboard. adjust_class_sessions, name='adjust_class_sessions'),
    path('load-sessions/', admin_dashboard.load_sessions, name='load_sessions'),

    

    path('manage-deletion-requests/', admin_dashboard.manage_deletion_requests, name='manage_deletion_requests'),
    path('manage_departments/', admin_dashboard.manage_departments, name='manage_departments'),
    path('manage_options/', admin_dashboard.manage_options, name='manage_options'),
    path('manage_class_and_levels/', admin_dashboard.manage_class_and_levels, name='manage_class_and_levels'),
    path('delete_department/<int:pk>/', admin_dashboard.delete_department, name='delete_department'),
    path('delete_option/<int:pk>/', admin_dashboard.delete_option, name='delete_option'),
    path('delete_class_and_level/<int:pk>/', admin_dashboard.delete_class_and_level, name='delete_class_and_level'),

    # path('recent-sessions/', views.recent_sessions, name='recent_sessions'),
    path('session_attendance_detail/<int:session_id>/', admin_dashboard.session_attendance_detail, name='session_attendance_detail'),


    # Staff routes
    path('staff-dashboard/', staff_dashboard.staff_dashboard, name='staff_dashboard'),

    # path('staff/statistics/', staff_dashboard.staff_statistics, name='staff_statistics'),
    path('staff/past-session/<int:session_id>/', staff_dashboard.past_session_attendance, name='past_session_attendance'),
    path('staff/session/<int:session_id>/', staff_dashboard.staff_session_detail, name='staff_session_detail'),
    path('enable_second_scan/<int:session_id>/enable-second-scan/', staff_dashboard.enable_second_scan, name='enable_second_scan'),
    path('staff/course-attendance-overview/', staff_dashboard.course_attendance_overview, name='course_attendance_overview'),

    path('detailed-report/', staff_dashboard.detailed_attendance_report, name='detailed_attendance_report'),
    path('export-pdf-report/', staff_dashboard.export_pdf_report, name='export_pdf_report'),


    # Student routes
    path('student-dashboard/', student_dashboard.student_dashboard, name='student_dashboard'),
    path('mark-attendance/<int:session_id>/<str:session_token>/', views.mark_attendance, name='mark_attendance'),
    path('student/course-attendance-overview/', student_dashboard.student_course_attendance_overview, name='student_course_attendance_overview'),

      # New URL patterns
    path('admin_user_list/', admin_dashboard.admin_user_list, name='admin_user_list'),
    path('toggle_freeze_user/<int:user_id>/', admin_dashboard.toggle_freeze_user, name='toggle_freeze_user'),
    path('session_attendance_detail/<int:session_id>/', admin_dashboard.session_attendance_detail, name='session_attendance_detail'),
    
     #email url

    
    path('password_reset/', auth_views.PasswordResetView.as_view(
        template_name='attendance/custom_password_reset_form.html',
        email_template_name='registration/password_reset_email.html',
        subject_template_name='registration/password_reset_subject.txt'
    ), name='password_reset'),
    path('password_reset/done/', auth_views.PasswordResetDoneView.as_view(
        template_name='attendance/custom_password_reset_done.html'
    ), name='password_reset_done'),
    path('reset/<uidb64>/<token>/', auth_views.PasswordResetConfirmView.as_view(
        template_name='attendance/custom_password_reset_confirm.html'
    ), name='password_reset_confirm'),
    path('reset/done/', auth_views.PasswordResetCompleteView.as_view(
        template_name='attendance/custom_password_reset_complete.html'
    ), name='password_reset_complete'),


  #announcements

    path('announcements/', views.view_announcements, name='view_announcements'),
    path('announcements/create/', views.create_announcement, name='create_announcement'),

    ##report
    path('reports/', views.generate_reports, name='generate_reports'),
    path('get-attendance-stats/', views.get_attendance_stats, name='get_attendance_stats'),
    path('get-filtered-options/', views.get_filtered_options, name='get_filtered_options'),
    path('get-filtered-classes/', views.get_filtered_classes, name='get_filtered_classes'),

    
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)



   