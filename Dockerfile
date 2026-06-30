# Image pour l'API/dashboard et le backtesting (Linux).
# NOTE: le moteur LIVE (broker XM/MT5) doit tourner sur un hôte Windows avec le
# terminal MT5 — ce conteneur Linux sert le dashboard, le backtest et le mode
# paper (CDC §10 : contrainte d'hébergement Windows pour MT5).
FROM python:3.12-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    GOLDBOT_MODE=paper

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY pyproject.toml ./
COPY goldbot ./goldbot
COPY config ./config
COPY dashboard ./dashboard
RUN pip install --no-cache-dir -e .

EXPOSE 8000

# Démarre l'API + dashboard. Le moteur est initialisé au démarrage ASGI.
CMD ["uvicorn", "goldbot.api.app:app", "--host", "0.0.0.0", "--port", "8000"]
