from datetime import date, timedelta

from django.core.management import call_command
from django.test import TestCase

from flocks.models import Batch
from records.models import DailyRecord
from standards.models import BreedStandard


class StandardsSeedTests(TestCase):
    def setUp(self):
        call_command('load_standards', verbosity=0)

    def test_values_match_breed_guide_pdf(self):
        # Spot values read from Bovans_Brown_CS_cage_English_guide.pdf
        for week, lay, egg, bw, liv in [(18, 2.3, 42.6, 1576, 99.9), (50, 91.0, 63.9, 1949, 97.8),
                                        (100, 67.0, 66.6, 2005, 94.4)]:
            s = BreedStandard.objects.get(age_week=week)
            self.assertEqual((float(s.target_lay_pct), float(s.target_egg_weight_g),
                              s.target_body_weight_g, float(s.livability_pct_cum)), (lay, egg, bw, liv))
        self.assertEqual(BreedStandard.objects.get(age_week=10).target_body_weight_g, 909)  # mid of 886-932

    def test_age_week_phase_and_lay_pct(self):
        today = date.today()
        b = Batch.objects.create(name='B1', arrival_date=today - timedelta(days=350),
                                 age_at_arrival_days=0, placed_count=600)
        self.assertEqual(b.age_days(), 350)
        self.assertEqual(b.age_week(), 51)
        self.assertEqual(b.phase().name, 'Layer')
        self.assertEqual(float(b.standard().target_lay_pct), 90.6)
        DailyRecord.objects.create(batch=b, date=today - timedelta(days=1), eggs_collected=500,
                                   avg_egg_weight_g=63, deaths=10)
        d = DailyRecord.objects.create(batch=b, date=today, eggs_collected=530, avg_egg_weight_g=64)
        self.assertEqual(b.live_birds(), 590)
        self.assertEqual(d.lay_pct(), round(530 / 590 * 100, 1))
        self.assertEqual(b.label, 'B1 — Bovans Brown')
