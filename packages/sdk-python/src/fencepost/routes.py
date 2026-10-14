"""Route selection: which paths Fencepost inspects at all."""

from __future__ import annotations

from collections.abc import Iterable


class RouteMatcher:
    """Matches paths against exact routes and trailing ``/*`` wildcards.

    ``None`` or an empty list means "all routes". ``"/blog/*"`` matches
    ``/blog``, ``/blog/`` and anything below it; a pattern without a
    wildcard matches exactly. Non-matching requests bypass Fencepost
    entirely.
    """

    def __init__(self, routes: Iterable[str] | None = None) -> None:
        self._match_all = False
        self._exact: set[str] = set()
        self._prefixes: list[str] = []  # includes the trailing slash

        patterns = list(routes or [])
        if not patterns:
            self._match_all = True
            return
        for pattern in patterns:
            if pattern in ("*", "/*"):
                self._match_all = True
            elif pattern.endswith("/*"):
                base = pattern[:-2] or "/"
                self._exact.add(base)
                self._prefixes.append(base.rstrip("/") + "/")
            else:
                self._exact.add(pattern)

    def matches(self, path: str) -> bool:
        if self._match_all:
            return True
        if path in self._exact:
            return True
        return any(path.startswith(prefix) for prefix in self._prefixes)
