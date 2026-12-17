FROM python:3.14.0-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY requirements.lock .
RUN pip install --no-cache-dir -r requirements.lock && useradd --create-home --uid 10001 appuser && mkdir /data && chown appuser /data
COPY app app
COPY alembic.ini .
COPY alembic alembic
COPY demo demo
USER appuser
