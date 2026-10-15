"""Transactional and notification email templates (Jinja2, HTML + plain text).

Every email Fencepost composes goes through :func:`render_email`: one shared
layout (``templates/_layout.html`` / ``_layout.txt``), a per-email text
template (whose ``subject`` block is the subject) and HTML template, and a
footer with the operator's Impressum data from the control-plane settings
(``FENCEPOST_COMPANY_*``, placeholders by default). Notification emails
(digest, alerts) also carry a manage-notifications link; transactional ones
(sign-in, invites, billing) do not.
"""

from fencepost_control.emails.render import (
    NOTIFICATION,
    TEMPLATES,
    TRANSACTIONAL,
    RenderedEmail,
    render_email,
)

__all__ = ["NOTIFICATION", "TEMPLATES", "TRANSACTIONAL", "RenderedEmail", "render_email"]
