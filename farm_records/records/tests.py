from datetime import date, timedelta

from django.contrib.auth.models import Group, User
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from flocks.models import Batch
from flocks.services import monday
from records.models import DailyRecord, FeedRecord, Note, WeeklyRecord

AJAX = {'HTTP_X_REQUESTED_WITH': 'fetch'}


class Base(TestCase):
    def setUp(self):
        call_command('load_standards', verbosity=0)
        call_command('setup_groups', verbosity=0)
        arr = date.today() - timedelta(days=350)
        self.b1 = Batch.objects.create(name='B1', arrival_date=arr, placed_count=600)
        self.b2 = Batch.objects.create(name='B2', arrival_date=arr, placed_count=600)
        self.worker = User.objects.create_user('w', password='pw')
        self.worker.groups.add(Group.objects.get(name='Worker'))
        self.b1.workers.add(self.worker)
        self.sup = User.objects.create_user('s', password='pw')
        self.sup.groups.add(Group.objects.get(name='Supervisor'))

    def daily(self, batch, **kw):
        data = {'date': date.today().isoformat(), 'trays': 18, 'loose_eggs': 3, 'avg_egg_weight_g': '64.0'}
        data.update(kw)
        return self.client.post(reverse('daily', args=[batch.pk]), data, **AJAX)


