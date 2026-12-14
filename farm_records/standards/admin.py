from django.contrib import admin
from .models import BreedStandard, FeedPhase

admin.site.register(BreedStandard, list_display=['breed', 'age_week', 'target_lay_pct', 'target_egg_weight_g',
                                                'target_body_weight_g', 'target_weekly_mortality_pct'])
admin.site.register(FeedPhase)
