from app import db
from flask_login import UserMixin
from werkzeug.security import generate_password_hash, check_password_hash


class User(UserMixin, db.Model):
    __tablename__ = 'user_details'

    name = db.Column(db.String(100))
    login_id = db.Column(db.String(100), unique=True, nullable=False, primary_key=True)
    password_hash = db.Column(db.String(200), nullable=False)
    emp_id = db.Column(db.String(50))
    tower = db.Column(db.String(50))

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)
    
    def get_id(self):
        return str(self.login_id)
