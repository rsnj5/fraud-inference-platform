FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    MODEL_DIR=/srv/models

WORKDIR /srv

COPY services/inference/requirements.txt .
RUN pip install -r requirements.txt

COPY services/inference/app ./app
COPY ml/models ./models

RUN useradd --uid 10001 --create-home appuser
USER 10001

EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=3s --retries=5 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/ready')"

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
