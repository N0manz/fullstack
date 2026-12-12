import os

bind = "0.0.0.0:8000"
workers = int(os.getenv("WEB_WORKERS", "2"))
worker_class = "gthread"
threads = int(os.getenv("WEB_THREADS", "4"))
# A manual parser run is bounded by HH_MAX_SECONDS (150 seconds by default).
timeout = 240
graceful_timeout = 30
max_requests = 1000
max_requests_jitter = 100
worker_tmp_dir = "/tmp"
accesslog = "-"
errorlog = "-"
capture_output = True
# Lifecycle is managed by Compose; no home-directory control socket is needed.
control_socket_disable = True
# HTTPS headers are handled explicitly by Django behind the unpublished proxy port.
secure_scheme_headers = {}
