from flask import Blueprint

bp = Blueprint('kiosk_bp', __name__, url_prefix='/api/v2/kiosk')

from . import routes
