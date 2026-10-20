"""Versions of the legal texts a user accepts (terms of service, privacy policy).

``current_version(document)`` is the one place consent rows read the version
from. Until the legal-documents admin lands it returns the version of the texts
the website ships (apps/dashboard/src/lib/legal); that module replaces this
function with a database read and keeps the signature.
"""

from fencepost_control.models import LEGAL_DOCUMENTS

_SHIPPED_VERSIONS = {"terms": "2026-10-20", "privacy": "2026-10-20"}


def current_version(document: str) -> str:
    if document not in LEGAL_DOCUMENTS:
        raise ValueError(f"unknown legal document {document!r}")
    return _SHIPPED_VERSIONS[document]
