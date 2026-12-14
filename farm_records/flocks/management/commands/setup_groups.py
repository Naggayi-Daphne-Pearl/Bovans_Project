from django.contrib.auth.models import Group
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = 'Create the Worker, Supervisor and Owner groups (idempotent; safe on every deploy).'

    def handle(self, *args, **opts):
        for name in ('Worker', 'Supervisor', 'Owner'):
            _, created = Group.objects.get_or_create(name=name)
            self.stdout.write(f'{name}: {"created" if created else "exists"}')
