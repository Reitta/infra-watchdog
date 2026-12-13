FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1
WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd --create-home watchdog

COPY --chown=watchdog:watchdog backend/ backend/
COPY --chown=watchdog:watchdog static/ static/
RUN chown watchdog:watchdog /app

USER watchdog
EXPOSE 8000
CMD ["uvicorn", "backend.app.main:app", "--host", "0.0.0.0", "--port", "8000"]
