"""Print a sign-in link token for EMAIL that expired an hour ago.

Uses the control plane's own issue_link_token with the signer's clock moved
back, so the token is exactly what /auth/magic-link would have issued then.
Test tooling only: run with the e2e secret key, never shipped.

    uv run --project apps/control python tests/e2e/support/mint_expired_link.py SECRET EMAIL
"""

import sys
import time

from itsdangerous import TimestampSigner

from fencepost_control.config import Settings
from fencepost_control.services.accounts import issue_link_token

TimestampSigner.get_timestamp = lambda self: int(time.time()) - 3600

print(issue_link_token(Settings(secret_key=sys.argv[1]), sys.argv[2]))
