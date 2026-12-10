# Production server for the backend.
#
# One worker, many threads: Socket.IO runs in threading mode and keeps its
# connections in this process, so more workers would split clients across
# processes. Scaling out needs a Socket.IO message queue (Redis) and sticky
# sessions at nginx.
import os

bind = f"0.0.0.0:{os.getenv('PORT', '5001')}"
workers = 1
worker_class = "gthread"
threads = int(os.getenv("GUNICORN_THREADS", "64"))
timeout = int(os.getenv("GUNICORN_TIMEOUT", "120"))   # report downloads can take a while
graceful_timeout = 30
keepalive = 5
accesslog = "-"
errorlog = "-"
loglevel = os.getenv("GUNICORN_LOG_LEVEL", "info")
