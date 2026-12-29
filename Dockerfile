FROM python:3.12-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Used by compose.yaml, which mounts the source code over /app.
FROM base AS dev
COPY requirements-dev.txt .
RUN pip install --no-cache-dir -r requirements-dev.txt

# The default target: what a host should run.
FROM base AS production
COPY . .
RUN SECRET_KEY=build-only DATABASE_URL=postgres://unused python manage.py collectstatic --noinput \
    && useradd --system --create-home app \
    && install -d -o app media
USER app
EXPOSE 8000
CMD ["sh", "bin/start.sh"]
