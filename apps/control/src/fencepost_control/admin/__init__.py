"""The operator's admin panel: KPIs, users & orgs, legal documents, broadcasts.

Everything is under ``/admin/v1`` (api.py) and needs a session of an admin
whose TOTP step on that session is fresh (access.py). The SPA is the
dashboard's ``(admin)`` route group on the admin host (FENCEPOST_ADMIN_URL).
"""
