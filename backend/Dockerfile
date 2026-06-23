FROM python:3.11-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    libpq-dev gcc curl libreoffice-writer python3-uno fonts-thai-tlwg-ttf fontconfig \
    && rm -rf /var/lib/apt/lists/*

# Install the real Angsana New / Cordia New fonts so server-rendered PDFs match the
# .docx exactly (no metric-incompatible substitution that oversizes text). These are
# the actual Windows fonts the documents are authored in.
COPY fonts/*.ttc /usr/share/fonts/truetype/winthai/
RUN fc-cache -f

COPY requirements.txt .
RUN pip install -r requirements.txt

# ── Development stage ───────────────────────────────────────────────
FROM base AS development
COPY . .
EXPOSE 8000

# ── Production stage ────────────────────────────────────────────────
FROM base AS production
COPY . .
RUN python manage.py collectstatic --noinput
EXPOSE 8000
CMD ["gunicorn", "config.wsgi:application", "--bind", "0.0.0.0:8000", "--workers", "4"]
