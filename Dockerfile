FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

RUN SECRET_KEY=build-placeholder DEBUG=False python manage.py collectstatic --noinput

EXPOSE 8000

CMD ["gunicorn", "sms_platform.wsgi:application", "--bind", "0.0.0.0:8000", "--workers", "3"]
