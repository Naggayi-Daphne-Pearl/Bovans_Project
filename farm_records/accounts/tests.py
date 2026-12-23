from django.contrib.auth.models import Group, User
from django.core.cache import cache
from django.test import TestCase, override_settings

from .phone import normalize_phone


class PhoneTests(TestCase):
    def test_normalize(self):
        for raw in ('0772 123 456', '+256772123456', '256772123456', '772123456'):
            self.assertEqual(normalize_phone(raw), '256772123456')
        self.assertIsNone(normalize_phone('abc'))
        self.assertIsNone(normalize_phone('12345'))


class LoginTests(TestCase):
    def setUp(self):
        cache.clear()
        User.objects.create_user('256772123456', password='4321')

    def test_login_with_local_format_and_pin(self):
        r = self.client.post('/login/', {'phone': '0772 123 456', 'pin': '4321'})
        self.assertRedirects(r, '/', fetch_redirect_response=False)

    def test_wrong_pin(self):
        r = self.client.post('/login/', {'phone': '0772123456', 'pin': '0000'})
        self.assertContains(r, 'wrong')

    @override_settings(LOGIN_MAX_FAILURES=3)
    def test_lockout_blocks_even_the_right_pin(self):
        for _ in range(3):
            self.client.post('/login/', {'phone': '0772123456', 'pin': '0000'})
        r = self.client.post('/login/', {'phone': '0772123456', 'pin': '4321'})
        self.assertContains(r, 'Too many')
        self.assertNotIn('_auth_user_id', self.client.session)


