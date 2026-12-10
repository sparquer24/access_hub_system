import os

from app import create_flask_app, db
from flask_migrate import Migrate
from sqlalchemy import inspect

app, celery = create_flask_app()
migrate = Migrate(app, db)

# In the full stack the access_hub backend migrations own the shared schema,
# so the root docker-compose sets AUTO_CREATE_TABLES=false.
if os.getenv('AUTO_CREATE_TABLES', 'true').lower() == 'true':
    # Only create tables that don't already exist
    with app.app_context():
        inspector = inspect(db.engine)
        existing_tables = inspector.get_table_names()
        if 'user_details' not in existing_tables:
            db.create_all()

if __name__ == "__main__":
    app.run(debug=True, host="0.0.0.0", port=5000)
