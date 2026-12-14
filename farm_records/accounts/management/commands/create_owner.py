import os

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management.base import BaseCommand, CommandError

from accounts.phone import normalize_phone


class Command(BaseCommand):
    help = ('Create the owner account so a new deployment has someone who can log in and add the team. '
            'Reads --phone/--pin/--name, or BOOTSTRAP_OWNER_PHONE / BOOTSTRAP_OWNER_PIN / BOOTSTRAP_OWNER_NAME. '
            'Safe on every deploy: does nothing if an owner exists or no phone is given.')

    def add_arguments(self, p):
        p.add_argument('--phone'); p.add_argument('--pin'); p.add_argument('--name')

    def handle(self, *a, **o):
        User = get_user_model()
        phone = o['phone'] or os.environ.get('BOOTSTRAP_OWNER_PHONE')
        pin = o['pin'] or os.environ.get('BOOTSTRAP_OWNER_PIN')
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
        if not pin or not pin.isdigit() or len(pin) != 4:
            raise CommandError('The PIN must be exactly 4 numbers.')
        if User.objects.filter(username=number).exists():
            raise CommandError(f'{phone} is already used by another account.')
        u = User(username=number, first_name=name)
        u.set_password(pin)
        u.save()
        u.groups.add(Group.objects.get_or_create(name='Owner')[0])
        self.stdout.write(f'Owner created: {name}, {phone}.')
