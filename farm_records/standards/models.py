from django.db import models


class BreedStandard(models.Model):
    """Weekly Bovans Brown (cage) targets, loaded from the breed guide. Never typed per batch."""
    breed = models.CharField(max_length=40, default='bovans_brown_cage')
    age_week = models.PositiveSmallIntegerField()
    target_lay_pct = models.DecimalField(max_digits=5, decimal_places=1, null=True, blank=True)
    target_egg_weight_g = models.DecimalField(max_digits=5, decimal_places=1, null=True, blank=True)
    target_body_weight_g = models.PositiveIntegerField(null=True, blank=True)
    livability_pct_cum = models.DecimalField(max_digits=4, decimal_places=1, null=True, blank=True)
    # Derived from the cumulative livability column (guide has no weekly mortality figure).
    target_weekly_mortality_pct = models.DecimalField(max_digits=5, decimal_places=3, null=True, blank=True)

    class Meta:
        unique_together = ('breed', 'age_week')
        ordering = ['breed', 'age_week']

    def __str__(self):
        return f'{self.breed} week {self.age_week}'


class FeedPhase(models.Model):
    """Feed phase by bird age in days (from the Bovans guides; confirm against the farm's feed supplier)."""
    name = models.CharField(max_length=40)
    start_day = models.PositiveSmallIntegerField()
    end_day = models.PositiveSmallIntegerField(null=True, blank=True, help_text='Blank = open ended')

    class Meta:
        ordering = ['start_day']

    def __str__(self):
        return self.name
