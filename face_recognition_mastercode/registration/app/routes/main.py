from flask import Blueprint, render_template, redirect, request, url_for, session, jsonify, current_app
from flask_login import login_required, current_user
from app.utils.celery_worker import process_capture_task
from app.models.visitor import RegistrationDetails, AccessLog
from datetime import datetime, timezone
from app import db, csrf
import av
import os
import io
import base64
from PIL import Image
import glob
import time, base64
from PIL import Image

FRAME_STORAGE_PATH = "app/static/frames"

main_bp = Blueprint('main', __name__)


@main_bp.route('/home', methods=['GET', 'POST'])
@login_required
def home():
    if request.method == 'POST':
        aadhar = request.form.get('aadharcard')
        registration = RegistrationDetails.query.filter_by(aadharcard=aadhar).first()

        if registration:
            session['aadharcard'] = aadhar
            session['match_found'] = True
            return redirect(url_for('main.show_face'))
        else:
            session['aadharcard'] = aadhar
            session['match_found'] = False
            return redirect(url_for('main.capture_video'))

    return render_template('home.html')


@main_bp.route('/show_face')
@login_required
def show_face():
    aadhar = session.get('aadharcard')
    frame_dir = os.path.join(FRAME_STORAGE_PATH, aadhar)

    if not os.path.isdir(frame_dir):
        return "No frames directory found", 404

    # Sort the jpg frames and get the middle one
    frame_paths = sorted(glob.glob(os.path.join(frame_dir, "*.jpg")))
    if not frame_paths:
        return "No frames found", 404
    middle_index = len(frame_paths) // 2
    middle_frame_path = frame_paths[middle_index]

    # Convert to relative path if serving from static/
    image_path = os.path.relpath(middle_frame_path, os.path.join("app", "static"))

    return render_template('verify_face.html', image_path=url_for('static', filename=image_path))



@main_bp.route('/capture_video', methods=['GET', 'POST'])
@login_required
@csrf.exempt
def capture_video():
    if request.method == 'POST':
        video = request.files.get('video')
        aadhar = session.get('aadharcard')

        if not video:
            return jsonify({"error": "Missing video", "success": False}), 400

        try:
            video_bytes = video.read()
            container = av.open(io.BytesIO(video_bytes))

            # Save frames to disk (JPEG) and prepare high-quality image bytes for Celery (PNG base64)
            frame_output_dir = os.path.join(FRAME_STORAGE_PATH, aadhar)
            os.makedirs(frame_output_dir, exist_ok=True)

            encoded_frames = []
            frame_count = 0

            for frame in container.decode(video=0):
                img_array = frame.to_ndarray(format="rgb24")
                img = Image.fromarray(img_array)

                # Save JPEG to disk
                jpg_path = os.path.join(frame_output_dir, f"{frame_count}.jpg")
                img.save(jpg_path, format='JPEG')
                print(f"Saved frame {frame_count} as {jpg_path}")

                # Convert image to PNG bytes and base64 encode
                img_byte_arr = io.BytesIO()
                img.save(img_byte_arr, format='PNG')  # Lossless
                base64_encoded = base64.b64encode(img_byte_arr.getvalue()).decode('utf-8')
                encoded_frames.append(base64_encoded)

                frame_count += 1

            if frame_count == 0:
                return jsonify({"error": "No frames extracted", "success": False}), 400

        except Exception as e:
            return jsonify({"error": f"Frame extraction failed: {str(e)}", "success": False}), 500

        # Send encoded image bytes to Celery
        task_data = {
            "aadharcard": aadhar,
            "uploaded_by": current_user.name,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "frames": encoded_frames
        }
        process_capture_task.delay(task_data)

        return redirect(url_for('main.capture_secondary'))

    return render_template('capture_video.html')


@main_bp.route('/capture_secondary', methods=['GET', 'POST'])
@login_required
def capture_secondary():
    aadhar = session.get('aadharcard')
    match_found = session.get('match_found')

    reg = None
    if match_found:
        reg = RegistrationDetails.query.filter_by(aadharcard=aadhar).first()

    if request.method == 'POST':
        name = request.form.get('name')
        phone = request.form.get('phonenumber')
        location = request.form.get('location')
        tower = request.form.get('tower')
        floor = request.form.get('floor')
        purpose = request.form.get('purpose')
        whom = request.form.get('whom')

        timestamp = datetime.now(timezone.utc)

        if match_found and reg:
            reg.name = name
            reg.phonenumber = phone
            reg.location = location
            reg.latest_entry_timestamp = timestamp
        else:
            reg = RegistrationDetails(
                aadharcard=aadhar,
                name=name,
                phonenumber=phone,
                location=location,
                initial_entry_timestamp=timestamp,
                latest_entry_timestamp=timestamp,
                restricted=False
            )
            db.session.add(reg)

        access_log = AccessLog(
            aadharcard=aadhar,
            access_date=timestamp.date(),
            tower=tower,
            floor=int(floor),
            purpose=purpose,
            whom=whom,
            timestamp=timestamp.time(),
            phonenumber=phone,
            location=location
        )

        db.session.add(access_log)
        db.session.commit()

        return redirect(url_for('main.review'))

    return render_template('capture_secondary.html', match_found=match_found, reg=reg)


@main_bp.route('/review', methods=['GET'])
@login_required
def review():
    aadhar = session.get('aadharcard')
    reg = RegistrationDetails.query.filter_by(aadharcard=aadhar).first()

    # Order by access_date and timestamp to get the latest log
    latest_log = AccessLog.query.filter_by(aadharcard=aadhar).order_by(AccessLog.access_date.desc(), AccessLog.timestamp.desc()).first()

    # Find all saved frames for this aadhar
    frame_dir = os.path.join(FRAME_STORAGE_PATH, aadhar)

    # Sort the jpg frames and get the middle one
    frame_paths = sorted(glob.glob(os.path.join(frame_dir, "*.jpg")))
    middle_index = len(frame_paths) // 2
    middle_frame_path = frame_paths[middle_index]

    # Convert to relative path if serving from static/
    image_path = os.path.relpath(middle_frame_path, os.path.join("app", "static"))

    return render_template('review.html', registration=reg, access=latest_log, image_path=url_for('static', filename=image_path))
