"""fencepost-bots: the versioned AI crawler family list and its updater.

The canonical data lives in ``bots.json`` at the root of this package's
repository directory. ``loader`` validates it, ``updater`` refreshes the
published IP ranges and bumps the version.
"""

from typing import Any

from fencepost_bots.loader import BotsFile, Family, RawTool, SearchEngine, load

__all__ = [
    "BotsFile",
    "Family",
    "RawTool",
    "SearchEngine",
    "UpdateResult",
    "load",
    "update",
]


def __getattr__(name: str) -> Any:
    # Lazy so that `python -m fencepost_bots.updater` does not import the
    # updater module twice (once here, once as __main__).
    if name in {"update", "UpdateResult"}:
        from fencepost_bots import updater

        return getattr(updater, name)
    raise AttributeError(name)
