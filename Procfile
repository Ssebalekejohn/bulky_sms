web: gunicorn sms_platform.wsgi:application --bind 0.0.0.0:$PORT
worker: celery -A sms_platform worker --loglevel=info
beat: celery -A sms_platform beat --loglevel=info
