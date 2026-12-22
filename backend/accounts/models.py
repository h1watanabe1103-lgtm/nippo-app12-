from django.contrib.auth.base_user import BaseUserManager
from django.contrib.auth.models import AbstractUser
from django.db import models


class UserManager(BaseUserManager):
    """メールアドレスをログインIDとして使うユーザーマネージャー。"""

    use_in_migrations = True

    def create_user(self, email, password=None, **extra_fields):
        if not email:
            raise ValueError("メールアドレスを入力してください。")

        normalized_email = email.strip().lower()
        user = self.model(email=normalized_email, **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, email, password=None, **extra_fields):
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        extra_fields.setdefault("is_active", True)

        if extra_fields.get("is_staff") is not True:
            raise ValueError("管理者はis_staff=Trueである必要があります。")
        if extra_fields.get("is_superuser") is not True:
            raise ValueError("管理者はis_superuser=Trueである必要があります。")

        return self.create_user(email, password, **extra_fields)


class User(AbstractUser):
    """メールアドレスでログインするアカウント。"""

    username = None
    email = models.EmailField("メールアドレス", unique=True)
    display_name = models.CharField("氏名", max_length=50)
    is_active = models.BooleanField(
        "有効",
        default=False,
        help_text="メールアドレス確認が完了するまでは無効にします。",
    )

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["display_name"]

    objects = UserManager()

    def __str__(self):
        return self.email
