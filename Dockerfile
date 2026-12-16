FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# pg_dump for the nightly backup command (respaldar_db). Its major version must be >= the database server's.
RUN apt-get update && apt-get install -y --no-install-recommends postgresql-client && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY . .

# Static files are collected at build time. The build needs no real secrets.
RUN DJANGO_SECRET_KEY=build-only DATABASE_URL=sqlite:////tmp/build.db python manage.py collectstatic --noinput

RUN useradd --create-home --uid 10001 app && chown -R app:app /app
USER app

EXPOSE 8000

# Apply migrations, then serve. Railway provides PORT. With DEMO_SEED=true (staging only) the demo accounts are created or refreshed first.
CMD ["sh", "-c", "python manage.py migrate --noinput && python manage.py bootstrap_superusuario && { [ \"$DEMO_SEED\" != \"true\" ] || { if [ \"$DEMO_RESET\" = \"true\" ]; then python manage.py reset_demo --confirmar; else python manage.py seed_demo; fi; } || echo \"AVISO: la demo no se cargo, el servidor arranca sin ella\"; } && exec gunicorn config.wsgi:application --bind 0.0.0.0:${PORT:-8000} --workers ${WEB_CONCURRENCY:-2} --timeout ${GUNICORN_TIMEOUT:-60} --graceful-timeout 30 --max-requests ${GUNICORN_MAX_REQUESTS:-1000} --max-requests-jitter 100 --access-logfile -"]
