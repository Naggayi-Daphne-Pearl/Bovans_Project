from django.contrib.auth.models import User


class Owner(User):
    """The same accounts as User, so the admin site can list and create owners on their own screen."""

    class Meta:
        proxy = True
        verbose_name = 'owner'
