from django import forms
from django.contrib.auth import get_user_model, authenticate
from django.contrib.auth.forms import UserCreationForm, PasswordChangeForm
from django.core.exceptions import ValidationError
from ..models import CustomUser, Department, Option, ClassAndLevel
from django.contrib.auth.password_validation import validate_password
from django.contrib.auth.forms import PasswordResetForm

class UserRegistrationForm(UserCreationForm):
    email = forms.EmailField(required=True)
    role = forms.ChoiceField(choices=get_user_model().ROLE_CHOICES)
    registration_number = forms.CharField(max_length=20, required=True)
    department = forms.ModelChoiceField(queryset=Department.objects.all(), required=False)
    option = forms.ModelChoiceField(queryset=Option.objects.none(), required=False)
    class_and_level = forms.ModelChoiceField(queryset=ClassAndLevel.objects.none(), required=False)
    registration_year = forms.CharField(max_length=4, required=True)

    class Meta:
        model = get_user_model()
        fields = ['username', 'email', 'password1', 'password2', 'role', 'registration_number', 'department', 'option', 'class_and_level', 'registration_year']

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

    def clean_password2(self):
        password1 = self.cleaned_data.get("password1")
        password2 = self.cleaned_data.get("password2")
        if password1 and password2 and password1 != password2:
            raise ValidationError("Passwords don't match")
        try:
            validate_password(password2, self.instance)
        except ValidationError as error:
            self.add_error('password2', error)
        return password2

    def clean_email(self):
        email = self.cleaned_data.get('email')
        if CustomUser.objects.filter(email=email).exists():
            raise forms.ValidationError("This email is already in use.")
        return email

    def clean_username(self):
        username = self.cleaned_data.get('username')
        if CustomUser.objects.filter(username=username).exists():
            raise forms.ValidationError("This username is already taken.")
        return username

    def clean_registration_number(self):
        registration_number = self.cleaned_data.get('registration_number')
        if CustomUser.objects.filter(registration_number=registration_number).exists():
            raise forms.ValidationError("This registration number is already in use.")
        return registration_number

class LoginForm(forms.Form):
    username = forms.CharField()
    password = forms.CharField(widget=forms.PasswordInput)

    def clean(self):
        username = self.cleaned_data.get('username')
        password = self.cleaned_data.get('password')
        user = authenticate(username=username, password=password)
        if not user:
            raise forms.ValidationError('Invalid username or password')
        return self.cleaned_data

class CustomPasswordResetForm(PasswordResetForm):
    email = forms.EmailField(
        max_length=254,
        widget=forms.EmailInput(attrs={'class': 'form-control', 'placeholder': 'Enter your email'}),
    )

    def clean_email(self):
        email = self.cleaned_data['email']
        if not CustomUser.objects.filter(email=email, is_active=True).exists():
            raise forms.ValidationError("There is no active user associated with this email address.")
        return email

class UserForm(forms.ModelForm):
    password = forms.CharField(widget=forms.PasswordInput(), required=False)

    class Meta:
        model = CustomUser
        fields = ['username', 'email', 'role', 'password', 'registration_number', 'department', 'option', 'class_and_level', 'registration_year']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['option'].queryset = Option.objects.none()
        self.fields['class_and_level'].queryset = ClassAndLevel.objects.none()

        if 'department' in self.data:
            try:
                department_id = int(self.data.get('department'))
                self.fields['option'].queryset = Option.objects.filter(department_id=department_id).order_by('name')
            except (ValueError, TypeError):
                pass

        if 'option' in self.data:
            try:
                option_id = int(self.data.get('option'))
                self.fields['class_and_level'].queryset = ClassAndLevel.objects.filter(option_id=option_id).order_by('name')
            except (ValueError, TypeError):
                pass

        elif self.instance.pk:
            self.fields['option'].queryset = self.instance.department.options.order_by('name') if self.instance.department else Option.objects.none()
            self.fields['class_and_level'].queryset = self.instance.option.class_and_levels.order_by('name') if self.instance.option else ClassAndLevel.objects.none()

    def save(self, commit=True):
        user = super().save(commit=False)
        if self.cleaned_data['password']:
            user.set_password(self.cleaned_data['password'])
        if commit:
            user.save()
        return user

class CustomUserCreationForm(UserCreationForm):
    class Meta(UserCreationForm.Meta):
        model = CustomUser
        fields = UserCreationForm.Meta.fields + ('email', 'role', 'registration_number', 'department', 'option', 'class_and_level', 'registration_year')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['option'].queryset = Option.objects.none()
        self.fields['class_and_level'].queryset = ClassAndLevel.objects.none()

        if 'department' in self.data:
            try:
                department_id = int(self.data.get('department'))
                self.fields['option'].queryset = Option.objects.filter(department_id=department_id).order_by('name')
            except (ValueError, TypeError):
                pass

        if 'option' in self.data:
            try:
                option_id = int(self.data.get('option'))
                self.fields['class_and_level'].queryset = ClassAndLevel.objects.filter(option_id=option_id).order_by('name')
            except (ValueError, TypeError):
                pass

class UserProfileForm(forms.ModelForm):
    class Meta:
        model = CustomUser
        fields = ['username', 'email', 'registration_number', 'department', 'option', 'class_and_level', 'registration_year']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['option'].queryset = Option.objects.none()
        self.fields['class_and_level'].queryset = ClassAndLevel.objects.none()

        if 'department' in self.data:
            try:
                department_id = int(self.data.get('department'))
                self.fields['option'].queryset = Option.objects.filter(department_id=department_id).order_by('name')
            except (ValueError, TypeError):
                pass

        if 'option' in self.data:
            try:
                option_id = int(self.data.get('option'))
                self.fields['class_and_level'].queryset = ClassAndLevel.objects.filter(option_id=option_id).order_by('name')
            except (ValueError, TypeError):
                pass

        elif self.instance.pk:
            self.fields['option'].queryset = self.instance.department.options.order_by('name') if self.instance.department else Option.objects.none()
            self.fields['class_and_level'].queryset = self.instance.option.class_and_levels.order_by('name') if self.instance.option else ClassAndLevel.objects.none()

class PasswordUpdateForm(PasswordChangeForm):
    old_password = forms.CharField(widget=forms.PasswordInput(), label="Old Password")
    new_password1 = forms.CharField(widget=forms.PasswordInput(), label="New Password")
    new_password2 = forms.CharField(widget=forms.PasswordInput(), label="Confirm New Password")
    
    class Meta:
        model = CustomUser
        fields = ['old_password', 'new_password1', 'new_password2']


class ReportFilterForm(forms.Form):
    start_date = forms.DateField(widget=forms.DateInput(attrs={'type': 'date'}))
    end_date = forms.DateField(widget=forms.DateInput(attrs={'type': 'date'}))

    # You can add more fields here based on your filtering needs
    # For example, to filter by department, class, or course

class ReportForm(forms.Form):
    start_date = forms.DateField(widget=forms.DateInput(attrs={'type': 'date'}))
    end_date = forms.DateField(widget=forms.DateInput(attrs={'type': 'date'}))
    department = forms.CharField(max_length=100, required=False)
    student = forms.CharField(max_length=100, required=False)
    # Add other filters like course, attendance status, etc., if needed



