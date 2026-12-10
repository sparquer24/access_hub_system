from flask import Blueprint, render_template, redirect, request, flash, session, url_for
from flask_login import login_user, logout_user, login_required
from app.models.user import User
from app import db

auth_bp = Blueprint('auth', __name__)

@auth_bp.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        login_id = request.form.get('login_id')
        password = request.form.get('password')

        user = User.query.filter_by(login_id=login_id).first()
        if user and user.check_password(password):
            login_user(user)
            return redirect(url_for('main.home'))
        flash("Invalid credentials", "error")
    return render_template('login.html')


@auth_bp.route('/logout')
@login_required
def logout():
    logout_user()
    return redirect(url_for('auth.login'))


@auth_bp.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        name = request.form.get('name')
        login_id = request.form.get('login_id')
        emp_id = request.form.get('emp_id')
        tower = request.form.get('tower')
        password = request.form.get('password')
        confirm_password = request.form.get('confirm_password')

        if password != confirm_password:
            flash("Passwords do not match", "error")
            return redirect(url_for('auth.register'))
        
        existing_user = User.query.filter_by(login_id=login_id).first()
        if existing_user:
            flash("Login ID already exists", "error")
            return redirect(url_for('auth.login'))

        new_user = User(
            name=name,
            login_id=login_id,
            emp_id=emp_id,
            tower=tower
        )

        new_user.set_password(password)

        db.session.add(new_user)
        db.session.commit()

        flash("Registration successful")
        return redirect(url_for('auth.login'))
    
    return render_template('register.html')