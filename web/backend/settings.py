"""Dashboard settings; do not load or inspect trading credentials."""
from dataclasses import dataclass
from pathlib import Path
import ipaddress
import os
from urllib.parse import urlsplit


@dataclass(frozen=True)
class Settings:
    origin: str
    state: Path
    dist: Path
    idle_seconds: int = 1800
    absolute_seconds: int = 28800
    control_enabled: bool = False
    require_mfa: bool = False

    def __post_init__(self):
        try:
            url = urlsplit(self.origin)
            host = url.hostname
            port = url.port
            loopback = host == "localhost" or (host is not None and
                       _is_loopback(host))
            if (not host or url.username or url.password or url.path or url.query or
                    url.fragment or self.origin != f"{url.scheme}://{url.netloc}" or
                    url.scheme not in ("http", "https") or
                    (url.scheme == "http" and not loopback) or
                    (port is not None and not 1 <= port <= 65535)):
                raise ValueError
        except ValueError:
            raise ValueError("Invalid dashboard origin; require HTTPS or local SSH tunnel.") from None
        if not self.state.is_absolute() or not self.dist.is_absolute():
            raise ValueError("Dashboard state and frontend paths must be absolute.")
        if not 60 <= self.idle_seconds <= self.absolute_seconds <= 86400:
            raise ValueError("Invalid session expiration policy.")

    @property
    def host(self):
        return urlsplit(self.origin).hostname

    @property
    def secure(self):
        return self.origin.startswith("https://")

    @property
    def cookie(self):
        return "__Host-bot_session" if self.secure else "bot_local_session"

    @classmethod
    def from_env(cls):
        flag = os.environ.get("DASHBOARD_CONTROL", "0")
        mfa = os.environ.get("DASHBOARD_REQUIRE_MFA", "1" if flag=="1" or os.environ["DASHBOARD_ORIGIN"].startswith("https://") else "0")
        if mfa not in ("0", "1"):
            raise ValueError("DASHBOARD_REQUIRE_MFA must be 0 or 1")
        if flag not in ("0", "1"):
            raise ValueError("DASHBOARD_CONTROL must be 0 or 1")
        return cls(os.environ["DASHBOARD_ORIGIN"], Path(os.environ["DASHBOARD_STATE_DIR"]),
                   Path(__file__).resolve().parents[1] / "frontend" / "dist", control_enabled=flag=="1", require_mfa=mfa=="1")


def _is_loopback(host):
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False
