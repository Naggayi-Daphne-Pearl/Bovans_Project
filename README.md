# Bovans layer farm records

Production records for a Bovans Brown layer farm in Jinja, Uganda. Django, server-rendered pages, built to work on slow data and offline.

## What it does
- **Workers** (phone and PIN login): eggs, feed, lights, weekly bird weights, vaccinations, problem reports. Entries are saved on the phone first and sent when there is signal.
- **Supervisors and owners:** houses and what workers record, the team and who works in which house, the vaccination plan, problems reported.
- Breed targets come from the Bovans Brown cage tables (`farm_records/standards_data`).

## Run it locally
```
cd farm_records
python3 -m venv venv && source venv/bin/activate
pip install -r requirements.txt
python manage.py migrate
python manage.py load_standards
python manage.py setup_groups
python manage.py createsuperuser
python manage.py runserver
python manage.py test
```

## Settings for production
`DJANGO_SECRET_KEY` (required) and `DJANGO_DEBUG=0`. Not yet done: Postgres settings, a shared cache for the login lockout, and the Railway deployment.

The breed guide PDFs are not in this repository.
