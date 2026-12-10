from flask import render_template, request, send_from_directory, Blueprint
from app import socketio
from app.redis_client import redis_client
from werkzeug.utils import secure_filename
import os, json
from app.config import redis_client, SECRET_KEY

main = Blueprint('main', __name__)
UPLOAD_FOLDER = 'app/static/alert_images'
os.makedirs(UPLOAD_FOLDER, exist_ok=True)

ALERT_LIST_KEY = "recent_alerts"
MAX_ALERTS = 100

@main.route('/')
def index():
    alerts = [json.loads(a) for a in redis_client.lrange(ALERT_LIST_KEY, 0, -1)]
    return render_template("alerts.html", alerts=alerts)

@main.route('/alert_images/<filename>')
def alert_image(filename):
    return send_from_directory(UPLOAD_FOLDER, filename)

@main.route('/notify_alert', methods=['POST'])
def notify_alert():
    data = request.form.to_dict()
    image_file = request.files.get("image")

    # Save image
    if image_file:
        filename = secure_filename(f"{data['image_id']}.jpg")
        save_path = os.path.join(UPLOAD_FOLDER, filename)
        image_file.save(save_path)
        image_url = f"/alert_images/{filename}"
    else:
        image_url = None

    results = json.loads(data["results"])
    

    results_raw = request.form.get("results")
    try:
        results = json.loads(results_raw) if results_raw else []
    except json.JSONDecodeError:
        results = []

    status = results[0].get("status", "Unknown") if results and isinstance(results, list) else "Unknown"


    alert = {
        "visitor_id": data["visitor_id"],
        "cam_id": data["cam_id"],
        "image_id": data["image_id"],
        "status": status,
        "timestamp": data["timestamp"],
        "image_url": image_url
    }

    redis_client.lpush(ALERT_LIST_KEY, json.dumps(alert))
    redis_client.ltrim(ALERT_LIST_KEY, 0, MAX_ALERTS - 1)

    socketio.emit('new_alert', alert)
    return {'status': 'received'}, 200

