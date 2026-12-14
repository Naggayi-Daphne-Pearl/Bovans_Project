from datetime import date

from django.core.management.base import BaseCommand, CommandError

from flocks.models import Batch


class Command(BaseCommand):
    help = 'Create the farm\'s houses (batches) once, so a new deployment is not empty. Does nothing if houses exist.'

    def add_arguments(self, p):
        p.add_argument('--count', type=int, default=5)
        p.add_argument('--placed', type=int, default=600)
        p.add_argument('--arrival', required=True, help='Date the birds arrived, YYYY-MM-DD (sets their age and targets)')

    def handle(self, *a, **o):
        try:
            arrival = date.fromisoformat(o['arrival'])
        except ValueError:
            raise CommandError('--arrival must look like 2026-04-08')
        if Batch.objects.exists():
            self.stdout.write('Houses already exist: skipped.')
            return
        for i in range(1, o['count'] + 1):
            Batch.objects.create(name=f'House {i}', house=f'House {i}', house_number=i, arrival_date=arrival, placed_count=o['placed'])
        self.stdout.write(f"Created {o['count']} houses of {o['placed']} birds.")
