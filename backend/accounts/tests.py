from django.contrib.auth import get_user_model
from django.test import TestCase


User = get_user_model()


class UserModelTests(TestCase):
    def test_email_is_normalized_and_password_is_hashed(self):
        user = User.objects.create_user(
            email="  STAFF@Example.COM ",
            password="a-strong-password-123",
            display_name="テスト社員",
        )

        self.assertEqual(user.email, "staff@example.com")
        self.assertTrue(user.check_password("a-strong-password-123"))
        self.assertNotEqual(user.password, "a-strong-password-123")
        self.assertFalse(user.is_active)

    def test_superuser_is_active_and_has_admin_permissions(self):
        user = User.objects.create_superuser(
            email="admin@example.com",
            password="another-strong-password-123",
            display_name="管理者",
        )

        self.assertTrue(user.is_active)
        self.assertTrue(user.is_staff)
        self.assertTrue(user.is_superuser)

    def test_email_is_the_login_identifier(self):
        self.assertEqual(User.USERNAME_FIELD, "email")
