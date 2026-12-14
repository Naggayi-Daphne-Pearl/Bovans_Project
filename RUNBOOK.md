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
   | `BOOTSTRAP_OWNER_PIN` | 4 numbers the owner will use to log in |
   | `BOOTSTRAP_OWNER_NAME` | for example `Edgar` |

4. **Get a public address:** app service, *Settings*, *Networking*, *Generate Domain*. Railway sets `RAILWAY_PUBLIC_DOMAIN` for you, which the app uses for allowed hosts and secure cookies. If you add your own domain later, set `DJANGO_ALLOWED_HOSTS` to it too. The settings only trust the Railway domain for form submissions, so a custom domain needs a small settings change first.
5. **Deploy.** The health check is `/healthz/`.
6. **Create the houses once.** The farm has no houses yet. In the app service open a shell (`railway ssh`, or the service's *Shell* tab) and run:
   ```
   python manage.py seed_houses --arrival 2026-04-08 --count 5 --placed 600
   ```
   Use the date the birds arrived. Names, numbers and tasks can then be changed in the app under Houses.
7. **Log in** at the Railway address with the owner phone and PIN. The owner adds supervisors and workers under Team.

## Checks after each deploy
- `/healthz/` says `ok`.
- Log in, open `/owner/`, then Log out and confirm you land on the login page.
- Phones: open the address in Chrome, then *Add to Home screen*. A worker should open the page once with signal so it works offline afterwards.

## Things to know
- **Static files** are built into the image. **Uploads** do not exist, so nothing needs a volume.
- **Backups:** turn on Railway's Postgres backups. All farm records live in the database.
- **Login lockout:** after 5 wrong PINs a phone number is locked for 15 minutes. The count is kept in the database so every worker process shares it.
- **Time zone:** Africa/Kampala. Reminder deadlines are in `reminders/services.py`.
- **Secrets:** never commit `.env` files. Change `BOOTSTRAP_OWNER_PIN` only in Railway; the owner account is created once and later changes to that variable do nothing, so to reset the PIN use the admin or the Team screen.

## Not done yet
WhatsApp reminders, a stronger login for owners and supervisors than a 4-digit PIN, and Edgar's logo and colours.
