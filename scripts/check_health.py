"""Exit 0 only when HTTP and the application's database probe both succeed."""
import json
import sys
from urllib.error import URLError
from urllib.request import urlopen


def check(url):
    try:
        with urlopen(url, timeout=5) as response:
            healthy = response.status == 200 and json.load(response).get("status") == "ok"
    except (OSError, URLError, ValueError, AttributeError):
        healthy = False
    print("healthy" if healthy else "unhealthy")
    return 0 if healthy else 1


if __name__ == "__main__":
    sys.exit(check(sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000/health/"))
