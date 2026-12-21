# Production server for the backend.
#
# Many threads per worker. Socket.IO runs in threading mode and keeps its connections in the
# worker that accepted them, so one worker (the default) needs nothing else. BACKEND_WORKERS > 1
# (GUNICORN_WORKERS here) adds workers that share a Redis Socket.IO message queue and elect one
# leader for the background loops, see app/utils/scaling.py. Clients must use the websocket
# transport (a polling session may land on another worker).
import os

bind = f"0.0.0.0:{os.getenv('PORT', '5001')}"


def _workers():
    try:
        wanted = max(1, int(os.getenv("GUNICORN_WORKERS", "1")))
    except ValueError:
        return 1
    if wanted > 1 and not os.getenv("SOCKETIO_REDIS_URL"):
        print("GUNICORN_WORKERS > 1 needs SOCKETIO_REDIS_URL (Socket.IO events cross workers through "
              "Redis): starting one worker", flush=True)
        os.environ["GUNICORN_WORKERS"] = "1"  # the app reads it too: no queue, no leader election
        return 1
    return wanted


workers = _workers()
worker_class = "gthread"
threads = int(os.getenv("GUNICORN_THREADS", "64"))
timeout = int(os.getenv("GUNICORN_TIMEOUT", "120"))   # report downloads can take a while
graceful_timeout = 30
keepalive = 5
accesslog = "-"
errorlog = "-"
loglevel = os.getenv("GUNICORN_LOG_LEVEL", "info")
