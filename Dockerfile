# ממשק הווב בקונטיינר. בלי מפתח API עובדות חשבוניות הדמה (מהפלט השמור) והדוח;
# עם מפתח ב-.env עובדים גם קבצים חדשים ושאלות בעברית.
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    GRADIO_SERVER_NAME=0.0.0.0 \
    GRADIO_SERVER_PORT=7860 \
    GRADIO_ANALYTICS_ENABLED=False

WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY config.py app.py ./
COPY invoice_agent/ invoice_agent/
COPY samples/ samples/

# לא רצים כ-root; data ו-reports שייכים למשתמש של האפליקציה
RUN useradd --create-home app && mkdir -p data reports && chown app data reports
USER app

EXPOSE 7860
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:7860/')"
CMD ["python", "app.py"]
