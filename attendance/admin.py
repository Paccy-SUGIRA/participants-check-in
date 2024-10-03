from django.contrib import admin
from .models import Department, Option, CustomUser, ClassSession, Attendance, ClassAndLevel

@admin.register(CustomUser)
class CustomUserAdmin(admin.ModelAdmin):
    list_display = ['username', 'email', 'first_name', 'last_name', 'is_staff', 'department', 'option', 'class_and_level']
    search_fields = ['username', 'email', 'first_name', 'last_name']
    list_filter = ['department', 'option', 'class_and_level', 'is_staff']

@admin.register(ClassSession)
class ClassSessionAdmin(admin.ModelAdmin):
    list_display = ['course_name', 'lecturer', 'date', 'start_time', 'end_time', 'department', 'option', 'class_and_level']
    search_fields = ['lecturer__username', 'course_name']
    list_filter = ['department', 'option', 'class_and_level', 'date']

@admin.register(Attendance)
class AttendanceAdmin(admin.ModelAdmin):
    list_display = ['student', 'session', 'timestamp', 'status']
    search_fields = ['student__username', 'session__lecturer__username', 'session__course_name']
    list_filter = ['status', 'session__date', 'session__department', 'session__option', 'session__class_and_level']

@admin.register(Department)
class DepartmentAdmin(admin.ModelAdmin):
    list_display = ['name']
    search_fields = ['name']

@admin.register(Option)
class OptionAdmin(admin.ModelAdmin):
    list_display = ['name', 'department']
    search_fields = ['name', 'department__name']
    list_filter = ['department']

@admin.register(ClassAndLevel)
class ClassAndLevelAdmin(admin.ModelAdmin):
    list_display = ['name', 'option']
    search_fields = ['name', 'option__name', 'option__department__name']
    list_filter = ['option__department', 'option']

