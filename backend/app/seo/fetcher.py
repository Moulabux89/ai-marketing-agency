"""Fetches one public web page safely.

The server must never be tricked into reading private addresses (the owner's
network, cloud metadata, localhost). So every address is checked before the
request, again after every redirect, and once more against the address we
actually connected to.
"""
import ipaddress
import socket
import time
from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit

import httpx

USER_AGENT = "AIMarketingAgencyBot/0.1 (website audit requested by the site owner)"
ALLOWED_PORTS = {80, 443}  # tests add their local server's port here
MAX_BYTES = 1_000_000
TIMEOUT_SECONDS = 10
MAX_REDIRECTS = 3


class FetchError(Exception):
    """The page could not be fetched; trying again later may help."""


class BlockedUrl(FetchError):
    """The address is not allowed. Trying again will never help."""


@dataclass
class Fetched:
    url: str  # final address after redirects
    status: int
    content_type: str
    text: str
    elapsed_ms: int
    truncated: bool


def is_blocked_ip(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if ip.version == 6 and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return not ip.is_global  # private, loopback, link-local, reserved, shared ranges


def _reject_disguised_ip(host: str) -> None:
    """Block numbers like 2130706433 or 0x7f.1 that some systems read as an IP address.

    Real domain names never end in a purely numeric part, and different operating
    systems read these forms differently, so we refuse them before any lookup.
    """
    try:
        ipaddress.ip_address(host)
        return  # a normal IP address; it is checked after the lookup
    except ValueError:
        pass
    last = host.rstrip(".").rsplit(".", 1)[-1].lower()
    if last.isdigit() or last.startswith("0x"):
        raise BlockedUrl("Addresses written as numbers are not allowed")


def _check_url(url: str) -> None:
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https"):
        raise BlockedUrl("Only http and https addresses can be audited")
    if parts.username or parts.password:
        raise BlockedUrl("Addresses with a username or password are not allowed")
    try:
        host, port = parts.hostname, parts.port or (443 if parts.scheme == "https" else 80)
    except ValueError:
        raise BlockedUrl("The web address is not valid")
    if not host:
        raise BlockedUrl("The web address is not valid")
    if port not in ALLOWED_PORTS:
        raise BlockedUrl("Only the standard web ports (80, 443) are allowed")
    _reject_disguised_ip(host)
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except socket.gaierror:
        raise FetchError("The domain name was not found")
    for info in infos:
        if is_blocked_ip(ipaddress.ip_address(info[4][0])):
            raise BlockedUrl("This address points to a private or internal network, "
                             "so it cannot be audited")


def fetch(url: str, *, html_only: bool = True, max_bytes: int = MAX_BYTES) -> Fetched:
    current = url
    for _ in range(MAX_REDIRECTS + 1):
        _check_url(current)
        started = time.monotonic()
        try:
            # trust_env=False: ignore proxy settings from the environment
            with httpx.Client(timeout=TIMEOUT_SECONDS, trust_env=False, follow_redirects=False,
                              headers={"User-Agent": USER_AGENT, "Accept": "text/html,*/*;q=0.5"}
                              ) as client, client.stream("GET", current) as response:
                stream = response.extensions.get("network_stream")
                peer = stream.get_extra_info("server_addr") if stream else None
                if peer and is_blocked_ip(ipaddress.ip_address(peer[0])):
                    raise BlockedUrl("This address points to a private or internal network, "
                                     "so it cannot be audited")
                if response.is_redirect and response.headers.get("location"):
                    current = urljoin(current, response.headers["location"])
                    continue
                content_type = response.headers.get("content-type", "").split(";")[0].strip().lower()
                if html_only and content_type not in ("text/html", "application/xhtml+xml"):
                    raise FetchError(f"The address did not return a web page ({content_type or 'unknown type'})")
                body, truncated = bytearray(), False
                for chunk in response.iter_bytes():
                    body += chunk
                    if len(body) > max_bytes:
                        body, truncated = body[:max_bytes], True
                        break
                    if time.monotonic() - started > TIMEOUT_SECONDS * 2:
                        raise FetchError("The website was too slow to download")
                text = bytes(body).decode(response.encoding or "utf-8", errors="replace")
                return Fetched(current, response.status_code, content_type, text,
                               round((time.monotonic() - started) * 1000), truncated)
        except httpx.TimeoutException:
            raise FetchError("The website took too long to answer")
        except httpx.HTTPError:
            raise FetchError("Could not connect to the website")
    raise FetchError("The website redirected too many times")
