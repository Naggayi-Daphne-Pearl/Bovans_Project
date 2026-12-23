# Deploying to Railway

The app runs as one Docker service plus Railway's Postgres. Everything that must happen on start (migrate, groups, breed targets, the owner account) is in `farm_records/entrypoint.sh` and is safe to repeat.

## First deployment
1. **New project:** in Railway choose *Deploy from GitHub repo* and pick `Bovans_Project`. Railway reads `railway.json` and the `Dockerfile` at the repository root. Leave "Root Directory" empty.
2. **Add the database:** *New* then *Database* then *PostgreSQL*. Open the app service, *Variables*, *New Variable* then *Add Reference* and choose `DATABASE_URL` from the Postgres service.
3. **Set these variables on the app service:**

   | Variable | Value |
   |---|---|
   | `DJANGO_SECRET_KEY` | a long random value, for example the output of `python3 -c "import secrets; print(secrets.token_urlsafe(50))"` |
   | `DJANGO_DEBUG` | `0` |
   | `BOOTSTRAP_OWNER_PHONE` | the owner's phone, for example `0772123456` |
   | `BOOTSTRAP_OWNER_PASSWORD` | the owner's first password: at least 8 characters, not only numbers, not a common word |
   | `BOOTSTRAP_OWNER_NAME` | for example `Edgar` |

4. **Get a public address:** app service, *Settings*, *Networking*, *Generate Domain*. Railway sets `RAILWAY_PUBLIC_DOMAIN` for you, which the app uses for allowed hosts and secure cookies. If you add your own domain later, set `DJANGO_ALLOWED_HOSTS` to it too. The settings only trust the Railway domain for form submissions, so a custom domain needs a small settings change first.
5. **Deploy.** The health check is `/healthz/`.
6. **Create the houses once.** The farm has no houses yet. In the app service open a shell (`railway ssh`, or the service's *Shell* tab) and run:
   ```
   python manage.py seed_houses --arrival 2026-04-08 --count 5 --placed 600
   ```
   Use the date the birds arrived. Names, numbers and tasks can then be changed in the app under Houses.
7. **Log in** at the Railway address with the owner phone and password. Change it under *More*, then delete `BOOTSTRAP_OWNER_PASSWORD` from Railway. The owner adds supervisors and workers under Team.

## Super admin and owners
Set `BOOTSTRAP_ADMIN_EMAIL` and `BOOTSTRAP_ADMIN_PASSWORD` (a strong password) on the app service and redeploy. Then delete the password variable. The super admin signs in at `/admin/` with the email.

To add an owner: `/admin/`, *Owners*, *Add owner*. Enter name, phone and a temporary 4-digit PIN. The owner signs in at the normal login page and must choose a password before doing anything else. To reset an owner, open them and enter a new temporary PIN.

## Checks after each deploy
- `/healthz/` says `ok`.
- Log in, open `/owner/`, then Log out and confirm you land on the login page.
- Phones: open the address in Chrome, then *Add to Home screen*. A worker should open the page once with signal so it works offline afterwards.

## Things to know
- **Static files** are built into the image. **Uploads** do not exist, so nothing needs a volume.
- **Backups:** turn on Railway's Postgres backups. All farm records live in the database.
- **Login lockout:** after 5 wrong PINs a phone number is locked for 15 minutes. The count is kept in the database so every worker process shares it.
- **Time zone:** Africa/Kampala. Reminder deadlines are in `reminders/services.py`.
- **Secrets:** never commit `.env` files.
- **Logins:** workers use a 4-digit PIN, supervisors and owners a password. A supervisor or owner who still has a PIN must choose a password at their next login. Everyone can change their own under *More*.
- **Forgotten logins:** the Team screen resets workers (by a supervisor or the owner) and supervisors (by the owner). For the owner, open a shell on the app service (`railway ssh`) and run `python manage.py reset_login 0772123456` with the owner's phone. It asks for the new password. Changing `BOOTSTRAP_OWNER_PASSWORD` does nothing once the owner exists.

## Not done yet
WhatsApp reminders, and a self-service password reset (it needs SMS or email). The logo and navy and yellow theme are our own placeholders until Edgar supplies theirs: `static/icon.svg` and the `--brand` colours at the top of `static/css/farm.css` (also repeated in `static/manifest.json`, `templates/base.html` and `records/charts.py`).
