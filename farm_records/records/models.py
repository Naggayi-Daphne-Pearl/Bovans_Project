from datetime import date, timedelta

from django.conf import settings
from django.db import models

from flocks.models import Batch


class DailyRecord(models.Model):
    batch = models.ForeignKey(Batch, on_delete=models.CASCADE, related_name='daily_records')
    date = models.DateField()
    eggs_collected = models.PositiveIntegerField()
    avg_egg_weight_g = models.DecimalField(max_digits=5, decimal_places=1)
    deaths = models.PositiveIntegerField(default=0)
    cracked = models.PositiveIntegerField(default=0)
    dirty = models.PositiveIntegerField(default=0)
    rejected = models.PositiveIntegerField(default=0, help_text='Soft-shelled, misshapen or otherwise not for sale')
    entered_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    entered_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ('batch', 'date')
        ordering = ['-date']

    @property
    def bad_eggs(self):
        return self.cracked + self.dirty + self.rejected

    @property
    def good_eggs(self):
        return self.eggs_collected - self.bad_eggs

    def lay_pct(self):
        live = self.batch.live_birds(before=self.date)
        return round(self.eggs_collected / live * 100, 1) if live else None


class WeeklyRecord(models.Model):
    batch = models.ForeignKey(Batch, on_delete=models.CASCADE, related_name='weekly_records')
    week_start = models.DateField(help_text='Monday of the week being recorded')
    avg_body_weight_g = models.PositiveIntegerField()
    birds_weighed = models.PositiveSmallIntegerField(null=True, blank=True)
    deaths = models.PositiveIntegerField(default=0)  # legacy: deaths are now recorded daily
    entered_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    entered_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ('batch', 'week_start')
        ordering = ['-week_start']


class FeedRecord(models.Model):
    """Feed given to a house on one day (kg). Separate from eggs so each can be saved on its own."""
    batch = models.ForeignKey(Batch, on_delete=models.CASCADE, related_name='feed_records')
    date = models.DateField()
    feed_kg = models.DecimalField(max_digits=6, decimal_places=1)
    entered_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    entered_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ('batch', 'date')
        ordering = ['-date']

    def grams_per_bird(self):
        live = self.batch.live_birds(before=self.date)
        return round(float(self.feed_kg) * 1000 / live) if live else None


class Note(models.Model):
    """A worker's report of a problem or a remark. client_id is made on the phone, so a retry never makes a duplicate."""
    CATEGORIES = [
        ('sick', 'Sick or dead birds'), ('water', 'Water problem'), ('feed', 'Feed problem'),
        ('power', 'Power or lights'), ('equipment', 'Cage or equipment'), ('eggs', 'Egg problem'),
        ('security', 'Thief or animals'), ('other', 'Something else'),
    ]
    batch = models.ForeignKey(Batch, null=True, blank=True, on_delete=models.CASCADE, related_name='notes',
                              help_text='Empty means the whole farm')
    category = models.CharField(max_length=20, choices=CATEGORIES)
    text = models.CharField(max_length=500, blank=True)
    urgent = models.BooleanField(default=False)
    client_id = models.CharField(max_length=64, unique=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name='notes')
    created_at = models.DateTimeField(auto_now_add=True)
    resolved_at = models.DateTimeField(null=True, blank=True)
    resolved_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                    related_name='resolved_notes')

    class Meta:
        ordering = ['-created_at']

    @property
    def resolved(self):
        return self.resolved_at is not None

    @property
    def where(self):
        return self.batch.short_name if self.batch_id else 'Whole farm'


class VaccineTask(models.Model):
    """One planned vaccination or treatment for one house. The supervisor makes the plan; workers mark items given."""
    KINDS = [('', 'Not sure'), ('live', 'Live'), ('inactivated', 'Inactivated (killed)'), ('treatment', 'Treatment')]
    ROUTES = [('', 'Not sure'), ('water', 'Drinking water'), ('spray', 'Spray'), ('eye', 'Eye drop'),
              ('wing', 'Wing web'), ('inject', 'Injection')]
    batch = models.ForeignKey(Batch, on_delete=models.CASCADE, related_name='vaccine_tasks')
    name = models.CharField(max_length=80)
    due_age_days = models.PositiveSmallIntegerField(help_text='Age of the birds in days when it is due')
    kind = models.CharField(max_length=20, choices=KINDS, blank=True)
    route = models.CharField(max_length=20, choices=ROUTES, blank=True)
    note = models.CharField(max_length=200, blank=True)

    class Meta:
        ordering = ['due_age_days', 'name']

    def due_date(self):
        return self.batch.arrival_date + timedelta(days=self.due_age_days - self.batch.age_at_arrival_days)

    def status(self, today=None):
        today = today or date.today()
        if hasattr(self, 'record') and self.record is not None:
            return 'given'
        d = self.due_date()
        if d < today:
            return 'overdue'
        if d <= today + timedelta(days=2):
            return 'due'
        return 'soon' if d <= today + timedelta(days=14) else 'later'


class VaccineRecord(models.Model):
    task = models.OneToOneField(VaccineTask, on_delete=models.CASCADE, related_name='record')
    given_date = models.DateField()
    expiry_date = models.DateField(null=True, blank=True)
    entered_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    entered_at = models.DateTimeField(auto_now_add=True)


class LightRecord(models.Model):
    """When the lights went on and off in a house on one day."""
    batch = models.ForeignKey(Batch, on_delete=models.CASCADE, related_name='light_records')
    date = models.DateField()
    on_time = models.TimeField()
    off_time = models.TimeField()
    entered_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    entered_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ('batch', 'date')
        ordering = ['-date']

    @property
    def minutes(self):
        return light_minutes(self.on_time, self.off_time)

    @property
    def hours_text(self):
        return hours_text(self.minutes)


def light_minutes(on, off):
    """Minutes of light between two clock times; off earlier than on means it ran past midnight."""
    return (((off.hour * 60 + off.minute) - (on.hour * 60 + on.minute)) % 1440)


def hours_text(m):
    h, mm = divmod(m, 60)
    return f'{h} h' + (f' {mm} min' if mm else '')
