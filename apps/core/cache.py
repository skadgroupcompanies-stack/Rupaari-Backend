"""A Redis cache that never takes the website down.

If Redis cannot be reached (wrong REDIS_URL, service asleep, outage), reads behave as "nothing cached" and
writes are skipped, so browsing, the contact form and the newsletter keep working. Things that need the cache
to remember something between requests (login codes, rate limits) do not work until Redis is back.
"""

import logging

from django.core.cache.backends.redis import RedisCache

logger = logging.getLogger(__name__)


def _guard(default):
    def wrap(fn):
        def inner(self, *args, **kwargs):
            try:
                return fn(self, *args, **kwargs)
            except Exception as exc:  # noqa: BLE001 - any Redis/network error
                logger.warning("Cache unavailable (%s): %s", fn.__name__, exc)
                return default

        inner.__name__ = fn.__name__
        return inner

    return wrap


class ResilientRedisCache(RedisCache):
    def get(self, key, default=None, version=None):
        try:
            return super().get(key, default, version)
        except Exception as exc:  # noqa: BLE001 - any Redis/network error
            logger.warning("Cache unavailable (get): %s", exc)
            return default

    @_guard(None)
    def set(self, key, value, timeout=None, version=None):
        return super().set(key, value, timeout, version)

    @_guard(True)
    def add(self, key, value, timeout=None, version=None):
        return super().add(key, value, timeout, version)

    @_guard(False)
    def delete(self, key, version=None):
        return super().delete(key, version)

    @_guard({})
    def get_many(self, keys, version=None):
        return super().get_many(keys, version)

    @_guard([])
    def set_many(self, data, timeout=None, version=None):
        return super().set_many(data, timeout, version)

    @_guard(False)
    def has_key(self, key, version=None):
        return super().has_key(key, version)
