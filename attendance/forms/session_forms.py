from django import forms
from attendance.models import ClassAndLevel, ClassSession, CustomUser, Option, Department
from ..models import Course, Department, ClassAndLevel
from ..models import CustomUser as Student  # Use the correct name





class ClassSessionForm(forms.ModelForm):
    class Meta:
        model = ClassSession
        fields = ['course_name', 'lecturer', 'date', 'start_time', 'end_time', 'department', 'option', 'class_and_level']
        widgets = {
            'date': forms.DateInput(attrs={'type': 'date'}),
            'start_time': forms.TimeInput(attrs={'type': 'time'}),
            'end_time': forms.TimeInput(attrs={'type': 'time'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['option'].queryset = Option.objects.none()
        self.fields['class_and_level'].queryset = ClassAndLevel.objects.none()

        if 'department' in self.data:
            self._update_options(self.data.get('department'))

        if 'option' in self.data:
            self._update_class_and_levels(self.data.get('option'))

        elif self.instance.pk:
            if self.instance.department:
                self._update_options(self.instance.department.id)
            if self.instance.option:
                self._update_class_and_levels(self.instance.option.id)

        self.fields['lecturer'].queryset = CustomUser.objects.filter(role='staff')

    def _update_options(self, department_id):
        try:
            department_id = int(department_id)
            self.fields['option'].queryset = Option.objects.filter(department_id=department_id).order_by('name')
        except (ValueError, TypeError):
            pass

    def _update_class_and_levels(self, option_id):
        try:
            option_id = int(option_id)
            self.fields['class_and_level'].queryset = ClassAndLevel.objects.filter(option_id=option_id).order_by('name')
        except (ValueError, TypeError):
            pass

# Form for the Department Model
class DepartmentForm(forms.ModelForm):
    class Meta:
        model = Department
        fields = ['name']

# Form for the Option Model
class OptionForm(forms.ModelForm):
    class Meta:
        model = Option
        fields = ['name', 'department']

# Form for the ClassAndLevel Model
class ClassAndLevelForm(forms.ModelForm):
    class Meta:
        model = ClassAndLevel
        fields = ['name', 'option']  # Adjust fields as needed


class ReportFilterForm(forms.Form):
    start_date = forms.DateField(required=True, widget=forms.TextInput(attrs={'type': 'date'}))
    end_date = forms.DateField(required=True, widget=forms.TextInput(attrs={'type': 'date'}))
    course = forms.ModelChoiceField(queryset=Course.objects.all(), required=False)
    department = forms.ModelChoiceField(queryset=Department.objects.all(), required=False)
    student = forms.ModelChoiceField(queryset=Student.objects.all(), required=False)
    class_and_level = forms.ModelChoiceField(queryset=ClassAndLevel.objects.all(), required=False)
