from flask import Flask
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager
from flask_wtf import CSRFProtect
from celery import Celery
from app.config import SECRET_KEY, SQLALCHEMY_DB_URL, SQLALCHEMY_TRACK_MODIFICATIONS, QDRANT_API_URL, REDIS_URL

db = SQLAlchemy()
login_manager = LoginManager()
csrf = CSRFProtect()

celery = None

def make_celery(app):
    celery = Celery(
        app.import_name,
        broker=REDIS_URL,
        backend=REDIS_URL,
    )
    celery.conf.update(
        broker_connection_retry_on_startup=True,
        **app.config
    )

    class ContextTask(celery.Task):
        def __call__(self, *args, **kwargs):
            with app.app_context():
                return self.run(*args, **kwargs)

    celery.Task = ContextTask
    return celery

def create_flask_app():
    app = Flask(__name__, static_folder='static')
    app.config['SECRET_KEY'] = SECRET_KEY
    app.config['SQLALCHEMY_DATABASE_URI'] = SQLALCHEMY_DB_URL
    app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = SQLALCHEMY_TRACK_MODIFICATIONS
    app.config['QDRANT_API_URL'] = QDRANT_API_URL

    db.init_app(app)
    login_manager.init_app(app)
    csrf.init_app(app)

    global celery
    celery = make_celery(app)

    # Register Blueprints (Avoiding circular imports)
    from app.routes.auth import auth_bp
    from app.routes.main import main_bp
    app.register_blueprint(auth_bp)
    app.register_blueprint(main_bp)

    # Import User and bind user_loader inside the app context
    from app.models.user import User

    @login_manager.user_loader
    def load_user(user_id):
        return User.query.get(user_id)

    return app, celery
