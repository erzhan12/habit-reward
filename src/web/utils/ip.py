"""Client IP address of a request."""


def parse_ip_address(request) -> str:
    """Return the client IP (``REMOTE_ADDR``), or ``"unknown"`` if there is none.

    Behind a reverse proxy uvicorn has already replaced the proxy's address with
    the one from X-Forwarded-For, for the peers listed in ``FORWARDED_ALLOW_IPS``.
    Do not read the header here: a client can send any value.

    Args:
        request: Django HttpRequest (or any object with a ``.META`` dict).
    """
    return request.META.get("REMOTE_ADDR", "unknown")
