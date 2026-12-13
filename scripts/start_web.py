"""Start the container with its migrations, static assets and WSGI server."""

import os
from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

import django
from django.core.management import call_command
from django.core.wsgi import get_wsgi_application
from waitress import serve


def main():
    port = int(os.getenv("PORT", "8000"))
    if not 1 <= port <= 65535:
        raise ValueError("PORT must be between 1 and 65535.")

    django.setup()
    call_command("migrate", interactive=False)
    call_command("collectstatic", interactive=False)

    proxy_options = {}
    if os.getenv("RENDER", "").lower() == "true":
        proxy_options = {
            "trusted_proxy": "*",
            "trusted_proxy_headers": {"x-forwarded-proto"},
        }

    serve(
        get_wsgi_application(),
        host="0.0.0.0",
        port=port,
        threads=4,
        **proxy_options,
    )


if __name__ == "__main__":
    main()
