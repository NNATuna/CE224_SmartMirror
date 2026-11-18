"""Access policy shared by control sockets and scoped HTTP links."""
import hashlib
import hmac
import ipaddress
import os
import secrets
import time
from urllib.parse import urlencode
from backend.config import Settings


def is_loopback(address):
    try:
        return ipaddress.ip_address(address).is_loopback
    except ValueError:
        return False

class AccessPolicy:
    def __init__(self, settings=None):
        self.settings = settings or Settings.from_env()
        # Restart revokes previous links unless an explicit persistent signing key is set.
        key = os.getenv('PHOTO_SIGNING_KEY', '')
        if key and len(key) < 32: raise ValueError('PHOTO_SIGNING_KEY must have at least 32 characters')
        self.key = (key or secrets.token_hex(32)).encode()

    def control(self, peer, origin=None, token=''):
        if origin and origin not in self.settings.origins:
            return False
        expected = self.settings.token
        if expected:
            return isinstance(token, str) and hmac.compare_digest(token, expected)
        return is_loopback(peer)

    def signature(self, scope, resource, expires):
        return hmac.new(self.key, f'{scope}\n{resource}\n{expires}'.encode(), hashlib.sha256).hexdigest()

    def link(self, path, scope, resource, ttl=None):
        ttl = int(os.getenv('PHOTO_LINK_TTL', '3600')) if ttl is None else ttl
        expires = int(time.time()) + max(1, min(ttl, 86400))
        return path + '?' + urlencode({'expires': expires, 'signature': self.signature(scope, resource, expires)})

    def verify(self, scope, resource, query):
        try:
            expiry = int(query.get('expires', '0'))
            if not int(time.time()) < expiry <= int(time.time()) + 86400:
                return False
            return hmac.compare_digest(self.signature(scope, resource, expiry), query.get('signature', ''))
        except (ValueError, TypeError):
            return False
