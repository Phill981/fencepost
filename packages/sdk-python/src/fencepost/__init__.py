"""Fencepost: hosted AI-scraper filtering, enforced at your app's front door.

Usage::

    from fencepost.asgi import FencepostMiddleware

    app.add_middleware(
        FencepostMiddleware,
        key=os.environ["FENCEPOST_KEY"],
        mode="enforce",
        routes=["/blog/*", "/docs/*"],
    )
"""

from fencepost.asgi import FencepostMiddleware
from fencepost.types import Config, Decision, Extracted

__version__ = "0.1.0"

__all__ = ["Config", "Decision", "Extracted", "FencepostMiddleware", "__version__"]
