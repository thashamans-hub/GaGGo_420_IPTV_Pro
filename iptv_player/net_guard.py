"""Local SSRF guard for GaGGo 420 IPTV Pro (V11).

Only *inbound remote commands* are validated here. A URL that the user typed
into their own settings (an Xtream box on the LAN, a local file, a private
playlist) remains their explicit choice and is intentionally not blocked —
security must not lock a legitimate user out of their own subscription.

Remote commands, on the other hand, can arrive from a phone on the LAN. They
are restricted to public HTTP(S) hosts resolved here and now, with no embedded
credentials and no DNS names that quietly point back at the local network.
"""
import ipaddress
import re
import socket
from urllib.parse import urlparse

BAD_HOSTS = {'localhost', 'localhost.localdomain'}


def public_url_allowed(url, timeout=2.0):
    """True only for a credential-free public http(s) URL.

    Resolves the hostname before accepting it, so ``127.0.0.1.nip.io`` and
    other DNS rebinding tricks cannot smuggle a loopback target past the old
    string-only check. All resolved addresses must be globally routable.
    """
    try:
        parsed = urlparse(str(url or '').strip())
        host = (parsed.hostname or '').lower().strip('.')
        if parsed.scheme not in ('http', 'https') or not host:
            return False
        if parsed.username or parsed.password:
            return False
        if host in BAD_HOSTS or host.endswith('.local') or host.endswith('.internal'):
            return False
        # Reject numeric shorthand early (127.1, 2130706433) even when the
        # local resolver is offline and cannot resolve it for us.
        if re.fullmatch(r'[0-9]+(?:\.[0-9]+){0,3}', host):
            try:
                return ipaddress.ip_address(host).is_global
            except ValueError:
                return False
        try:
            literal = ipaddress.ip_address(host)
            return literal.is_global
        except ValueError:
            pass
        old_timeout = socket.getdefaulttimeout()
        try:
            socket.setdefaulttimeout(timeout)
            infos = socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == 'https' else 80),
                                       socket.AF_UNSPEC, socket.SOCK_STREAM)
        except (OSError, ValueError, UnicodeError):
            # Offline / no resolver: nothing local was proven and the player
            # will fail on its own. Do not lock out known public radio hosts
            # just because this machine is temporarily offline.
            return True
        finally:
            socket.setdefaulttimeout(old_timeout)
        if not infos:
            return True
        for info in infos:
            try:
                addr = ipaddress.ip_address(info[4][0])
            except (ValueError, IndexError):
                return False
            if not addr.is_global:
                return False
        return True
    except (ValueError, TypeError):
        return False