class TeamTests(TestCase):
    def setUp(self):
        from datetime import date

        from django.core.management import call_command

        from flocks.models import Batch
        call_command('setup_groups', verbosity=0)
        self.b1 = Batch.objects.create(name='B1', house='House 1', arrival_date=date(2026, 1, 1), placed_count=600)
        self.b2 = Batch.objects.create(name='B2', house='House 2', arrival_date=date(2026, 1, 1), placed_count=600)
        self.sup = User.objects.create_user('256700000011', password='sup-pass-5678')
        self.sup.groups.add(Group.objects.get(name='Supervisor'))
        self.client.force_login(self.sup)

    def test_workers_blocked_and_login_required(self):
        w = User.objects.create_user('256700000001', password='1234'); w.groups.add(Group.objects.get(name='Worker'))
        self.client.force_login(w)
        for url in ('/team/', '/team/new/', f'/team/{w.pk}/'):
            self.assertEqual(self.client.get(url).status_code, 403)
        self.assertEqual(self.client.post('/team/new/', {'first_name': 'X', 'phone': '0700000099', 'pin': '1234'}).status_code, 403)
        self.client.logout()
        self.assertEqual(self.client.get('/team/').status_code, 302)

    def test_add_worker_assign_houses_and_login(self):
        r = self.client.post('/team/new/', {'first_name': 'Sarah', 'phone': '0772 123 456', 'pin': '4321', 'houses': [self.b1.pk]})
        self.assertEqual(r.status_code, 302)
        u = User.objects.get(username='256772123456')
        self.assertTrue(u.groups.filter(name='Worker').exists())
        self.assertEqual(list(u.assigned_batches.all()), [self.b1])
        self.client.logout()
        self.assertEqual(self.client.post('/login/', {'phone': '0772123456', 'pin': '4321'}).status_code, 302)
        self.assertContains(self.client.get('/', follow=True), 'House 1')
        self.assertNotContains(self.client.get('/', follow=True), 'House 2')

    def test_owner_adds_and_edits_supervisors_but_supervisor_cannot(self):
        # a supervisor may not add or change supervisors, even by posting directly
        r = self.client.post('/team/new/', {'kind': 'supervisor', 'first_name': 'Eve', 'phone': '0772000111', 'pin': '1111'})
        self.assertEqual(r.status_code, 403); self.assertEqual(self.client.get('/team/new/?kind=supervisor').status_code, 403)
        self.assertFalse(User.objects.filter(username='256772000111').exists())
        self.assertNotContains(self.client.get('/team/'), 'Add a supervisor')
        other = User.objects.create_user('256700000015', password='1', first_name='Other'); other.groups.add(Group.objects.get(name='Supervisor'))
        self.assertEqual(self.client.get(f'/team/{other.pk}/').status_code, 404)
        # the owner can
        owner = User.objects.create_user('256700000012', password='9012'); owner.groups.add(Group.objects.get(name='Owner'))
        self.client.force_login(owner)
        self.assertContains(self.client.get('/team/'), 'Add a supervisor')
        r = self.client.post('/team/new/', {'kind': 'supervisor', 'first_name': 'Eve', 'phone': '0772 000 111', 'pin': 'green-gate-41', 'houses': [self.b1.pk]})
        self.assertEqual(r.status_code, 302)
        eve = User.objects.get(username='256772000111')
        self.assertTrue(eve.groups.filter(name='Supervisor').exists()); self.assertFalse(eve.groups.filter(name='Worker').exists())
        self.assertEqual(eve.assigned_batches.count(), 0)                                # supervisors are never assigned houses
        self.assertContains(self.client.get('/team/'), 'Eve')
        self.assertEqual(self.client.post(f'/team/{eve.pk}/', {'kind': 'supervisor', 'first_name': 'Evelyn', 'phone': '0772000111', 'pin': '', 'is_active': 'on'}).status_code, 302)
        eve.refresh_from_db(); self.assertEqual(eve.first_name, 'Evelyn')
        self.assertEqual(self.client.post(f'/team/{eve.pk}/', {'kind': 'supervisor', 'first_name': 'Evelyn', 'phone': '0772000111'}).status_code, 302)
        eve.refresh_from_db(); self.assertFalse(eve.is_active)                           # owner can switch a supervisor off
        # the owner cannot be edited here, and a worker cannot be turned into a supervisor by posting kind
        self.assertEqual(self.client.get(f'/team/{owner.pk}/').status_code, 404)
        self.client.post('/team/new/', {'kind': 'worker', 'first_name': 'Wes', 'phone': '0772000222', 'pin': '2222'})
        self.assertTrue(User.objects.get(username='256772000222').groups.filter(name='Worker').exists())
        self.client.logout()
        eve.is_active = True; eve.save()
        self.assertEqual(self.client.post('/login/', {'phone': '0772000111', 'pin': 'green-gate-41'}).status_code, 302)
        self.assertNotContains(self.client.get('/', follow=True), 'Reminders')                        # lands on the supervisor home, not the worker page
        self.assertEqual(self.client.get('/team/').status_code, 200)

    def test_logout_ends_session_and_returns_to_farm_login(self):
        r = self.client.post('/logout/')
        self.assertRedirects(r, '/login/', fetch_redirect_response=False)       # not Django's admin "Logged out" page
        self.assertEqual(self.client.get('/team/').status_code, 302)           # session is really gone
        self.assertEqual(self.client.get('/login/').status_code, 200)
        self.assertEqual(self.client.get('/logout/').status_code, 405)         # logout needs a POST: a link or image cannot log people out

    def test_login_goes_to_own_home_and_never_to_another_site(self):
        r = self.client.post('/login/?next=https://evil.example/', {'phone': '0700000011', 'pin': 'sup-pass-5678'})
        self.assertEqual(r.status_code, 302); self.assertEqual(r['Location'], '/')
        self.client.logout()
        r = self.client.post('/login/?next=/vaccines/', {'phone': '0700000011', 'pin': 'sup-pass-5678'})
        self.assertEqual(r['Location'], '/vaccines/')

    def test_each_role_has_its_own_address(self):
        owner = User.objects.create_user('256700000012', password='9012'); owner.groups.add(Group.objects.get(name='Owner'))
        w = User.objects.create_user('256700000001', password='1234'); w.groups.add(Group.objects.get(name='Worker'))
        homes = {'worker': '/worker/', 'supervisor': '/supervisor/', 'owner': '/owner/'}
        for user, mine in ((w, 'worker'), (self.sup, 'supervisor'), (owner, 'owner')):
            self.client.force_login(user)
            r = self.client.get('/')
            self.assertRedirects(r, homes[mine], fetch_redirect_response=False)               # bare address goes to your own home
            self.assertEqual(self.client.get(homes[mine]).status_code, 200)
            for other, url in homes.items():
                if other != mine:                                                              # someone else's home sends you back to yours
                    self.assertRedirects(self.client.get(url), homes[mine], fetch_redirect_response=False)
        self.client.force_login(self.sup)                                                      # worker-only pages are not for managers
        self.assertRedirects(self.client.get('/worker/entries/'), '/supervisor/', fetch_redirect_response=False)
        self.assertRedirects(self.client.get('/worker/add/'), '/supervisor/', fetch_redirect_response=False)
        self.assertEqual(self.client.get('/owner/export/').status_code, 403)                  # export is owner-only
        self.client.logout()
        self.assertEqual(self.client.get('/owner/').status_code, 302)                          # login still required

    def test_deploy_commands_and_health_check(self):
        from io import StringIO

        from django.core.management import CommandError, call_command

        from flocks.models import Batch
        self.assertEqual(self.client.get('/healthz/').content, b'ok')                            # no login needed, for Railway
        Batch.objects.all().delete()
        call_command('seed_houses', arrival='2026-04-08', count=3, stdout=StringIO())
        self.assertEqual(Batch.objects.count(), 3)
        call_command('seed_houses', arrival='2026-04-08', count=3, stdout=StringIO())            # safe to repeat
        self.assertEqual(Batch.objects.count(), 3)
        with self.assertRaises(CommandError):
            call_command('seed_houses', arrival='not-a-date', stdout=StringIO())
        call_command('create_owner', stdout=StringIO())                                          # no phone given: does nothing
        self.assertFalse(User.objects.filter(groups__name='Owner').exists())
        call_command('create_owner', phone='0772 123 456', password='green-gate-41', name='Edgar', stdout=StringIO())
        o = User.objects.get(username='256772123456')
        self.assertTrue(o.groups.filter(name='Owner').exists()); self.assertTrue(o.check_password('green-gate-41'))
        call_command('create_owner', phone='0772999999', password='green-gate-41', stdout=StringIO())          # an owner exists: skipped
        self.assertFalse(User.objects.filter(username='256772999999').exists())
        with self.assertRaises(CommandError):
            o.groups.clear(); call_command('create_owner', phone='0772000000', password='1234', stdout=StringIO())

    def test_validation(self):
        for bad in ({'first_name': '', 'phone': '0772123456', 'pin': '1234'}, {'first_name': 'A', 'phone': 'abc', 'pin': '1234'},
                    {'first_name': 'A', 'phone': '0772123456', 'pin': '12'}, {'first_name': 'A', 'phone': '0772123456', 'pin': ''}):
            self.assertEqual(self.client.post('/team/new/', bad).status_code, 200)
        self.assertEqual(User.objects.filter(username='256772123456').count(), 0)
        self.client.post('/team/new/', {'first_name': 'A', 'phone': '0772123456', 'pin': '1234'})
        r = self.client.post('/team/new/', {'first_name': 'B', 'phone': '0772 123 456', 'pin': '1234'})
        self.assertContains(r, 'already used')

    def test_edit_reassign_reset_pin_switch_off_and_protect_managers(self):
        self.client.post('/team/new/', {'first_name': 'Sarah', 'phone': '0772123456', 'pin': '1111', 'houses': [self.b1.pk]})
        u = User.objects.get(username='256772123456')
        r = self.client.post(f'/team/{u.pk}/', {'first_name': 'Sarah K', 'phone': '0772123456', 'pin': '2222', 'houses': [self.b2.pk], 'is_active': 'on'})
        self.assertEqual(r.status_code, 302)
        u.refresh_from_db()
        self.assertEqual(list(u.assigned_batches.all()), [self.b2]); self.assertTrue(u.check_password('2222'))
        self.client.post(f'/team/{u.pk}/', {'first_name': 'Sarah K', 'phone': '0772123456', 'pin': '', 'houses': [self.b2.pk]})   # untick = off
        u.refresh_from_db()
        self.assertFalse(u.is_active); self.assertTrue(u.check_password('2222'))                                              # blank PIN kept
        self.assertEqual(self.client.get(f'/team/{self.sup.pk}/').status_code, 404)                                           # managers are not listed or editable
        self.assertNotContains(self.client.get('/team/'), '0700000011')

    def test_uncovered_house_warning_and_unknown_house_ignored(self):
        self.assertContains(self.client.get('/team/'), 'No worker yet')
        self.client.post('/team/new/', {'first_name': 'S', 'phone': '0772123456', 'pin': '1111', 'houses': [self.b1.pk, self.b2.pk, 9999]})
        self.assertNotContains(self.client.get('/team/'), 'No worker yet')


