from django.test import TestCase

# Create your tests here.
from django.test import TestCase
from django.urls import reverse
from django.core import mail
from django.contrib.auth import get_user_model

User = get_user_model()

class PasswordResetTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='testuser', email='test@example.com', password='oldpassword')

    def test_password_reset(self):
        response = self.client.post(reverse('password_reset'), {'email': 'test@example.com'})
        self.assertEqual(response.status_code, 302)  # Should redirect after POST
        self.assertEqual(len(mail.outbox), 1)  # Check that one message has been sent
        self.assertEqual(mail.outbox[0].subject, 'Password reset on testserver')  # Verify the subject of the mail
