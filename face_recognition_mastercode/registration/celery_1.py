# celery_worker.py
from app import create_flask_app

# Create app and celery context
app, celery = create_flask_app()

# This makes celery -A celery_worker.celery work
if __name__ == "__main__":
    celery.start()
