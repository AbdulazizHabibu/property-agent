"""cPanel Passenger entry point for the FastAPI assistant.

Passenger expects a WSGI callable named ``application``. The log is deliberately
kept beside this file so cPanel users can diagnose a failed import without exposing
details to website visitors.
"""
import traceback
from pathlib import Path


ERROR_LOG = Path(__file__).with_name("passenger_startup_error.log")


def write_error(stage):
    """Write traceback details to a private server file, never to an HTTP reply."""
    with ERROR_LOG.open("a", encoding="utf-8") as log_file:
        log_file.write("\n--- " + stage + " ---\n")
        traceback.print_exc(file=log_file)


try:
    from a2wsgi import ASGIMiddleware
    from service import app
    wrapped_application = ASGIMiddleware(app)
except Exception:
    write_error("Passenger startup failed")

    def application(environ, start_response):
        start_response("500 Internal Server Error", [("Content-Type", "text/plain; charset=utf-8")])
        return [b"The Haven Assistant could not start. Check passenger_startup_error.log."]
else:
    def application(environ, start_response):
        """Capture adapter iteration errors as well as import-time errors."""
        response = None
        try:
            response = wrapped_application(environ, start_response)
            for chunk in response:
                yield chunk
        except Exception:
            write_error("Passenger request failed")
            raise
        finally:
            if response is not None and hasattr(response, "close"):
                response.close()
