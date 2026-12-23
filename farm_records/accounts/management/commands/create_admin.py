import os
from getpass import getpass

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from accounts.credentials import secret_error


class Command(BaseCommand):
    help = ('Create the super admin, who creates the owners at /admin/. Reads --email, or BOOTSTRAP_ADMIN_EMAIL and '
            'BOOTSTRAP_ADMIN_PASSWORD. Safe on every deploy: does nothing if the account exists or no email is given.')

    def add_arguments(self, p):
        p.add_argument('--email')

    def handle(self, *a, **o):
        User = get_user_model()
        email = (o['email'] or os.environ.get('BOOTSTRAP_ADMIN_EMAIL') or '').strip().lower()
        if not email:
            self.stdout.write('No admin email given: skipped.')
            return
        if User.objects.filter(username=email).exists():
            self.stdout.write('The admin account already exists: skipped.')
            return
        password = os.environ.get('BOOTSTRAP_ADMIN_PASSWORD')
        if password is None:
            password = getpass('Password for the super admin: ')
            if password != getpass('Password again: '):
                raise CommandError('The two do not match.')
        problem = secret_error(password, password=True, user=User(username=email, email=email))
        if problem:
            raise CommandError(f'Choose a stronger password. {problem}')
        User.objects.create_superuser(username=email, email=email, password=password)
        self.stdout.write(f'Super admin created: {email}.')
