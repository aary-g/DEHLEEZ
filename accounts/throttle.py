"""Slow down password guessing by counting failed sign-ins in the shared cache."""

import hashlib

from django.conf import settings
from django.core.cache import cache

WINDOW_SECONDS = 15 * 60
# The first limit stops one attacker. The second, higher one stops many addresses working
# together, while making it harder for a stranger to lock the owner out.
MAX_PER_ADDRESS = 10
MAX_PER_ACCOUNT = 50


def client_ip(request):
    """The visitor's address. X-Forwarded-For is trusted only as far as our own proxies."""
    count = settings.TRUSTED_PROXY_COUNT
    forwarded = request.headers.get("X-Forwarded-For", "").split(",")
    if count and len(forwarded) >= count:
        return forwarded[-count].strip()
    return request.META.get("REMOTE_ADDR", "")


def _limits(request, email):
    email = email.strip().lower()
    return {
        _key(email, client_ip(request)): MAX_PER_ADDRESS,
        _key(email): MAX_PER_ACCOUNT,
    }


def _key(*parts):
    return "sign-in:" + hashlib.sha256("\n".join(parts).encode()).hexdigest()


def is_blocked(request, email):
    return any(cache.get(key, 0) >= limit for key, limit in _limits(request, email).items())


def record_failure(request, email):
    for key in _limits(request, email):
        cache.set(key, cache.get(key, 0) + 1, WINDOW_SECONDS)


def reset(request, email):
    cache.delete_many(_limits(request, email))
