"""Keeps website research on the public internet.

A page can link or redirect to http://192.168.1.1 or to a cloud metadata
address. Every URL the crawler visits is resolved and checked first.
"""

import ipaddress
import socket
from urllib.parse import urlparse


class UnsafeURLError(ValueError):
    pass


def check_public_url(url: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise UnsafeURLError(f"Not a website address: {url}")
    if parsed.username or parsed.password:
        raise UnsafeURLError("Website addresses can't carry a username or password")
    try:
        answers = socket.getaddrinfo(parsed.hostname, parsed.port or 443,
                                     type=socket.SOCK_STREAM)
    except OSError as e:
        raise UnsafeURLError(f"Could not look up {parsed.hostname}") from e
    for answer in answers:
        ip = ipaddress.ip_address(answer[4][0].split("%")[0])
        if not ip.is_global or ip.is_multicast or ip.is_reserved:
            raise UnsafeURLError(f"{parsed.hostname} is not on the public internet")
