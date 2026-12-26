"""Records every outside connection this process makes, and can block them.

Python raises an audit event before a socket connects or a name is looked up,
so this sees traffic from any library, not just our own code. Local addresses
(Ollama, the dashboard) are allowed and not recorded. In offline mode
everything else raises OfflineError before a packet leaves.

Child processes (Scrapy, the Playwright browser) have their own sockets, so
the research module checks offline mode itself before starting one.
"""

import ipaddress
import sys
import threading
import time
from collections import deque

_events: deque = deque(maxlen=500)
_lock = threading.Lock()
_installed = False
_offline = False


class OfflineError(OSError):
    pass


def is_local(host) -> bool:
    if isinstance(host, bytes):
        host = host.decode("ascii", "replace")
    if host in (None, "", "localhost"):
        return True
    try:
        ip = ipaddress.ip_address(str(host).split("%")[0])
    except ValueError:
        return False
    return ip.is_loopback or ip.is_private or ip.is_unspecified


def _hook(event, args):
    if event == "socket.connect":
        address = args[1]
        host = address[0] if isinstance(address, tuple) else None
    elif event == "socket.getaddrinfo":
        host = args[0]
    else:
        return
    if is_local(host):
        return
    name = host.decode("ascii", "replace") if isinstance(host, bytes) else str(host)
    with _lock:
        _events.append({"at": time.strftime("%Y-%m-%d %H:%M:%S"), "host": name,
                        "kind": event.split(".")[1], "blocked": _offline})
    if _offline:
        raise OfflineError(f"offline mode blocked a connection to {name}")


def install() -> None:
    global _installed
    if not _installed:
        sys.addaudithook(_hook)
        _installed = True


def set_offline(value: bool) -> None:
    global _offline
    _offline = bool(value)


def offline() -> bool:
    return _offline


def events() -> list[dict]:
    with _lock:
        return list(_events)


def clear() -> None:
    with _lock:
        _events.clear()
