from django import forms
from ..models import Announcement

class AnnouncementForm(forms.ModelForm):
    class Meta:
        model = Announcement
        fields = ['title', 'message', 'department', 'option', 'class_and_level', 'is_pinned']

    def __init__(self, *args, **kwargs):
        user = kwargs.pop('user', None)
        super(AnnouncementForm, self).__init__(*args, **kwargs)
        
        if user and user.role == 'admin':
            # Admin can leave department/option/class_and_level empty
            self.fields['department'].required = False
            self.fields['option'].required = False
            self.fields['class_and_level'].required = False
        else:
            # Staff must select these fields
            self.fields['department'].required = True
            self.fields['option'].required = True
            self.fields['class_and_level'].required = True

