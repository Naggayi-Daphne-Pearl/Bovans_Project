# Bovans layer farm records

Production records for a Bovans Brown layer farm in Jinja, Uganda. Django, server-rendered pages, built to work on slow data and offline.

## What it does
- **Workers** (phone and 4-digit PIN login): eggs, feed, lights, weekly bird weights, vaccinations, problem reports. Entries are saved on the phone first and sent when there is signal.
- **Supervisors and owners** (phone and password login): houses and what workers record, the team and who works in which house, the vaccination plan, problems reported.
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

## Deploying
See [RUNBOOK.md](RUNBOOK.md) for Railway. Production needs `DJANGO_SECRET_KEY`, `DJANGO_DEBUG=0` and `DATABASE_URL`.

The breed guide PDFs are not in this repository.
