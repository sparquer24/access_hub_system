#!/usr/bin/env python
"""
Management script for database operations and seeding.
"""
import os

import click
from flask.cli import FlaskGroup
from app import create_app
from app.extensions import db


def create_cli_app():
    """Create Flask app for CLI"""
    # The server's background jobs (camera health sweep, Razorpay payment sync) have no
    # place in a one-off command, and an open query of theirs could block reset-db.
    os.environ['CAMERA_HEALTH_SWEEP_SECONDS'] = '0'
    os.environ['EVENT_PAYMENT_SYNC_SECONDS'] = '0'
    return create_app()


@click.group(cls=FlaskGroup, create_app=create_cli_app)
def cli():
    """Management script for VMS application"""
    pass


@cli.command()
def init_db():
    """Create or update every table by running the migrations (same as `flask db upgrade`)"""
    # Not db.create_all(): it cannot build this schema (a legacy model's foreign key points
    # at visitor_details, which only the migrations create), and tables it made would carry
    # no alembic version, so every later `flask db upgrade` would fail on them.
    from flask_migrate import upgrade
    upgrade()
    click.echo("✅ Database tables are up to date")


@cli.command()
def seed_roles():
    """Seed default roles and permissions"""
    from app.seeds.seed_master_data import create_roles
    create_roles()
    db.session.commit()


@cli.command()
def seed_super_admin():
    """Seed default super admin"""
    # Note: seed_master_data creates users and employees including admins
    from app.seeds.seed_master_data import seed_all_master_data
    seed_all_master_data()


@cli.command()
def seed_sparquer():
    """Seed primary organization (India IT Park)"""
    from app.seeds.seed_master_data import seed_all_master_data
    seed_all_master_data()


@cli.command()
def seed_all():
    """Run master data seeding"""
    from app.seeds.seed_master_data import seed_all_master_data
    seed_all_master_data()


@cli.command()
@click.option('--org', 'org_name', default='nikki', show_default=True,
              help='Organization name (case does not matter)')
@click.option('--in-camera', 'check_in_camera', default='Main Gate Check-In Cam',
              show_default=True, help='Name of the check-in (ENTRY) camera')
@click.option('--out-camera', 'check_out_camera', default='Main Gate Check-Out Cam',
              show_default=True, help='Name of the check-out (EXIT) camera')
def seed_crossing_geometry(org_name, check_in_camera, check_out_camera):
    """Seed/update only crossing_geometry (lines, inside/outside areas, test walks)"""
    from app.seeds.seed_crossing_geometry import seed_crossing_geometry as _run
    if not _run(org_name, check_in_camera, check_out_camera):
        raise SystemExit(1)


@cli.command()
@click.option('--email', prompt=True, help='Super admin email')
@click.option('--username', prompt=True, help='Super admin username')
@click.option('--password', prompt=True, hide_input=True, confirmation_prompt=True, help='Super admin password')
def create_superadmin(email, username, password):
    """Create a custom super admin user"""
    from app.models import User, Role
    from werkzeug.security import generate_password_hash
    
    # Get super_admin role
    role = Role.query.filter_by(name='super_admin').first()
    if not role:
        click.echo("❌ Error: super_admin role not found. Run 'seed_roles' first.")
        return
    
    # Check if user exists
    if User.query.filter_by(email=email).first():
        click.echo(f"❌ Error: User with email {email} already exists")
        return
    
    if User.query.filter_by(username=username).first():
        click.echo(f"❌ Error: User with username {username} already exists")
        return
    
    # Create super admin
    password_hash = generate_password_hash(password)
    user = User(
        email=email,
        username=username,
        password_hash=password_hash,
        role_id=role.id,
        organization_id=None,  # Super admin has no organization
        is_active=True
    )
    
    db.session.add(user)
    db.session.commit()
    
    click.echo(f"✅ Super admin created successfully!")
    click.echo(f"   Email: {email}")
    click.echo(f"   Username: {username}")


@cli.command()
def reset_db():
    """Delete everything in the database and rebuild it from the migrations (USE WITH CAUTION!)"""
    if click.confirm('⚠️  This will delete all data. Are you sure?'):
        from flask_migrate import upgrade
        from sqlalchemy import text
        # The whole public schema, not db.drop_all(): that only knows the model tables and
        # would leave alembic_version and the migration-only tables behind.
        db.session.execute(text("DROP SCHEMA public CASCADE"))
        db.session.execute(text("CREATE SCHEMA public"))
        db.session.execute(text("GRANT ALL ON SCHEMA public TO CURRENT_USER"))
        db.session.commit()
        db.session.remove()
        db.engine.dispose()
        upgrade()
        click.echo("✅ Database reset successfully (run the seed next)")
    else:
        click.echo("Operation cancelled")


if __name__ == '__main__':
    cli()