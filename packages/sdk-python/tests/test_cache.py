from fencepost.cache import BoundedTTLCache


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def test_set_get_within_ttl():
    clock = FakeClock()
    cache = BoundedTTLCache(clock=clock)
    cache.set("k", "v", ttl=30)
    clock.now += 29
    assert cache.get("k") == "v"


def test_expiry():
    clock = FakeClock()
    cache = BoundedTTLCache(clock=clock)
    cache.set("k", "v", ttl=30)
    clock.now += 31
    assert cache.get("k") is None


def test_zero_ttl_is_not_cached():
    cache = BoundedTTLCache()
    cache.set("k", "v", ttl=0)
    assert cache.get("k") is None


def test_bound_evicts_oldest():
    clock = FakeClock()
    cache = BoundedTTLCache(max_size=3, clock=clock)
    for i in range(5):
        cache.set(f"k{i}", i, ttl=100)
    assert len(cache) == 3
    assert cache.get("k0") is None
    assert cache.get("k1") is None
    assert cache.get("k4") == 4


def test_overwrite_refreshes_position():
    clock = FakeClock()
    cache = BoundedTTLCache(max_size=2, clock=clock)
    cache.set("a", 1, ttl=100)
    cache.set("b", 2, ttl=100)
    cache.set("a", 3, ttl=100)  # re-insert: "a" becomes newest
    cache.set("c", 4, ttl=100)  # evicts "b"
    assert cache.get("b") is None
    assert cache.get("a") == 3
    assert cache.get("c") == 4
