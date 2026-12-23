import os
import sys
import pytest
import json
from sqlalchemy.types import TypeDecorator, String
import sqlalchemy.dialects.postgresql

# Mock ARRAY for SQLite
class MockARRAY(TypeDecorator):
    impl = String
    def __init__(self, item_type, as_tuple=False, dimensions=None, zero_indexes=False):
        super().__init__()
        self.item_type = item_type

    def process_bind_param(self, value, dialect):
        if value is not None:
            return json.dumps(value)
        return value

    def process_result_value(self, value, dialect):
        if value is not None:
            return json.loads(value)
        return value

# Patch ARRAY before importing app
sqlalchemy.dialects.postgresql.ARRAY = MockARRAY

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

# The database engine is created inside create_app(), so the test database must be set
# before the app is imported. Forced, not defaulted: every test ends with drop_all(),
# which must never reach a real DATABASE_URL (e.g. when run inside the backend container).
os.environ['DATABASE_URL'] = 'sqlite:///:memory:'
os.environ.setdefault('SECRET_KEY', 'test-secret-key')
os.environ.setdefault('JWT_SECRET_KEY', 'test-secret-key')
os.environ['INTERNAL_SERVICE_KEY'] = 'test-service-key'  # forced: a shell/.env copy must not leak in
# No background camera-health sweep against the throwaway test database
os.environ['CAMERA_HEALTH_SWEEP_SECONDS'] = '0'
os.environ['EVENT_PAYMENT_SYNC_SECONDS'] = '0'
os.environ['ONBOARDING_RETENTION_SWEEP_SECONDS'] = '0'
# ... nor the entrance-crossing finalizer (tests call EntranceService.finalize_due themselves)
os.environ['ENTRANCE_FINALIZE_SECONDS'] = '0'

from app import create_app, db
from app.models import User, Role, Organization, Department
from app.services.auth_service import AuthService


@pytest.fixture(scope='function')
def app():
    app = create_app()
    app.config['TESTING'] = True
    app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///:memory:'
    app.config['JWT_SECRET_KEY'] = 'test-secret-key'
    
    with app.app_context():
        tables = _test_tables()
        db.metadata.create_all(db.engine, tables=tables)
        yield app
        db.session.remove()
        db.metadata.drop_all(db.engine, tables=tables)


def _test_tables():
    """
    Every model table except legacy visitor_images: app/models.py gives it a foreign key
    to visitor_details, a table that exists only through migrations, so it can't be
    created from the models alone.
    """
    return [t for t in db.metadata.tables.values() if t.name != 'visitor_images']


@pytest.fixture(scope='function')
def client(app):
    return app.test_client()


@pytest.fixture(scope='function')
def runner(app):
    return app.test_cli_runner()


@pytest.fixture(scope='function')
def setup_test_data(app):
    # Runs inside the app fixture's context; a nested app_context() would detach
    # every object returned here when it exits.
    # Super admin: the tests read departments across organizations
    role = Role(id='1', name='super_admin', description='Super admin role')
    db.session.add(role)
    db.session.commit()
    
    user = User(
        username='testuser',
        email='test@example.com',
        password_hash='hashed_password',
        role_id='1',
        is_active=True
    )
    db.session.add(user)
    db.session.commit()
    
    org1 = Organization(
        name='Test Organization 1',
        code='ORG001',
        organization_type='office',
        subscription_tier='basic',
        is_active=True
    )
    org2 = Organization(
        name='Test Organization 2',
        code='ORG002',
        organization_type='school',
        subscription_tier='premium',
        is_active=True
    )
    db.session.add(org1)
    db.session.add(org2)
    db.session.commit()
    
    dept1 = Department(
        organization_id=org1.id,
        name='Engineering',
        code='ENG',
        description='Engineering Department',
        is_active=True
    )
    dept2 = Department(
        organization_id=org1.id,
        name='Sales',
        code='SALES',
        description='Sales Department',
        is_active=True
    )
    dept3 = Department(
        organization_id=org1.id,
        name='HR',
        code='HR',
        description='Human Resources',
        is_active=False
    )
    dept4 = Department(
        organization_id=org2.id,
        name='Administration',
        code='ADM',
        description='Administration',
        is_active=True
    )
    db.session.add_all([dept1, dept2, dept3, dept4])
    db.session.commit()
    
    # Same claims as a real login
    token = AuthService.refresh_token(user.id)['access_token']
    
    return {
        'user': user,
        'token': token,
        'org1': org1,
        'org2': org2,
        'departments': {
            'dept1': dept1,
            'dept2': dept2,
            'dept3': dept3,
            'dept4': dept4
        }
        }
