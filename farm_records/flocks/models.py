from datetime import date

from django.conf import settings
from django.db import models
from django.db.models import Sum

from standards.models import BreedStandard, FeedPhase


class Batch(models.Model):
    name = models.CharField(max_length=60, unique=True)
    house = models.CharField(max_length=60, blank=True, help_text='Name shown to workers, e.g. House 1')
    house_number = models.PositiveSmallIntegerField(null=True, blank=True, help_text='Number in the badge on Today')
    weigh_sample = models.PositiveSmallIntegerField(default=10, help_text='Birds a worker weighs for the weekly average')
    track_feed = models.BooleanField(default=True, help_text='Workers record daily feed for this house')
    track_vaccines = models.BooleanField(default=True, help_text='Workers record vaccinations for this house')
    track_lights = models.BooleanField(default=True, help_text='Workers record lights on and off for this house')
    lights_on_plan = models.TimeField(null=True, blank=True, help_text='Planned lights-on time')
    lights_off_plan = models.TimeField(null=True, blank=True, help_text='Planned lights-off time')
    track_egg_grades = models.BooleanField(default=True, help_text='Workers count cracked, dirty and rejected eggs for this house')
    track_weights = models.BooleanField(default=True, help_text='Workers do the weekly bird weigh-in for this house')
    hatch_date = models.DateField(null=True, blank=True)
    transfer_date = models.DateField(null=True, blank=True, help_text='Date the birds moved into the laying house')
    depletion_date = models.DateField(null=True, blank=True, help_text='Date the flock was sold or removed')
    origin = models.CharField(max_length=120, blank=True, help_text='Where the birds came from (hatchery or rearing farm)')
    breed = models.CharField(max_length=40, default='bovans_brown_cage')
    arrival_date = models.DateField()
    age_at_arrival_days = models.PositiveSmallIntegerField(
        default=0, help_text='0 for day-old chicks; e.g. 119 for 17-week pullets')
    placed_count = models.PositiveIntegerField()
    active = models.BooleanField(default=True)
    workers = models.ManyToManyField(settings.AUTH_USER_MODEL, blank=True, related_name='assigned_batches')

    class Meta:
        ordering = ['name']
        verbose_name_plural = 'batches'

    def __str__(self):
        return self.name

    def age_days(self, on=None):
        on = on or date.today()
        return (on - self.arrival_date).days + self.age_at_arrival_days

    def age_week(self, on=None):
        """Breed-table week: days 0-6 are week 1, matching the guide's 'age in weeks'."""
        return self.age_days(on) // 7 + 1

    def phase(self, on=None):
        d = self.age_days(on)
        for p in FeedPhase.objects.all():
            if d >= p.start_day and (p.end_day is None or d <= p.end_day):
                return p
        return None

    def standard(self, on=None):
        return BreedStandard.objects.filter(breed=self.breed, age_week=self.age_week(on)).first()

    BREED_LABELS = {'bovans_brown_cage': 'Bovans Brown'}

    @property
    def short_name(self):
        return self.house or self.name

    @property
    def breed_label(self):
        return self.BREED_LABELS.get(self.breed, self.breed)

    @property
    def label(self):
        """Tally-sheet name: 'House 1 — Bovans Brown'."""
        return f"{self.house or self.name} — {self.BREED_LABELS.get(self.breed, self.breed)}"

    def deaths_total(self, before=None):
        """Birds that died (recorded daily). `before` excludes that day and later."""
        qs = self.daily_records.all()
        if before:
            qs = qs.filter(date__lt=before)
        return qs.aggregate(t=Sum('deaths'))['t'] or 0

    def live_birds(self, before=None):
        return self.placed_count - self.deaths_total(before=before)
