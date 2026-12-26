from ipaddress import ip_address
from urllib.parse import urlsplit


def is_public_url(value, *, https_only=False):
    try:
        parsed = urlsplit(value)
    except (TypeError, ValueError):
        return False
    host = parsed.hostname or ""
    if not parsed.netloc or not host or (https_only and parsed.scheme != "https"):
        return False
    if parsed.scheme not in {"http", "https"}:
        return False
    if host == "localhost" or host.endswith((".localhost", ".local", ".test", ".invalid", ".example")):
        return False
    if any(part in host.lower() for part in ("your-host", "your-domain", "example")):
        return False
    try:
        return ip_address(host).is_global
    except ValueError:
        return "." in host
