import os

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management.base import BaseCommand, CommandError

from accounts.credentials import secret_error
from accounts.phone import normalize_phone


class Command(BaseCommand):
    help = ('Create the owner account so a new deployment has someone who can log in and add the team. '
            'Reads --phone/--password/--name, or BOOTSTRAP_OWNER_PHONE / BOOTSTRAP_OWNER_PASSWORD / BOOTSTRAP_OWNER_NAME. '
            'Safe on every deploy: does nothing if an owner exists or no phone is given.')

    def add_arguments(self, p):
        p.add_argument('--phone'); p.add_argument('--password'); p.add_argument('--name')

    def handle(self, *a, **o):
        User = get_user_model()
        phone = o['phone'] or os.environ.get('BOOTSTRAP_OWNER_PHONE')
        password = o['password'] or os.environ.get('BOOTSTRAP_OWNER_PASSWORD') or ''
        name = o['name'] or os.environ.get('BOOTSTRAP_OWNER_NAME') or 'Owner'
        if not phone:
            self.stdout.write('No owner phone given: skipped.')
            return
        if User.objects.filter(groups__name='Owner').exists():
            self.stdout.write('An owner already exists: skipped.')
            return
        number = normalize_phone(phone)
        if not number:
            raise CommandError(f'"{phone}" is not a valid phone number.')
        problem = secret_error(password, password=True, user=User(username=number, first_name=name))
        if problem:
            raise CommandError(f'Set BOOTSTRAP_OWNER_PASSWORD (or --password) to a strong password. {problem}')
        if User.objects.filter(username=number).exists():
            raise CommandError(f'{phone} is already used by another account.')
        u = User(username=number, first_name=name)
        u.set_password(password)
        u.save()
        u.groups.add(Group.objects.get_or_create(name='Owner')[0])
        self.stdout.write(f'Owner created: {name}, {phone}.')
