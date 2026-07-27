import ipaddress
import socket
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit


def validate_public_url(url: str, resolver=socket.getaddrinfo) -> str:
    value = url.strip()
    parsed = urlsplit(value)
    if (
        parsed.scheme not in {"http", "https"}
        or not parsed.hostname
        or parsed.username
        or parsed.password
    ):
        raise ValueError("Only public HTTP(S) URLs are supported")
    hostname = parsed.hostname.rstrip(".").lower()
    if hostname == "localhost" or hostname.endswith(".localhost"):
        raise ValueError("Only public HTTP(S) URLs are supported")
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    try:
        addresses = resolver(hostname, port, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise ValueError("URL host could not be resolved") from exc
    if not addresses:
        raise ValueError("URL host could not be resolved")
    for address in addresses:
        ip = ipaddress.ip_address(address[4][0])
        if not ip.is_global:
            raise ValueError("Only public network targets are supported")
    return urlunsplit((parsed.scheme, parsed.netloc, parsed.path or "/", parsed.query, ""))


def validate_download_range(
    start: float | None,
    end: float | None,
    duration: float | None,
    end_at_media_end: bool = False,
) -> tuple[float | None, float | None]:
    if end_at_media_end:
        if start is None or end is not None:
            raise ValueError(
                "Open-ended range requires a start time and no end time"
            )
        start_value = float(start)
        if start_value < 0:
            raise ValueError("Download range start must be nonnegative")
        if duration is not None and start_value >= duration:
            raise ValueError("Download range starts at or after media end")
        return start_value, None
    if start is None and end is None:
        return None, None
    if start is None or end is None:
        raise ValueError("Both start and end times are required")
    start_value, end_value = float(start), float(end)
    if start_value < 0 or end_value <= start_value:
        raise ValueError("Download range must satisfy 0 <= start < end")
    if duration is not None and end_value > duration + 0.001:
        raise ValueError("Download range exceeds media duration")
    return start_value, end_value


def ensure_output_path(downloads_dir: Path, candidate: Path) -> Path:
    root = downloads_dir.resolve()
    resolved = candidate.resolve()
    if not resolved.is_relative_to(root) or not resolved.exists() or not resolved.is_file():
        raise ValueError("Download output is outside the configured directory")
    return resolved
