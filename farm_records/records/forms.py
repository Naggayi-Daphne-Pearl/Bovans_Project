from datetime import date, timedelta

from django import forms
from django.conf import settings

from flocks.services import monday


class DailyForm(forms.Form):
    """Workers count in trays and loose eggs; the server computes the total."""
    date = forms.DateField()
    trays = forms.IntegerField(min_value=0, max_value=100, required=False)
    loose_eggs = forms.IntegerField(min_value=0, max_value=settings.TRAY_SIZE - 1, required=False)
    avg_egg_weight_g = forms.DecimalField(min_value=30, max_value=90, max_digits=5, decimal_places=1)
    deaths = forms.IntegerField(min_value=0, max_value=600, required=False)
    cracked = forms.IntegerField(min_value=0, max_value=10000, required=False)
    dirty = forms.IntegerField(min_value=0, max_value=10000, required=False)
    rejected = forms.IntegerField(min_value=0, max_value=10000, required=False)

    def clean(self):
        c = super().clean()
        if c.get('trays') is None and c.get('loose_eggs') is None:
            raise forms.ValidationError('Enter trays or loose eggs (type 0 if none).')
        if 'trays' in c or 'loose_eggs' in c:
            c['eggs_collected'] = (c.get('trays') or 0) * settings.TRAY_SIZE + (c.get('loose_eggs') or 0)
        c['deaths'] = c.get('deaths') or 0  # blank means none died
        for k in ('cracked', 'dirty', 'rejected'):
            c[k] = c.get(k) or 0
        if 'eggs_collected' in c and c['cracked'] + c['dirty'] + c['rejected'] > c['eggs_collected']:
            raise forms.ValidationError('Cracked, dirty and rejected eggs add up to more than the total eggs. Check the numbers.')
        return c

    def clean_date(self):
        d = self.cleaned_data['date']
        if d > date.today():
            raise forms.ValidationError('That date is in the future.')
        return d


class WeeklyForm(forms.Form):
    week_start = forms.DateField()
    avg_body_weight_g = forms.IntegerField(min_value=30, max_value=4000)
    birds_weighed = forms.IntegerField(min_value=1, max_value=200, required=False)

    def clean_week_start(self):
        return monday(self.cleaned_data['week_start'])


def allowed_days(user_is_worker):
    today = date.today()
    return [today - timedelta(days=i) for i in range(settings.WORKER_BACKFILL_DAYS + 1)] if user_is_worker else None


class HouseForm(forms.ModelForm):
    """What a supervisor or owner can set for a house."""
    class Meta:
        from flocks.models import Batch
        model = Batch
        fields = ['house', 'house_number', 'weigh_sample', 'track_feed', 'track_weights', 'track_vaccines', 'track_lights', 'track_egg_grades', 'lights_on_plan', 'lights_off_plan',
                  'placed_count', 'hatch_date', 'transfer_date', 'depletion_date', 'origin']
        labels = {'house': 'House name', 'house_number': 'House number', 'weigh_sample': 'Birds to weigh each week',
                  'track_feed': 'Workers record daily feed', 'track_weights': 'Workers do the weekly weigh-in', 'track_vaccines': 'Workers record vaccinations', 'track_lights': 'Workers record the lights', 'track_egg_grades': 'Workers count cracked and dirty eggs',
                  'lights_on_plan': 'Lights on at', 'lights_off_plan': 'Lights off at',
                  'placed_count': 'Number of birds placed', 'hatch_date': 'Hatch date',
                  'transfer_date': 'Transfer date', 'depletion_date': 'Depletion date', 'origin': 'Where the birds came from'}
        widgets = {k: forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d')
                   for k in ('hatch_date', 'transfer_date', 'depletion_date')}
        widgets.update({k: forms.TimeInput(attrs={'type': 'time'}, format='%H:%M') for k in ('lights_on_plan', 'lights_off_plan')})

    def clean_weigh_sample(self):
        v = self.cleaned_data['weigh_sample']
        if not 1 <= v <= 100:
            raise forms.ValidationError('Choose a number from 1 to 100.')
        return v

    def clean(self):
        c = super().clean()
        on, off = c.get('lights_on_plan'), c.get('lights_off_plan')
        if bool(on) != bool(off):
            self.add_error('lights_off_plan', 'Set both the on time and the off time, or leave both empty.')
        elif on and on == off:
            self.add_error('lights_off_plan', 'The on and off times must be different.')
        return c

    def clean_placed_count(self):
        v = self.cleaned_data['placed_count']
        if not 1 <= v <= 100000:
            raise forms.ValidationError('Enter the number of birds placed.')
        return v



