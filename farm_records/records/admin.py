from django.contrib import admin
from .models import DailyRecord, WeeklyRecord


@admin.register(DailyRecord)
class DailyAdmin(admin.ModelAdmin):
    list_display = ['batch', 'date', 'eggs_collected', 'avg_egg_weight_g', 'lay']
    def lay(self, o): return f'{o.lay_pct()}%'


admin.site.register(WeeklyRecord, list_display=['batch', 'week_start', 'avg_body_weight_g', 'deaths'])
