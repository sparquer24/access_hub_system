"""
Sign-in accounts inside an organization: username, email, role, password and
whether the account may sign in.

Used by the organization "Sign-in accounts" screen (any account in the
organization, with or without an employee record, so a super admin can hand a
new organization its first admin login) and by the per-employee access dialog.
Both go through the same checks here.
"""

import re
import secrets

from ..extensions import db, bcrypt
from ..models import User, Role
from ..utils.exceptions import ValidationError, ConflictError, NotFoundError
from ..utils.validators import validate_email

# Roles an organization account may hold. super_admin and visitor are never
# assigned from here: super admins belong to no organization.
ASSIGNABLE_ROLES = ('employee', 'team_lead', 'manager', 'security', 'org_admin')

USERNAME_PATTERN = r'[a-z0-9._-]{3,64}'
MIN_PASSWORD_LENGTH = 8


def _clean_username(value):
    username = str(value or '').strip().lower()
    if not re.fullmatch(USERNAME_PATTERN, username):
        raise ValidationError('Username: 3-64 characters, letters, digits, dot, dash or underscore', payload={'field': 'username'})
    return username


def _clean_email(value):
    email = str(value or '').strip().lower()
    if not validate_email(email):
        raise ValidationError('Invalid email address', payload={'field': 'email'})
    return email


def _role_by_name(value):
    role_name = str(value or '').strip().lower()
    if role_name not in ASSIGNABLE_ROLES:
        raise ValidationError(f'Role must be one of: {", ".join(ASSIGNABLE_ROLES)}', payload={'field': 'role'})
    role = Role.query.filter(db.func.lower(Role.name) == role_name).first()
    if not role:
        raise ConflictError(f'Role {role_name} is not set up; run the role seed')
    return role


def _hash(password):
    return bcrypt.generate_password_hash(password).decode('utf-8')


def _new_temporary_password():
    return secrets.token_urlsafe(9)  # 12 characters


def _check_password(value):
    password = str(value)
    if len(password) < MIN_PASSWORD_LENGTH:
        raise ValidationError(f'Password must be at least {MIN_PASSWORD_LENGTH} characters', payload={'field': 'password'})
    return password


def account_summary(user, temporary_password=None):
    """What the screens show for one account. The password is never returned,
    except a newly generated temporary one, once."""
    employee = None
    try:
        employee = user.employee
    except Exception:
        employee = None
    data = {
        'id': user.id,
        'username': user.username,
        'email': user.email,
        'role': user.role.name if user.role else None,
        'login_enabled': bool(user.is_active),
        'last_login': user.last_login.isoformat() if user.last_login else None,
        'created_at': user.created_at.isoformat() if user.created_at else None,
        'employee': {
            'id': employee.id,
            'full_name': employee.full_name,
            'employee_code': employee.employee_code,
        } if employee and not employee.deleted_at else None,
    }
    if temporary_password:
        data['temporary_password'] = temporary_password
    return data


class AccountService:

    @staticmethod
    def list_accounts(organization_id):
        """Every sign-in account of the organization, admins first."""
        users = (
            User.query.filter(
                User.organization_id == organization_id,
                User.deleted_at.is_(None),
            )
            .order_by(User.created_at.desc())
            .all()
        )
        order = {name: i for i, name in enumerate(reversed(ASSIGNABLE_ROLES))}
        users.sort(key=lambda u: order.get(u.role.name.lower() if u.role else '', len(order)))
        return users

    @staticmethod
    def get_account(organization_id, user_id):
        user = User.query.filter_by(
            id=user_id, organization_id=organization_id, deleted_at=None
        ).first()
        if not user:
            raise NotFoundError('Account')
        if user.role and user.role.name.lower() == 'super_admin':
            # Never reachable through an organization, even if one was mis-linked
            raise NotFoundError('Account')
        return user

    @staticmethod
    def create_account(organization_id, data, commit=True):
        """
        Create a sign-in account in the organization. Needs username, email and
        role; the password is either given (8+ characters) or generated and
        returned once. Returns (user, temporary_password or None).
        commit=False only flushes, so the caller can save it together with
        other changes (a new organization and its first admin). Errors carry
        payload['field'] naming the input at fault.
        """
        username = _clean_username(data.get('username'))
        email = _clean_email(data.get('email'))
        role = _role_by_name(data.get('role') or 'org_admin')

        if User.query.filter(db.func.lower(User.username) == username).first():
            raise ConflictError('That username is already taken', payload={'field': 'username'})
        if User.query.filter(db.func.lower(User.email) == email).first():
            raise ConflictError('That email is already used by another account', payload={'field': 'email'})

        temporary_password = None
        if data.get('password'):
            password = _check_password(data['password'])
        else:
            password = temporary_password = _new_temporary_password()

        user = User(
            username=username,
            email=email,
            password_hash=_hash(password),
            role_id=role.id,
            organization_id=organization_id,
            is_active=data.get('login_enabled', True) is not False,
        )
        db.session.add(user)
        if commit:
            db.session.commit()
        else:
            db.session.flush()
        return user, temporary_password

    @staticmethod
    def update_account(user, data, acting_user_id=None, commit=True):
        """
        Change an existing account. Keys left out stay as they are. Callers may
        not change their own role or block their own sign-in. Returns the new
        temporary password when generate_password was asked for, else None.
        """
        try:
            return AccountService._apply_update(user, data, acting_user_id, commit)
        except Exception:
            db.session.rollback()  # never leave half of a rejected edit in the session
            raise

    @staticmethod
    def _apply_update(user, data, acting_user_id, commit):
        is_self = acting_user_id is not None and str(user.id) == str(acting_user_id)

        if 'username' in data:
            username = _clean_username(data['username'])
            if User.query.filter(db.func.lower(User.username) == username, User.id != user.id).first():
                raise ConflictError('That username is already taken', payload={'field': 'username'})
            user.username = username
        if 'email' in data:
            email = _clean_email(data['email'])
            if User.query.filter(db.func.lower(User.email) == email, User.id != user.id).first():
                raise ConflictError('That email is already used by another account', payload={'field': 'email'})
            user.email = email
        if 'role' in data:
            role = _role_by_name(data['role'])
            if is_self and role.id != user.role_id:
                raise ValidationError('You cannot change your own role', payload={'field': 'role'})
            user.role_id = role.id
        if 'login_enabled' in data:
            if is_self and not data['login_enabled']:
                raise ValidationError('You cannot disable your own sign-in', payload={'field': 'login_enabled'})
            user.is_active = bool(data['login_enabled'])

        temporary_password = None
        if data.get('generate_password'):
            temporary_password = _new_temporary_password()
            user.password_hash = _hash(temporary_password)
        elif data.get('password'):
            user.password_hash = _hash(_check_password(data['password']))

        if commit:
            db.session.commit()
        else:
            db.session.flush()
        return temporary_password
