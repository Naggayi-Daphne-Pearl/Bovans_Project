from django.contrib import admin
from .models import Batch


@admin.register(Batch)
class BatchAdmin(admin.ModelAdmin):
    list_display = ['name', 'house', 'house_number', 'weigh_sample', 'arrival_date', 'placed_count', 'age_weeks', 'phase_name',
                    'target_lay', 'target_egg_weight', 'target_body_weight', 'live']

    def age_weeks(self, o): return f'{o.age_days()} d / wk {o.age_week()}'
    def phase_name(self, o): return o.phase()
    def target_lay(self, o): return o.standard() and o.standard().target_lay_pct
    def target_egg_weight(self, o): return o.standard() and o.standard().target_egg_weight_g
    def target_body_weight(self, o): return o.standard() and o.standard().target_body_weight_g
    def live(self, o): return o.live_birds()