class PasswordTests(TestCase):
    def setUp(self):
        from django.core.management import call_command
        cache.clear()
        call_command('setup_groups', verbosity=0)
        self.owner = self.make('256700000012', 'Owner', '9012')
        self.worker = self.make('256700000001', 'Worker', '1234')

    def make(self, phone, group, secret):
        u = User.objects.create_user(phone, password=secret)
        u.groups.add(Group.objects.get(name=group))
        return u

    def change(self, current, new, again=None):
        return self.client.post('/password/', {'current': current, 'new': new, 'again': new if again is None else again})

    def test_owner_with_a_pin_must_choose_a_password_first(self):
        r = self.client.post('/login/', {'phone': '0700000012', 'pin': '9012'})
        self.assertRedirects(r, '/password/', fetch_redirect_response=False)
        for url in ('/', '/owner/', '/team/', '/owner/export/'):
            self.assertRedirects(self.client.get(url), '/password/', fetch_redirect_response=False)
        for weak in ('1111', '48213907', 'password'):
            self.assertEqual(self.change('9012', weak).status_code, 200)
        self.assertEqual(self.change('9012', 'green-gate-41', 'other').status_code, 200)
        self.assertRedirects(self.change('9012', 'green-gate-41'), '/', fetch_redirect_response=False)
        self.assertEqual(self.client.get('/owner/').status_code, 200)

    def test_worker_keeps_a_pin(self):
        r = self.client.post('/login/', {'phone': '0700000001', 'pin': '1234'})
        self.assertRedirects(r, '/', fetch_redirect_response=False)
        self.assertEqual(self.change('1234', 'abcd').status_code, 200)
        self.assertEqual(self.change('1234', '5555').status_code, 302)
        self.worker.refresh_from_db(); self.assertTrue(self.worker.check_password('5555'))

    @override_settings(LOGIN_MAX_FAILURES=3)
    def test_guessing_the_current_password_is_locked_out(self):
        self.client.force_login(self.owner)
        for _ in range(3):
            self.change('0000', 'green-gate-41')
        self.assertContains(self.change('9012', 'green-gate-41'), 'Too many')

    def test_supervisor_needs_a_password_on_the_team_screen(self):
        self.client.force_login(self.owner)
        data = {'kind': 'supervisor', 'first_name': 'Eve', 'phone': '0772000111', 'pin': '1111'}
        self.assertEqual(self.client.post('/team/new/', data).status_code, 200)
        self.assertFalse(User.objects.filter(username='256772000111').exists())

    def test_reset_login_command(self):
        from io import StringIO

        from django.core.management import CommandError, call_command
        cache.set('login-fail:256700000012', 99)
        with self.assertRaises(CommandError):
            call_command('reset_login', '0700000012', password='1234', stdout=StringIO())
        call_command('reset_login', '0700000012', password='green-gate-41', stdout=StringIO())
        self.assertEqual(self.client.post('/login/', {'phone': '0700000012', 'pin': 'green-gate-41'}).status_code, 302)
        with self.assertRaises(CommandError):
            call_command('reset_login', '0799999999', password='green-gate-41', stdout=StringIO())


