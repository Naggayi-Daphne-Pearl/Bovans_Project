import csv
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand

from standards.models import BreedStandard, FeedPhase

# Days per the Bovans alternative-systems guide nutrition phases (1-28, 28-70, 70-112, lay).
PHASES = [('Starter', 0, 28), ('Grower', 29, 70), ('Developer', 71, 112), ('Layer', 113, None)]


def _d(v):
    return v if v != '' else None


class Command(BaseCommand):
    help = 'Load Bovans Brown cage targets and feed phases (idempotent).'

    def handle(self, *args, **opts):
        path = Path(settings.BASE_DIR) / 'standards_data' / 'bovans_brown_cage_targets.csv'
        n = 0
        with open(path) as f:
            for r in csv.DictReader(f):
                BreedStandard.objects.update_or_create(
                    breed='bovans_brown_cage', age_week=int(r['age_week']),
                    defaults=dict(
                        target_lay_pct=_d(r['target_lay_pct']),
                        target_egg_weight_g=_d(r['target_egg_weight_g']),
                        target_body_weight_g=int(float(r['target_body_weight_g'])) if r['target_body_weight_g'] else None,
                        livability_pct_cum=_d(r['livability_pct_cum']),
                        target_weekly_mortality_pct=_d(r['target_weekly_mortality_pct'])))
                n += 1
        for name, s, e in PHASES:
            FeedPhase.objects.update_or_create(name=name, defaults=dict(start_day=s, end_day=e))
        self.stdout.write(f'Loaded {n} weekly standards and {len(PHASES)} feed phases')
