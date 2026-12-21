from getpass import getpass

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.management.base import BaseCommand, CommandError

from accounts.credentials import needs_password, secret_error
from accounts.phone import normalize_phone


class Command(BaseCommand):
    help = ('Set a new password (or a worker\'s PIN) for someone who forgot it, for example the owner. '
            'Also lifts the wrong-tries lockout.')

    def add_arguments(self, p):
        p.add_argument('phone')
        p.add_argument('--password', help='Leave out to be asked, which keeps it out of the shell history')

    def handle(self, *a, **o):
        number = normalize_phone(o['phone'])
        user = get_user_model().objects.filter(username=number).first() if number else None
        if user is None:
            raise CommandError(f'No account uses {o["phone"]}.')
        password = needs_password(user)
        word = 'password' if password else 'PIN'
        secret = o['password']
        if secret is None:
            secret = getpass(f'New {word}: ')
            if secret != getpass(f'New {word} again: '):
                raise CommandError('The two do not match.')
        problem = secret_error(secret, password=password, user=user)
        if problem:
            raise CommandError(problem)
        user.set_password(secret)
        user.save(update_fields=['password'])
        cache.delete(f'login-fail:{number}')
        self.stdout.write(f'New {word} set for {user.first_name or o["phone"]}.')