class SuperAdminTests(TestCase):
    def setUp(self):
        cache.clear()
        self.admin = User.objects.create_superuser('boss@example.com', 'boss@example.com', 'long-test-pass-91')

    def _add(self, **extra):
        data = {'first_name': 'Edgar', 'phone': '0772 123 456', 'temp_pin': '4821', 'is_active': 'on', **extra}
        return self.client.post('/admin/accounts/owner/add/', data)

    def test_new_owner_must_choose_a_password(self):
        self.client.force_login(self.admin)
        self.assertEqual(self._add().status_code, 302)
        owner = User.objects.get(username='256772123456')
        self.assertTrue(owner.groups.filter(name='Owner').exists())
        self.assertFalse(owner.is_staff)
        self.client.logout()
        r = self.client.post('/login/', {'phone': '0772123456', 'pin': '4821'})
        self.assertRedirects(r, '/password/', fetch_redirect_response=False)
        self.assertRedirects(self.client.get('/owner/'), '/password/', fetch_redirect_response=False)

    def test_temporary_pin_must_be_four_numbers(self):
        self.client.force_login(self.admin)
        for bad in ('', '12', 'abcd', 'a-long-password'):
            self.assertEqual(self._add(temp_pin=bad).status_code, 200)
        self.assertFalse(User.objects.filter(username='256772123456').exists())

    def test_only_superusers(self):
        staff = User.objects.create_user('staff', password='x-test-pass-91', is_staff=True)
        self.client.force_login(staff)
        self.assertEqual(self._add().status_code, 403)

    def test_create_admin_command_is_repeatable(self):
        import os
        from unittest.mock import patch

        from django.core.management import call_command
        env = {'BOOTSTRAP_ADMIN_EMAIL': 'New@Example.com', 'BOOTSTRAP_ADMIN_PASSWORD': 'another-test-pass-37'}
        with patch.dict(os.environ, env):
            call_command('create_admin', verbosity=0, stdout=open(os.devnull, 'w'))
            call_command('create_admin', verbosity=0, stdout=open(os.devnull, 'w'))
        self.assertEqual(User.objects.filter(username='new@example.com', is_superuser=True).count(), 1)
