from django.db import models
from django.utils import timezone
from django.contrib.auth.models import AbstractUser, Group, Permission
import datetime
from datetime import timedelta
from io import BytesIO
from django.core.files.uploadedfile import InMemoryUploadedFile

from django.utils.translation import gettext_lazy as _
from django.contrib.auth import get_user_model
from django.conf import settings

import qrcode
import uuid
import logging

logger = logging.getLogger(__name__)


class Department(models.Model):
    name = models.CharField(max_length=100, unique=True)

    def __str__(self):
        return self.name

class Option(models.Model):
    name = models.CharField(max_length=100)
    department = models.ForeignKey(Department, on_delete=models.CASCADE, related_name='options')

    def __str__(self):
        return f"{self.department.name} - {self.name}"
    
class ClassAndLevel(models.Model):
    name = models.CharField(max_length=100)  # e.g., 'First Year', 'Second Year', 'Masters Level 1'
    option = models.ForeignKey(Option, on_delete=models.CASCADE, related_name='class_and_levels')

    def __str__(self):
        return f"{self.option.department.name} - {self.option.name} - {self.name}"

class CustomUser(AbstractUser):
    ROLE_CHOICES = (
        ('admin', 'Admin'),
        ('staff', 'Staff'),
        ('student', 'Student'),
    )
    
    role = models.CharField(max_length=10, choices=ROLE_CHOICES, default='student')
    deletion_requested = models.BooleanField(default=False)
    registration_number = models.CharField(max_length=20, unique=True, null=True, blank=True)
    
    # Linked to Department, Option, and ClassAndLevel
    department = models.ForeignKey(Department, on_delete=models.SET_NULL, null=True, blank=True)
    option = models.ForeignKey(Option, on_delete=models.SET_NULL, null=True, blank=True)
    class_and_level = models.ForeignKey(ClassAndLevel, on_delete=models.SET_NULL, null=True, blank=True)

    is_frozen = models.BooleanField(default=False)  # New field for freezing accounts
    
    # Registration year field
    registration_year = models.CharField(max_length=4, null=True, blank=True)

    # Standard groups and permissions fields
    groups = models.ManyToManyField(
        Group,
        verbose_name='groups',
        blank=True,
        help_text='The groups this user belongs to. A user will get all permissions granted to each of their groups.',
        related_name="customuser_set",
        related_query_name="user",
    )
    
    user_permissions = models.ManyToManyField(
        Permission,
        verbose_name='user permissions',
        blank=True,
        help_text='Specific permissions for this user.',
        related_name="customuser_set",
        related_query_name="user",
    )

    def __str__(self):
        return f"{self.registration_number} - {self.get_full_name()}"

class ClassSession(models.Model):
    course_name = models.CharField(max_length=100)
    # lecturer = models.ForeignKey(CustomUser, on_delete=models.CASCADE, limit_choices_to={'role': 'staff'})
    date = models.DateField()
    start_time = models.TimeField()
    end_time = models.TimeField()
    qr_code = models.ImageField(upload_to='qr_codes/', blank=True, null=True)
    session_token = models.CharField(max_length=100, unique=True, blank=True, null=True)
    is_qr_active = models.BooleanField(default=False)
    department = models.ForeignKey(Department, on_delete=models.CASCADE, null=True, blank=True)
    option = models.ForeignKey(Option, on_delete=models.CASCADE, null=True, blank=True)
    class_and_level = models.ForeignKey(ClassAndLevel, on_delete=models.CASCADE, null=True, blank=True)
    lecturer = models.ForeignKey(CustomUser, on_delete=models.CASCADE, limit_choices_to={'role': 'staff'})
    

    qr_active_duration = models.DurationField(default=datetime.timedelta(minutes=25),
                                              help_text="How long the QR code remains active after the scheduled end time")
    second_scan_required = models.BooleanField(default=False, help_text="If enabled, students must scan twice to get full attendance.")
    second_scan_start_time = models.TimeField(null=True, blank=True, help_text="Time when the second scan becomes available.")


    def is_session_time(self):
        now = timezone.now()
        session_start = timezone.make_aware(datetime.datetime.combine(self.date, self.start_time))
        session_end = timezone.make_aware(datetime.datetime.combine(self.date, self.end_time))
        return session_start <= now <= session_end

    def is_active(self):
        return self.is_session_time()

    def update_qr_status(self):
        is_active = self.is_active()
        if self.is_qr_active != is_active:
            self.is_qr_active = is_active
            self.save(update_fields=['is_qr_active'])

    @property
    def qr_active_until(self):
        return datetime.datetime.combine(self.date, self.end_time) + self.qr_active_duration
    
    def is_second_scan_active(self):
        if not self.second_scan_required:
            return False
        now = timezone.now().time()
        return self.second_scan_start_time <= now <= self.end_time
    def update_qr_status(self):
        self.is_qr_active = self.is_active()
        self.save()

    def save(self, *args, **kwargs):
        if not self.session_token:
            self.session_token = generate_unique_token()
        if not self.qr_code:  # Ensure QR code is generated if not present
            self.qr_code = self.generate_qr_code()
        super().save(*args, **kwargs)

    def generate_qr_code(self):
        # logger.debug(f"Generating QR code for session: {self.id}")

        qr = qrcode.QRCode(version=1, box_size=10, border=5)
        data = f"session_id:{self.id}|session_token:{self.session_token}|course:{self.course_name}|date:{self.date}|time:{self.start_time}-{self.end_time}"
        # logger.debug(f"QR Code Data: {data}")

        qr.add_data(data)
        qr.make(fit=True)
        img = qr.make_image(fill_color="black", back_color="white")

        buffer = BytesIO()
        img.save(buffer, format='PNG')
        buffer.seek(0)  # Rewind buffer to start

        file_size = buffer.getbuffer().nbytes
        # logger.debug(f"Generated QR code file size: {file_size} bytes")

        file = InMemoryUploadedFile(
            buffer,
            None,
            f'session_{self.id}_qr.png',
            'image/png',
            file_size,
            None
        )
        return file