class WorkerTests(Base):
    def setUp(self):
        super().setUp()
        self.client.login(username='w', password='pw')

    def test_login_required(self):
        self.client.logout()
        self.assertEqual(self.client.get('/').status_code, 302)

    def test_today_shows_only_assigned_batches_and_no_targets(self):
        r = self.client.get('/', follow=True)
        self.assertContains(r, 'B1')
        self.assertNotContains(r, 'B2')
        self.assertNotContains(r, 'target')

    def test_other_batch_forbidden(self):
        self.assertEqual(self.client.get(reverse('daily', args=[self.b2.pk])).status_code, 403)
        self.assertEqual(self.daily(self.b2).status_code, 403)

    def test_charts_forbidden(self):
        self.assertEqual(self.client.get(reverse('batch', args=[self.b1.pk])).status_code, 403)

    def test_trays_and_loose_eggs_total(self):
        r = self.daily(self.b1)
        self.assertEqual(r.json()['ok'], True)
        self.assertEqual(DailyRecord.objects.get().eggs_collected, 18 * 30 + 3)

    def test_retry_is_idempotent(self):
        self.daily(self.b1)
        self.daily(self.b1)  # queued retry of the same entry
        self.assertEqual(DailyRecord.objects.count(), 1)

    def test_same_day_edit_allowed_for_own_record(self):
        self.daily(self.b1)
        r = self.daily(self.b1, trays=19)
        self.assertTrue(r.json()['ok'])
        self.assertEqual(DailyRecord.objects.get().eggs_collected, 573)

    def test_cannot_backdate_beyond_yesterday(self):
        r = self.daily(self.b1, date=(date.today() - timedelta(days=3)).isoformat())
        self.assertEqual(r.status_code, 400)
        self.assertIn('today or yesterday', r.json()['error'])

    def test_cannot_overwrite_someone_elses_record(self):
        DailyRecord.objects.create(batch=self.b1, date=date.today(), eggs_collected=500,
                                   avg_egg_weight_g=63, entered_by=self.sup)
        r = self.daily(self.b1)
        self.assertEqual(r.status_code, 400)
        self.assertEqual(DailyRecord.objects.get().eggs_collected, 500)

    def test_future_date_rejected(self):
        self.assertEqual(self.daily(self.b1, date=(date.today() + timedelta(days=1)).isoformat()).status_code, 400)

    def test_weekly_entry(self):
        r = self.client.post(reverse('weekly', args=[self.b1.pk]), {
            'week_start': date.today().isoformat(), 'avg_body_weight_g': 1950}, **AJAX)
        self.assertTrue(r.json()['ok'])
        self.assertEqual(WeeklyRecord.objects.get().avg_body_weight_g, 1950)

    def test_recent_lists_own_entries_and_locks_past_days(self):
        self.daily(self.b1)
        DailyRecord.objects.create(batch=self.b1, date=date.today() - timedelta(days=2), eggs_collected=500,
                                   avg_egg_weight_g=63, entered_by=self.worker)
        r = self.client.get('/worker/entries/')
        self.assertContains(r, '<b>543</b>')
        self.assertContains(r, 'Past days are locked')
        # a day two days ago may fall in last week's page, so open it directly
        r = self.client.get('/worker/entries/?day=' + (date.today() - timedelta(days=2)).isoformat())
        self.assertContains(r, '<b>500</b>')
        self.assertContains(r, 'Locked')

    def test_recent_shows_missing_pages_weeks_and_calendar(self):
        self.daily(self.b1)
        r = self.client.get('/worker/entries/')
        self.assertContains(r, 'Missing')            # b2 has no entry today / past days
        self.assertContains(r, 'Earlier')
        for url in ('/worker/entries/?week=1', '/worker/entries/?week=9999', '/worker/entries/?week=abc', '/worker/entries/?view=calendar',
                    '/worker/entries/?view=calendar&month=2020-01', '/worker/entries/?view=calendar&month=zzz',
                    '/worker/entries/?day=nonsense', '/worker/entries/?day=2099-01-01'):
            self.assertEqual(self.client.get(url).status_code, 200, url)
        r = self.client.get('/worker/entries/?view=calendar')
        self.assertContains(r, 'days complete')
        self.assertContains(r, 'class="cal"')
        for bad in ('target', 'Lay rate', 'chart', 'cdn'):
            self.assertNotContains(r, bad)

    def test_supervisor_sets_house_name_number_and_sample(self):
        sup = User.objects.create_user('sup', password='x'); sup.groups.add(Group.objects.get_or_create(name='Supervisor')[0])
        self.assertEqual(self.client.get('/houses/').status_code, 403)          # worker blocked
        self.client.force_login(sup)
        self.assertContains(self.client.get('/houses/'), 'Birds to weigh each week')
        p = str(self.b1.pk)
        def house_post(b, **kw):
            d = {'house': b.house, 'house_number': 2, 'weigh_sample': 10, 'track_feed': 'on', 'track_weights': 'on', 'track_vaccines': 'on', 'track_lights': 'on', 'track_egg_grades': 'on', 'lights_on_plan': '', 'lights_off_plan': '',
                 'placed_count': 600, 'hatch_date': '', 'transfer_date': '', 'depletion_date': '', 'origin': ''}
            d.update(kw)
            return {f'{b.pk}-{k}': v for k, v in d.items()}
        data = house_post(self.b1, house='Layer House A', house_number=7, weigh_sample=15, origin='Kampala Hatchery', hatch_date='2026-01-05')
        data.update(house_post(self.b2, house='House 2'))
        r = self.client.post('/houses/', data)
        self.assertEqual(r.status_code, 302)
        self.b1.refresh_from_db(); self.assertEqual((self.b1.house, self.b1.house_number, self.b1.weigh_sample), ('Layer House A', 7, 15))
        self.client.force_login(self.worker)
        r = self.client.get('/', follow=True); self.assertContains(r, 'Layer House A'); self.assertContains(r, 'weigh 15 birds')
        self.assertContains(self.client.get(f'/batch/{self.b1.pk}/weekly/'), '0</span> of 15')
        bad = self.client.post('/houses/', {}); self.assertEqual(bad.status_code, 403)

    def test_supervisor_switches_tasks_off_per_house(self):
        sup = User.objects.create_user('sup3', password='x'); sup.groups.add(Group.objects.get_or_create(name='Supervisor')[0])
        self.b2.workers.add(self.worker)
        self.client.force_login(sup)
        d = {f'{b.pk}-{k}': v for b in (self.b1, self.b2) for k, v in
             {'house': b.name, 'house_number': 1, 'weigh_sample': 10, 'placed_count': 600, 'track_weights': 'on'}.items()}
        d[f'{self.b2.pk}-track_feed'] = 'on'                      # b1 feed OFF, b2 feed ON
        self.assertEqual(self.client.post('/houses/', d).status_code, 302)
        self.b1.refresh_from_db(); self.assertFalse(self.b1.track_feed)
        self.at(8, 0)                                             # before any deadline, so no reminder rows
        self.client.force_login(self.worker)
        t = self.client.get('/', follow=True)
        self.assertEqual(t.content.decode().count('data-kind="feed"'), 1)            # only the house with feed on
        self.assertEqual(self.client.get(f'/batch/{self.b1.pk}/feed/').status_code, 403)
        self.assertEqual(self.feed(self.b1).status_code, 403)
        self.assertEqual(self.client.get(f'/batch/{self.b2.pk}/feed/').status_code, 200)
        self.b2.track_weights = False; self.b2.save()
        self.assertEqual(self.client.get(f'/batch/{self.b2.pk}/weekly/').status_code, 403)
        self.assertNotContains(self.client.get('/', follow=True), f'/batch/{self.b2.pk}/weekly/')

    def feed(self, batch, **kw):
        data = {'date': date.today().isoformat(), 'feed_kg': '69.5'}; data.update(kw)
        return self.client.post(f'/batch/{batch.pk}/feed/', data, HTTP_X_REQUESTED_WITH='fetch')

    def test_feed_saves_idempotently_and_shows_grams_per_bird(self):
        self.assertEqual(self.feed(self.b1).status_code, 200)
        self.assertEqual(self.feed(self.b1, feed_kg='70').status_code, 200)       # same-day edit by owner, no duplicate
        rec = FeedRecord.objects.get()
        self.assertEqual(float(rec.feed_kg), 70.0)
        self.assertEqual(rec.grams_per_bird(), 117)                               # 70 kg / 600 birds
        self.assertContains(self.client.get('/', follow=True), '70 kg')
        self.assertContains(self.client.get('/worker/entries/'), '117 g per bird')

    def test_feed_rules(self):
        self.assertEqual(self.feed(self.b1, feed_kg='').status_code, 400)
        self.assertEqual(self.feed(self.b1, feed_kg='0').status_code, 400)
        self.assertEqual(self.feed(self.b1, date=(date.today() + timedelta(days=1)).isoformat()).status_code, 400)
        self.assertEqual(self.feed(self.b1, date=(date.today() - timedelta(days=3)).isoformat()).status_code, 400)
        self.assertEqual(self.feed(self.b1, date=(date.today() - timedelta(days=1)).isoformat()).status_code, 200)
        other = User.objects.create_user('w2', password='x')
        self.client.force_login(other)
        self.assertEqual(self.client.get(f'/batch/{self.b1.pk}/feed/').status_code, 403)   # not assigned
        for bad in ('target', 'Lay rate', 'chart'):
            self.client.force_login(self.worker)
            self.assertNotContains(self.client.get(f'/batch/{self.b1.pk}/feed/'), bad)

    def test_waiting_page_and_today_link(self):
        r = self.client.get('/waiting/')
        self.assertContains(r, 'Waiting to send'); self.assertContains(r, 'Send now')
        self.assertContains(self.client.get('/', follow=True), 'href="/waiting/"')
        self.client.logout()
        self.assertEqual(self.client.get('/waiting/').status_code, 302)           # login required
        for bad in ('target', 'Lay rate', 'chart', 'cdn'):
            self.assertNotContains(self.client.get('/login/'), bad)

    def note(self, **kw):
        data = {'client_id': 'abc123', 'batch': self.b1.pk, 'category': 'water', 'text': 'Nipple line leaking'}; data.update(kw)
        return self.client.post('/notes/new/', data, HTTP_X_REQUESTED_WITH='fetch')

    def test_note_is_idempotent_and_validated(self):
        self.assertEqual(self.note().status_code, 200)
        self.assertEqual(self.note().status_code, 200)                       # a retry must not duplicate
        self.assertEqual(Note.objects.count(), 1)
        self.assertEqual(self.note(client_id='z', category='').status_code, 400)
        self.assertEqual(self.note(client_id='y', category='other', text='').status_code, 400)
        self.assertEqual(self.note(client_id='x', batch='').status_code, 200)   # whole farm
        stranger = Batch.objects.create(name='B3', arrival_date=self.b1.arrival_date, placed_count=10)
        self.assertEqual(self.note(client_id='w', batch=stranger.pk).status_code, 400)  # not assigned
        self.assertEqual(Note.objects.count(), 2)

    def test_note_shows_on_today_and_my_entries(self):
        self.assertContains(self.client.get('/', follow=True), 'Sick birds, water, power')   # no reports yet
        self.note(urgent='on')
        t = self.client.get('/', follow=True)
        self.assertContains(t, '1 open report')
        self.assertContains(self.client.get('/worker/entries/'), '1 problem reported')
        self.assertContains(self.client.get('/notes/new/'), 'See my reports')

    def test_notes_visibility_and_resolve(self):
        self.note(urgent='on')
        other = User.objects.create_user('w3', password='x')
        self.client.force_login(other)
        self.assertNotContains(self.client.get('/notes/'), 'Nipple line')       # workers see only their own
        self.assertEqual(self.client.post(f'/notes/{Note.objects.get().pk}/resolve/').status_code, 403)
        self.client.force_login(self.worker)
        r = self.client.get('/notes/'); self.assertContains(r, 'Nipple line'); self.assertContains(r, 'Urgent')
        self.assertNotContains(r, 'Mark as resolved')
        sup = User.objects.create_user('sup2', password='x'); sup.groups.add(Group.objects.get_or_create(name='Supervisor')[0])
        self.client.force_login(sup)
        self.assertContains(self.client.get('/notes/'), 'Mark as resolved')
        self.client.post(f'/notes/{Note.objects.get().pk}/resolve/')
        self.assertTrue(Note.objects.get().resolved)
        self.client.force_login(self.worker)
        self.assertContains(self.client.get('/notes/'), 'Resolved')
        self.assertContains(self.client.get('/', follow=True), 'Report a problem')
        self.assertContains(self.client.get('/notes/new/'), 'What is the problem?')

    def mktask(self, batch=None, days=0, **kw):
        from records.models import VaccineTask
        b = batch or self.b1
        age = (date.today() - b.arrival_date).days + b.age_at_arrival_days
        return VaccineTask.objects.create(batch=b, name=kw.pop('name', 'Newcastle'), due_age_days=age + days, **kw)

    def given(self, task, **kw):
        data = {'given_date': date.today().isoformat(), 'expiry_date': ''}; data.update(kw)
        return self.client.post(f'/vaccines/{task.pk}/given/', data, HTTP_X_REQUESTED_WITH='fetch')

    def test_vaccine_status_today_card_and_mark_given(self):
        late = self.mktask(days=-3, name='Gumboro'); soon = self.mktask(days=1, name='Bronchitis'); far = self.mktask(days=60, name='Coryza')
        self.assertEqual((late.status(), soon.status(), far.status()), ('overdue', 'due', 'later'))
        t = self.client.get('/', follow=True)
        self.assertContains(t, '2 due now (1 late)'); self.assertNotContains(t, 'Coryza')
        self.assertContains(self.client.get('/vaccines/'), '3 days late')
        self.assertEqual(self.given(late, expiry_date=(date.today() + timedelta(days=90)).isoformat()).status_code, 200)
        self.assertEqual(self.given(late).status_code, 200)                         # retry is fine
        late.refresh_from_db(); self.assertEqual(late.status(), 'given')
        t2 = self.client.get('/', follow=True); self.assertContains(t2, '1 due now'); self.assertNotContains(t2, '(1 late)')

    def test_vaccine_rules(self):
        t = self.mktask()
        self.assertEqual(self.given(t, expiry_date=(date.today() - timedelta(days=1)).isoformat()).status_code, 400)   # expired vial
        self.assertEqual(self.given(t, given_date=(date.today() + timedelta(days=1)).isoformat()).status_code, 400)
        self.assertEqual(self.given(t, given_date=(date.today() - timedelta(days=4)).isoformat()).status_code, 400)
        other = self.mktask(self.b2, name='Other house')
        self.assertEqual(self.given(other).status_code, 403)                         # not assigned
        self.b1.track_vaccines = False; self.b1.save()
        self.assertEqual(self.given(t).status_code, 403)                             # switched off by supervisor
        self.assertNotContains(self.client.get('/vaccines/'), 'Newcastle')

    def test_vaccine_plan_is_supervisor_only(self):
        self.assertEqual(self.client.get('/vaccines/plan/').status_code, 403)
        t = self.mktask()
        self.assertEqual(self.client.post(f'/vaccines/{t.pk}/remove/').status_code, 403)
        self.client.force_login(self.sup)
        r = self.client.post('/vaccines/plan/', {'name': 'Fowl pox', 'due_age_days': 42, 'route': 'wing', 'kind': 'live', 'houses': [self.b1.pk, self.b2.pk]})
        self.assertEqual(r.status_code, 302)
        from records.models import VaccineTask
        self.assertEqual(VaccineTask.objects.filter(name='Fowl pox').count(), 2)
        self.client.post('/vaccines/plan/', {'name': 'Fowl pox', 'due_age_days': 42, 'houses': [self.b1.pk]})   # no duplicate
        self.assertEqual(VaccineTask.objects.filter(name='Fowl pox').count(), 2)
        self.assertEqual(self.client.post('/vaccines/plan/', {'name': '', 'due_age_days': 5, 'houses': [self.b1.pk]}).status_code, 200)
        self.assertEqual(self.client.post('/vaccines/plan/', {'name': 'X', 'due_age_days': 5}).status_code, 200)   # no house chosen
        self.client.post(f'/vaccines/{t.pk}/remove/'); self.assertFalse(VaccineTask.objects.filter(pk=t.pk).exists())

    def test_tabs_add_and_more_screens(self):
        t = self.client.get('/', follow=True)
        for label in ('>Today<', '>Vaccines<', '>Add<', '>Entries<', '>More<'):
            self.assertContains(t, label)
        self.assertNotContains(self.client.get(f'/batch/{self.b1.pk}/daily/'), 'class="tabs"')   # entry pages keep the Save bar clear
        a = self.client.get('/worker/add/')
        self.assertContains(a, 'Eggs'); self.assertContains(a, 'Feed'); self.assertContains(a, 'Weigh birds'); self.assertContains(a, 'Report a problem')
        self.b1.track_feed = False; self.b1.track_weights = False; self.b1.save()
        a = self.client.get('/worker/add/')
        self.assertNotContains(a, 'Kilograms of feed'); self.assertNotContains(a, 'Weekly weight check')
        m = self.client.get('/more/')
        self.assertContains(m, 'Waiting to send'); self.assertContains(m, 'Log out'); self.assertNotContains(m, 'Farm settings')
        self.client.force_login(self.sup)
        m = self.client.get('/more/')
        self.assertContains(m, 'Farm settings'); self.assertContains(m, 'Vaccination plan'); self.assertContains(m, 'Team')
        self.assertContains(self.client.get('/vaccines/'), '>Problems<')
        for bad in ('target', 'Lay rate', 'chart', 'cdn'):
            self.client.force_login(self.worker)
            self.assertNotContains(self.client.get('/more/'), bad)

    def lights(self, batch, **kw):
        data = {'date': date.today().isoformat(), 'on_time': '05:00', 'off_time': '19:00'}; data.update(kw)
        return self.client.post(f'/batch/{batch.pk}/lights/', data, HTTP_X_REQUESTED_WITH='fetch')

    def test_lights_save_hours_midnight_and_rules(self):
        from records.models import LightRecord, light_minutes
        self.assertEqual(self.lights(self.b1).status_code, 200)
        self.assertEqual(self.lights(self.b1, off_time='20:30').status_code, 200)        # same-day edit, no duplicate
        rec = LightRecord.objects.get()
        self.assertEqual((rec.minutes, rec.hours_text), (930, '15 h 30 min'))
        from datetime import time
        self.assertEqual(light_minutes(time(18, 0), time(2, 0)), 480)                    # ran past midnight
        self.assertContains(self.client.get('/', follow=True), '5:00 am to 8:30 pm')
        self.assertContains(self.client.get('/worker/entries/'), '5:00 am to 8:30 pm')
        self.assertEqual(self.lights(self.b1, on_time='', off_time='').status_code, 400)
        self.assertEqual(self.lights(self.b1, on_time='07:00', off_time='07:00').status_code, 400)
        self.assertEqual(self.lights(self.b1, date=(date.today() + timedelta(days=1)).isoformat()).status_code, 400)
        self.assertEqual(self.lights(self.b1, date=(date.today() - timedelta(days=3)).isoformat()).status_code, 400)
        self.assertEqual(self.lights(self.b2).status_code, 403)                          # not assigned
        self.b1.track_lights = False; self.b1.save()
        self.assertEqual(self.lights(self.b1).status_code, 403)                          # switched off by supervisor
        self.assertNotContains(self.client.get('/worker/add/'), 'When the lights went on')

    def test_lights_plan_set_by_supervisor_and_shown_to_worker(self):
        self.client.force_login(self.sup)
        d = {f'{b.pk}-{k}': v for b in (self.b1, self.b2) for k, v in {'house': b.name, 'house_number': 1, 'weigh_sample': 10, 'placed_count': 600,
             'track_feed': 'on', 'track_weights': 'on', 'track_vaccines': 'on', 'track_lights': 'on'}.items()}
        d[f'{self.b1.pk}-lights_on_plan'] = '05:00'; d[f'{self.b1.pk}-lights_off_plan'] = '19:00'
        self.assertEqual(self.client.post('/houses/', d).status_code, 302)
        d[f'{self.b1.pk}-lights_off_plan'] = ''                                           # only one time: rejected
        self.assertEqual(self.client.post('/houses/', d).status_code, 200)
        self.client.force_login(self.worker)
        p = self.client.get(f'/batch/{self.b1.pk}/lights/')
        self.assertContains(p, 'Lights ran as planned'); self.assertContains(p, 'value="05:00"')
        for bad in ('target', 'Lay rate', 'chart'):
            self.assertNotContains(p, bad)

    def test_egg_grades_saved_validated_and_shown(self):
        r = self.daily(self.b1, trays=18, loose_eggs=3, cracked=5, dirty=2, rejected=1)       # 543 eggs
        self.assertEqual(r.status_code, 200)
        rec = DailyRecord.objects.get()
        self.assertEqual((rec.cracked, rec.dirty, rec.rejected, rec.bad_eggs, rec.good_eggs), (5, 2, 1, 8, 535))
        self.assertContains(self.client.get('/worker/entries/'), 'Good eggs')
        self.assertContains(self.client.get(f'/batch/{self.b1.pk}/daily/'), 'Bad eggs')
        self.assertEqual(self.daily(self.b1, trays=0, loose_eggs=3, cracked=5).status_code, 400)  # more bad than collected
        self.assertEqual(DailyRecord.objects.get().cracked, 5)                                       # failed save changed nothing
        self.assertEqual(self.daily(self.b1, trays=18, loose_eggs=3).status_code, 200)             # blanks = 0
        self.assertEqual(DailyRecord.objects.get().bad_eggs, 0)

    def test_egg_grades_off_per_house(self):
        self.b1.track_egg_grades = False; self.b1.save()
        self.assertNotContains(self.client.get(f'/batch/{self.b1.pk}/daily/'), 'Bad eggs')
        self.daily(self.b1, trays=18, loose_eggs=3, cracked=9)                                       # ignored for workers when off
        self.assertEqual(DailyRecord.objects.get().cracked, 0)

    def test_manager_home_shows_attention_jobs_and_no_cdn(self):
        self.daily(self.b1)                                                      # b1 eggs done, b2 not
        self.at(15, 0)                                                           # 3 pm: eggs are 5 h late
        self.mktask(days=-2, name='Gumboro')
        self.note(urgent='on')
        owner = User.objects.create_user('own', password='x'); owner.groups.add(Group.objects.get(name='Owner'))
        for u in (self.sup, owner):
            self.client.force_login(u)
            r = self.client.get('/', follow=True)
            self.assertEqual(r.status_code, 200)
            self.assertNotContains(r, 'cdn.jsdelivr')                             # self-hosted: no external requests
            self.assertContains(r, 'Needs attention')
            self.assertContains(r, '1 open, 1 urgent')                            # problems
            self.assertContains(r, '1 due now (1 late)')                          # vaccinations
            self.assertContains(r, 'Jobs not done on time')
            self.assertContains(r, 'No worker assigned')                          # b2 has no worker
            self.assertContains(r, 'jobs done')
            self.assertContains(r, f'/batch/{self.b1.pk}/')                       # card links to the house page
            self.assertContains(r, 'class="tabs"')                                # same tab bar as workers
        self.assertEqual(self.client.get(f'/batch/{self.b1.pk}/').status_code, 200)

    def test_house_page_scorecard_svg_charts_no_cdn(self):
        for i in range(1, 6):
            DailyRecord.objects.create(batch=self.b1, date=date.today() - timedelta(days=i), eggs_collected=500 + i * 3,
                                       avg_egg_weight_g=63 + i / 10, deaths=1, cracked=5, entered_by=self.worker)
            FeedRecord.objects.create(batch=self.b1, date=date.today() - timedelta(days=i), feed_kg=68, entered_by=self.worker)
        WeeklyRecord.objects.create(batch=self.b1, week_start=monday(date.today()) - timedelta(days=7), avg_body_weight_g=1900, entered_by=self.worker)
        WeeklyRecord.objects.create(batch=self.b1, week_start=monday(date.today()) - timedelta(days=14), avg_body_weight_g=1880, entered_by=self.worker)
        self.client.force_login(self.sup)
        r = self.client.get(f'/batch/{self.b1.pk}/')
        self.assertEqual(r.status_code, 200)
        self.assertNotContains(r, 'cdn.jsdelivr'); self.assertNotContains(r, '<canvas')
        self.assertContains(r, '<svg class="chart"', count=4)                       # four charts, drawn on the server
        self.assertContains(r, 'How it is doing'); self.assertContains(r, 'Feed per bird, 7 days'); self.assertContains(r, 'Bad eggs, 7 days')
        self.assertContains(r, 'class="tabs"')
        # a brand new house with no records must not crash and says so
        new = Batch.objects.create(name='B9', arrival_date=date.today(), placed_count=100)
        r = self.client.get(f'/batch/{new.pk}/')
        self.assertEqual(r.status_code, 200); self.assertContains(r, 'Not enough days recorded yet')
        self.client.force_login(self.worker)
        self.assertEqual(self.client.get(f'/batch/{self.b1.pk}/').status_code, 403)   # workers never see targets or charts

    def test_owner_overview_has_farm_totals_and_manager_keeps_simple_home(self):
        for i in range(0, 4):
            DailyRecord.objects.create(batch=self.b1, date=date.today() - timedelta(days=i), eggs_collected=500, avg_egg_weight_g=63,
                                       deaths=1, entered_by=self.worker)
        owner = User.objects.create_user('own2', password='x'); owner.groups.add(Group.objects.get(name='Owner'))
        self.client.force_login(owner)
        r = self.client.get('/', follow=True)
        self.assertEqual(r.status_code, 200)
        for t in ('Eggs today', 'Birds alive', 'Feed per bird', 'Eggs per day', 'Laying rate', 'Houses', 'class="kpis"', 'has-tabs wide'):
            self.assertContains(r, t)
        self.assertContains(r, '<svg class="chart"', count=2)
        self.assertNotContains(r, 'cdn.jsdelivr')
        self.assertEqual(r.context['kpi']['eggs_today'], 500)
        self.assertEqual(r.context['kpi']['deaths7'], 4)
        self.assertNotEqual(r.context['kpi']['lay_date'], date.today())          # today is half reported (1 of 2 houses): not used for the rate
        self.client.force_login(self.sup)
        self.assertNotContains(self.client.get('/', follow=True), 'class="kpis"')            # supervisor keeps the simpler home

    def test_menu_present_for_every_role_and_css_turns_it_into_a_sidebar(self):
        css = open('static/css/farm.css').read()
        self.assertIn('@media(min-width:1024px){\n  .has-tabs{padding-left:230px}', css)
        owner = User.objects.create_user('own3', password='x'); owner.groups.add(Group.objects.get(name='Owner'))
        for u in (self.worker, self.sup, owner):
            self.client.force_login(u)
            r = self.client.get('/', follow=True)
            self.assertContains(r, 'class="tabs"'); self.assertContains(r, 'has-tabs')

    def test_owner_excel_export(self):
        from io import BytesIO

        from openpyxl import load_workbook
        for i in range(1, 4):
            DailyRecord.objects.create(batch=self.b1, date=date.today() - timedelta(days=i), eggs_collected=500, avg_egg_weight_g=63,
                                       deaths=1, cracked=5, entered_by=self.worker)
        FeedRecord.objects.create(batch=self.b1, date=date.today() - timedelta(days=1), feed_kg=60, entered_by=self.worker)
        self.note(text='=HYPERLINK("http://evil","x")')                              # worker text that looks like a formula
        owner = User.objects.create_user('own4', password='x'); owner.groups.add(Group.objects.get(name='Owner'))
        # only the owner (and admin) may export: workers and supervisors get 403
        for u in (self.worker, self.sup):
            self.client.force_login(u)
            self.assertEqual(self.client.get('/owner/export/').status_code, 403)
            self.assertEqual(self.client.get('/owner/export/?download=1').status_code, 403)
        self.client.force_login(owner)
        page = self.client.get('/owner/export/')
        self.assertContains(page, 'Download Excel file'); self.assertContains(self.client.get('/more/'), 'Export to Excel')
        r = self.client.get('/owner/export/?download=1')
        self.assertEqual(r.status_code, 200)
        self.assertIn('spreadsheetml', r['Content-Type']); self.assertIn('attachment', r['Content-Disposition'])
        wb = load_workbook(BytesIO(r.content))
        self.assertEqual(wb.sheetnames, ['Summary', 'Daily', 'Bird weights', 'Vaccinations', 'Problems'])
        daily = list(wb['Daily'].values)
        self.assertEqual(daily[0][:4], ('Date', 'House', 'Eggs', 'Laying %'))
        self.assertEqual(len(daily), 4)                                                # header + 3 days
        self.assertEqual(daily[1][2], 500); self.assertEqual(daily[1][9], 1)
        self.assertEqual([c for c in daily if c[11] == 60][0][12], 100)                # 60 kg over 600 birds = 100 g
        problems = list(wb['Problems'].values)
        self.assertTrue(str(problems[1][4]).startswith("'="))                          # no live formulas from worker text
        # bad or huge ranges are clamped, never crash
        self.assertEqual(self.client.get('/owner/export/?download=1&from=junk&to=also-junk').status_code, 200)
        self.assertEqual(self.client.get('/owner/export/?download=1&from=1990-01-01&to=2999-01-01').status_code, 200)

    def at(self, h, m=0):
        from datetime import datetime, time
        from unittest import mock

        from django.utils import timezone
        p = mock.patch('reminders.services.now', return_value=timezone.make_aware(datetime.combine(date.today(), time(h, m))))
        p.start(); self.addCleanup(p.stop)

    def test_reminders_appear_after_deadline_and_escalate(self):
        self.client.force_login(self.worker)
        self.at(9, 0)                                                            # before every deadline
        self.assertNotContains(self.client.get('/', follow=True), 'id="remind"')
        self.at(10, 30)                                                          # eggs due 10:00, 30 min late
        r = self.client.get('/', follow=True)
        self.assertContains(r, 'id="remind"'); self.assertContains(r, 'Was due at 10:00 am')
        self.assertContains(r, 'data-rem data-kind="daily"')
        self.assertNotContains(r, 'data-rem data-kind="feed"')                   # feed is due at 12:00
        self.client.force_login(self.sup)
        self.assertNotContains(self.client.get('/', follow=True), 'Jobs not done on time')    # supervisor hears after 2 h
        self.at(12, 30)                                                          # eggs 2 h 30 min late
        r = self.client.get('/', follow=True)
        self.assertContains(r, 'Jobs not done on time'); self.assertContains(r, '2 h 30 min late')
        owner = User.objects.create_user('own5', password='x'); owner.groups.add(Group.objects.get(name='Owner'))
        self.client.force_login(owner)
        self.assertNotContains(self.client.get('/', follow=True), 'Jobs not done on time')    # owner hears after 5 h
        self.at(15, 30)
        self.assertContains(self.client.get('/', follow=True), 'Jobs not done on time')

    def test_reminder_clears_when_the_job_is_recorded(self):
        self.at(14, 0)
        self.client.force_login(self.worker)
        self.assertContains(self.client.get('/', follow=True), 'data-rem data-kind="daily"')
        self.daily(self.b1)
        self.assertNotContains(self.client.get('/', follow=True), 'data-rem data-kind="daily"')
        self.b1.track_feed = False; self.b1.save()                               # a task the supervisor switched off is never chased
        self.assertNotContains(self.client.get('/', follow=True), 'data-rem data-kind="feed"')

    def test_reminder_query_count_does_not_grow_with_houses(self):
        from reminders.services import overdue_jobs
        self.at(15, 0)
        with self.assertNumQueries(4):
            overdue_jobs([self.b1, self.b2])

    def test_line_chart_helper(self):
        from records.charts import line_chart
        self.assertEqual(line_chart(['a'], [{'values': [1]}], 't'), '')                 # one point: no chart
        self.assertEqual(line_chart(['a', 'b'], [{'values': [None, None]}], 't'), '')
        svg = line_chart(['1 Jan', '2 Jan', '3 Jan'], [{'values': [5, None, 5], 'color': '#000'}], 'x<y')   # gap and flat line are fine
        self.assertIn('<svg', svg); self.assertIn('x&lt;y', svg)

    def test_weekly_weigher_saves_average_and_count(self):
        r = self.client.post(f'/batch/{self.b1.pk}/weekly/', {'week_start': monday(date.today()).isoformat(),
                             'avg_body_weight_g': 1943, 'birds_weighed': 7}, HTTP_X_REQUESTED_WITH='fetch')
        self.assertEqual(r.status_code, 200)
        rec = WeeklyRecord.objects.get()
        self.assertEqual((rec.avg_body_weight_g, rec.birds_weighed), (1943, 7))
        self.assertContains(self.client.get('/worker/entries/'), '1,943 g average of 7 birds')
        self.assertContains(self.client.get('/', follow=True), 'g average')

    def test_deaths_blank_saves_as_zero_and_reduces_live_birds(self):
        self.daily(self.b1)  # no deaths field sent
        self.assertEqual(DailyRecord.objects.get().deaths, 0)
        self.daily(self.b1, date=(date.today() - timedelta(days=1)).isoformat(), deaths=4)
        self.assertEqual(self.b1.live_birds(), 596)

    def test_trays_and_loose_both_blank_rejected(self):
        r = self.daily(self.b1, trays='', loose_eggs='')
        self.assertEqual(r.status_code, 400)
        self.assertEqual(DailyRecord.objects.count(), 0)

    def test_today_uses_house_label_and_weekly_button(self):
        self.b1.house = 'House 1'
        self.b1.save()
        r = self.client.get('/', follow=True)
        self.assertContains(r, 'House 1')
        self.assertContains(r, 'Bovans Brown')
        self.assertContains(r, 'Weigh birds')
        self.assertContains(r, 'Eggs')

    def test_no_jargon_on_worker_pages(self):
        for url in ('/', f'/batch/{self.b1.pk}/daily/', f'/batch/{self.b1.pk}/weekly/', '/worker/entries/'):
            html = self.client.get(url).content.decode()
            for word in ('target', 'Lay rate', '%', 'chart', 'cdn'):
                self.assertNotIn(word, html.replace('width:100%', ''), (url, word))


class SupervisorTests(Base):
    def setUp(self):
        super().setUp()
        self.client.login(username='s', password='pw')

    def test_sees_all_batches_with_targets_and_charts(self):
        r = self.client.get('/', follow=True)
        self.assertContains(r, 'B1')
        self.assertContains(r, 'B2')
        self.assertContains(self.client.get(reverse('batch', args=[self.b2.pk])), 'target')

    def test_lay_rate_message(self):
        r = self.client.post(reverse('daily', args=[self.b2.pk]), {
            'date': date.today().isoformat(), 'trays': 18, 'loose_eggs': 0, 'avg_egg_weight_g': '64'}, follow=True)
        self.assertContains(r, 'Lay rate 90.0%')
