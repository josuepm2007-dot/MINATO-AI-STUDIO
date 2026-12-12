from urllib.parse import urlparse

LOCAL_LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}


def is_local_loopback_url(url):
    parsed = urlparse(str(url or "").strip())
    return (parsed.hostname or "").lower() in LOCAL_LOOPBACK_HOSTS


def validate_endpoint_url(url):
    cleaned = str(url or "").strip()
    parsed = urlparse(cleaned)
    if not parsed.netloc:
        raise ValueError("El endpoint debe utilizar HTTPS.")
    if parsed.scheme == "https":
        return cleaned
    if parsed.scheme == "http" and (parsed.hostname or "").lower() in LOCAL_LOOPBACK_HOSTS:
        return cleaned
    raise ValueError("El endpoint debe utilizar HTTPS.")