class FeedForm(forms.Form):
    date = forms.DateField()
    feed_kg = forms.DecimalField(min_value=0.1, max_value=1000, decimal_places=1, max_digits=6,
                                 error_messages={'required': 'Enter how many kg of feed you gave.',
                                                 'min_value': 'Enter how many kg of feed you gave.'})

    def clean_date(self):
        from datetime import date as _d
        d = self.cleaned_data['date']
        if d > _d.today():
            raise forms.ValidationError('That date is in the future.')
        return d


class NoteForm(forms.Form):
    client_id = forms.CharField(max_length=64)
    batch = forms.ModelChoiceField(queryset=None, required=False, empty_label='Whole farm')
    category = forms.ChoiceField(choices=[], error_messages={'required': 'Choose what the problem is.',
                                                              'invalid_choice': 'Choose what the problem is.'})
    text = forms.CharField(max_length=500, required=False)
    urgent = forms.BooleanField(required=False)

    def __init__(self, *a, batches=None, **kw):
        super().__init__(*a, **kw)
        from .models import Note
        self.fields['batch'].queryset = batches
        self.fields['category'].choices = Note.CATEGORIES

    def clean(self):
        c = super().clean()
        if c.get('category') == 'other' and not (c.get('text') or '').strip():
            self.add_error('text', 'Write a few words about the problem.')
        return c


class VaccineGivenForm(forms.Form):
    given_date = forms.DateField(error_messages={'required': 'Choose the day it was given.'})
    expiry_date = forms.DateField(required=False)

    def clean(self):
        c = super().clean()
        from datetime import date as _d
        g, e = c.get('given_date'), c.get('expiry_date')
        if g and g > _d.today():
            self.add_error('given_date', 'That date is in the future.')
        if g and e and e < g:
            self.add_error('expiry_date', 'This vaccine is past its expiry date. Do not use it. Tell your supervisor.')
        return c


class VaccineTaskForm(forms.Form):
    name = forms.CharField(max_length=80, error_messages={'required': 'Write the name of the vaccine or treatment.'})
    due_age_days = forms.IntegerField(min_value=0, max_value=800, error_messages={
        'required': 'Enter the age in days when it is due.', 'invalid': 'Enter the age in days when it is due.'})
    kind = forms.ChoiceField(choices=[], required=False)
    route = forms.ChoiceField(choices=[], required=False)
    note = forms.CharField(max_length=200, required=False)

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        from .models import VaccineTask
        self.fields['kind'].choices = VaccineTask.KINDS
        self.fields['route'].choices = VaccineTask.ROUTES


class LightForm(forms.Form):
    date = forms.DateField()
    on_time = forms.TimeField(error_messages={'required': 'Enter when the lights went on.', 'invalid': 'Enter when the lights went on.'})
    off_time = forms.TimeField(error_messages={'required': 'Enter when the lights went off.', 'invalid': 'Enter when the lights went off.'})

    def clean_date(self):
        from datetime import date as _d
        d = self.cleaned_data['date']
        if d > _d.today():
            raise forms.ValidationError('That date is in the future.')
        return d

    def clean(self):
        c = super().clean()
        if c.get('on_time') and c.get('off_time') and c['on_time'] == c['off_time']:
            self.add_error('off_time', 'The lights cannot go on and off at the same time.')
        return c
