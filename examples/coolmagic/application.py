"""This module provides the WSGI application.

The WSGI middlewares are applied in the `make_app` factory function that
automatically wraps the application within the require middlewares. Per
default only the `SharedDataMiddleware` is applied.

The application supports content-negotiated error responses: API clients
that send an ``Accept: application/json`` header will receive JSON error
bodies instead of the default HTML pages.  Error pages use proper HTML5
document structure with quoted attributes for standards compliance.
"""
import logging
from os import listdir
from os import path

from werkzeug.exceptions import HTTPException
from werkzeug.exceptions import NotFound
from werkzeug.middleware.shared_data import SharedDataMiddleware
from werkzeug.routing import Map
from werkzeug.routing import RequestRedirect
from werkzeug.routing import Rule

from .utils import local_manager
from .utils import Request
from .utils import Response

logger = logging.getLogger("coolmagic")


class CoolMagicApplication:
    """
    The application class. It's passed a directory with configuration values.

    :param config: A dictionary of configuration values.  Recognised keys:

        ``json_errors``
            When *True* (the default), error responses honour the client's
            ``Accept`` header and may return JSON instead of HTML.
    """

    def __init__(self, config):
        self.config = config
        self.json_errors = config.get("json_errors", True)

        for fn in listdir(path.join(path.dirname(__file__), "views")):
            if fn.endswith(".py") and fn != "__init__.py":
                __import__(f"coolmagic.views.{fn[:-3]}")

        from coolmagic.utils import exported_views

        rules = [
            # url for shared data. this will always be unmatched
            # because either the middleware or the webserver
            # handles that request first.
            Rule("/public/<path:file>", endpoint="shared_data")
        ]
        self.views = {}
        for endpoint, (func, rule, extra) in exported_views.items():
            if rule is not None:
                rules.append(Rule(rule, endpoint=endpoint, **extra))
            self.views[endpoint] = func
        self.url_map = Map(rules)

    def _handle_error(self, exc, environ):
        """Build an error response, respecting content negotiation when
        ``json_errors`` is enabled.  When disabled, the environ is *not*
        forwarded so ``HTTPException`` always falls back to its HTML body.

        Attaches request context (method, path) to the exception for
        improved debugging and log output.
        """
        exc.context["method"] = environ.get("REQUEST_METHOD", "")
        exc.context["path"] = environ.get("PATH_INFO", "")
        logger.debug("HTTP error: %s", exc)
        if self.json_errors:
            return exc.get_response(environ)
        return exc.get_response()

    def __call__(self, environ, start_response):
        urls = self.url_map.bind_to_environ(environ)
        req = Request(environ, urls)
        try:
            endpoint, args = urls.match(req.path)
            resp = self.views[endpoint](**args)
        except NotFound:
            resp = self.views["static.not_found"]()
            if isinstance(resp, Response):
                resp.headers.setdefault(
                    "Content-Type", "text/html; charset=utf-8"
                )
        except (HTTPException, RequestRedirect) as e:
            resp = self._handle_error(e, environ)
        return resp(environ, start_response)


def make_app(config=None):
    """
    Factory function that creates a new `CoolmagicApplication`
    object. Optional WSGI middlewares should be applied here.

    :param config: Optional dict of configuration values.  Supports:

        ``json_errors``
            Enable content-negotiated JSON error pages (default *True*).
    """
    config = config or {}
    app = CoolMagicApplication(config)

    # static stuff
    app = SharedDataMiddleware(
        app, {"/public": path.join(path.dirname(__file__), "public")}
    )

    # clean up locals
    app = local_manager.make_middleware(app)

    return app
