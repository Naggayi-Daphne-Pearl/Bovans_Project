FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY farm_records/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY farm_records/ .
# static files are collected at build time (no database needed)
RUN DJANGO_SECRET_KEY=build-only python manage.py collectstatic --noinput
RUN chmod +x entrypoint.sh
CMD ["./entrypoint.sh"]