class Course(models.Model):
    name = models.CharField(max_length=255, verbose_name=_("Course Name"))
    description = models.TextField(null=True, blank=True, verbose_name=_("Course Description"))
    department = models.ForeignKey(Department, on_delete=models.CASCADE, related_name="courses", verbose_name=_("Department"))
    option = models.ForeignKey(Option, on_delete=models.SET_NULL, null=True, blank=True, related_name="courses", verbose_name=_("Option"))
    class_and_level = models.ForeignKey(ClassAndLevel, on_delete=models.SET_NULL, null=True, blank=True, related_name="courses", verbose_name=_("Class and Level"))

    def __str__(self):
        return self.name


    def save(self, *args, **kwargs):
        if not self.session_token:
            self.session_token = generate_unique_token()
        if not self.qr_code:
            self.qr_code = self.generate_qr_code()
        super().save(*args, **kwargs)

    def generate_qr_code(self):
        # logger.debug(f"Generating QR code for session: {self.id}")

        qr = qrcode.QRCode(version=1, box_size=10, border=5)
        data = f"session_id:{self.id}|session_token:{self.session_token}|course:{self.course_name}|date:{self.date}|time:{self.start_time}-{self.end_time}"
        # logger.debug(f"QR Code Data: {data}")

        qr.add_data(data)
        qr.make(fit=True)
        img = qr.make_image(fill_color="black", back_color="white")

        buffer = BytesIO()
        img.save(buffer, format='PNG')
        buffer.seek(0)  # Rewind buffer to start

        file_size = buffer.getbuffer().nbytes
        # logger.debug(f"Generated QR code file size: {file_size} bytes")

        file = InMemoryUploadedFile(
            buffer,
            None,
            f'session_{self.id}_qr.png',
            'image/png',
            file_size,
            None
        )
        return file

    def is_session_time(self):
        now = timezone.now()
        session_start = timezone.make_aware(datetime.datetime.combine(self.date, self.start_time))
        session_end = timezone.make_aware(datetime.datetime.combine(self.date, self.end_time))
        return session_start <= now <= session_end

    def is_active(self):
        return self.is_session_time()

    def update_qr_status(self):
        self.is_qr_active = self.is_active()
        self.save()
  
def generate_unique_token():
    return str(uuid.uuid4())

class Attendance(models.Model):
    STATUS_CHOICES = (
        ('Present', 'Present'),
        ('Absent', 'Absent'),
    )
    student = models.ForeignKey(CustomUser, on_delete=models.CASCADE)
    session = models.ForeignKey(ClassSession, on_delete=models.CASCADE)
    timestamp = models.DateTimeField(auto_now_add=True)
    status = models.CharField(
        max_length=20, 
        choices=STATUS_CHOICES,
        default='Present'
    )
    entry_time = models.DateTimeField(null=True, blank=True)
    exit_time = models.DateTimeField(null=True, blank=True)


class Announcement(models.Model):
    ANNOUNCEMENT_TYPE_CHOICES = (
        ('admin', 'Admin'),
        ('staff', 'Staff'),
    )

    title = models.CharField(max_length=255)
    message = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(get_user_model(), on_delete=models.CASCADE, related_name='created_announcements')
    announcement_type = models.CharField(max_length=10, choices=ANNOUNCEMENT_TYPE_CHOICES)
    is_pinned = models.BooleanField(default=False)  # New field to pin the announcement
    
    # Specific staff and students targeting
    department = models.ForeignKey('Department', null=True, blank=True, on_delete=models.SET_NULL)
    option = models.ForeignKey('Option', null=True, blank=True, on_delete=models.SET_NULL)
    class_and_level = models.ForeignKey('ClassAndLevel', null=True, blank=True, on_delete=models.SET_NULL)

    # Track which users have read the announcement
    read_by = models.ManyToManyField(get_user_model(), blank=True, related_name='read_announcements')

    def __str__(self):
        return self.title
    
    def is_expired(self):
        """Check if the announcement is older than 15 days and not pinned."""
        expiration_date = self.created_at + timedelta(days=15)
        return not self.is_pinned and timezone.now() > expiration_date
    
class LecturerLocation(models.Model):
    lecturer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    latitude = models.FloatField()
    longitude = models.FloatField()
    timestamp = models.DateTimeField(auto_now=True)

    class Meta:
        get_latest_by = 'timestamp'
