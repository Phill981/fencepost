"""Table publisher: versioned bot tables + site policies for every decide PoP.

Build plan §6 ("builds versioned UA/IP/reputation/policy tables, pushes to
PoPs via object storage + pub/sub"). One publish writes, under
``FENCEPOST_TABLES_S3_PREFIX`` in an S3-compatible bucket:

    bundles/<seq>/bots.json       packages/bots/bots.json (FENCEPOST_BOTS_FILE)
    bundles/<seq>/policies.json   {"sites": {site_id: policy as /internal/v1/policies serves it}}
    latest.json                   {"manifest": b64, "signature": b64, "key_id": ...}

and then PUBLISHes ``seq`` on ``FENCEPOST_TABLES_CHANNEL`` (Redis). The
manifest names both files with their SHA-256 and is signed with Ed25519
(``FENCEPOST_TABLES_SIGNING_KEY``); decide verifies signature, checksums and
that ``seq`` grows (services/decide/internal/tablesync), swaps both in and
keeps the last good bundle on any failure. ``seq`` is a millisecond
timestamp (never below the previous seq + 1), so several control replicas
can publish without coordinating. Content that did not change is not
re-published.

Triggers: any commit that writes a non-draft policy, changes an org's plan
(the free plan is served monitor-only) or deletes a site, debounced by
``PUBLISH_DELAY``; a periodic publish every ``FENCEPOST_TABLES_PUBLISH_INTERVAL``
seconds (bots.json updates); and ``fencepost-control tables publish``.
"""

from __future__ import annotations

import asyncio
import base64
import contextlib
import hashlib
import json
import logging
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from itertools import chain
from typing import Any

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from sqlalchemy import event, inspect, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import Session

from fencepost_control.config import DEV_ENVIRONMENTS, Settings
from fencepost_control.models import Org, Policy, Site
from fencepost_control.seed import _bots_file
from fencepost_control.services.plans import monitor_only, plan_allows
from fencepost_control.services.s3 import S3Client

log = logging.getLogger("fencepost.tables")

FORMAT = 1
#: Coalesces a burst of policy saves into one publish.
PUBLISH_DELAY = 2.0


class PublishError(RuntimeError):
    pass


def enabled(settings: Settings) -> bool:
    return bool(settings.tables_s3_bucket)


def s3_client(settings: Settings, transport=None) -> S3Client:
    if not settings.tables_s3_endpoint:
        raise PublishError(
            "FENCEPOST_TABLES_S3_ENDPOINT is required with FENCEPOST_TABLES_S3_BUCKET"
        )
    return S3Client(
        endpoint=settings.tables_s3_endpoint,
        bucket=settings.tables_s3_bucket,
        access_key=settings.tables_s3_access_key,
        secret_key=settings.tables_s3_secret_key,
        region=settings.tables_s3_region or "us-east-1",
        path_style=settings.tables_s3_path_style,
        transport=transport,
    )


def prefix(settings: Settings) -> str:
    p = settings.tables_s3_prefix or "fencepost/tables/"
    return p if p.endswith("/") else p + "/"


# --- keys -------------------------------------------------------------------


def _b64decode(value: str) -> bytes:
    value = value.strip()
    pad = "=" * (-len(value) % 4)
    for decode in (base64.b64decode, base64.urlsafe_b64decode):
        try:
            return decode(value + pad)
        except ValueError:
            continue
    raise PublishError("not base64")


def generate_key() -> tuple[str, str]:
    """A new signing key: (private seed b64 for the control plane, public key b64 for decide)."""
    priv = Ed25519PrivateKey.generate()
    seed = priv.private_bytes_raw()
    return base64.b64encode(seed).decode(), public_key_b64(priv)


def load_signing_key(settings: Settings) -> Ed25519PrivateKey | None:
    if not settings.tables_signing_key:
        return None
    seed = _b64decode(settings.tables_signing_key)
    if len(seed) != 32:
        raise PublishError("FENCEPOST_TABLES_SIGNING_KEY must be a base64 32-byte Ed25519 seed")
    return Ed25519PrivateKey.from_private_bytes(seed)


def _raw_public(key: Ed25519PrivateKey | Ed25519PublicKey) -> bytes:
    pub = key.public_key() if isinstance(key, Ed25519PrivateKey) else key
    return pub.public_bytes(Encoding.Raw, PublicFormat.Raw)


def public_key_b64(key: Ed25519PrivateKey) -> str:
    return base64.b64encode(_raw_public(key)).decode()


def key_id(key: Ed25519PrivateKey | Ed25519PublicKey) -> str:
    return hashlib.sha256(_raw_public(key)).hexdigest()[:16]


# --- bundle -----------------------------------------------------------------


def _dumps(doc: Any) -> bytes:
    return json.dumps(doc, sort_keys=True, separators=(",", ":")).encode()


def _file(key: str, data: bytes) -> dict[str, Any]:
    return {"key": key, "sha256": hashlib.sha256(data).hexdigest(), "size": len(data)}


def build_bundle(
    bots: bytes,
    policies: dict[str, dict[str, Any]],
    seq: int,
    published_at: str,
    *,
    not_after: str | None = None,
    environment: str | None = None,
) -> tuple[dict[str, Any], dict[str, bytes]]:
    """The manifest and the payload files (keys relative to the prefix).

    ``not_after`` (RFC 3339) and ``environment`` are signed into the manifest:
    decide refuses an expired manifest and one published for another
    environment (a staging bundle signed with the production key). Both are
    omitted when None, which is how manifests looked before they existed.
    """
    try:
        bots_version = json.loads(bots)["version"]
    except (ValueError, KeyError, TypeError) as exc:
        raise PublishError(f"bots.json has no version: {exc}") from exc
    pol = _dumps({"sites": policies})
    files = {f"bundles/{seq}/bots.json": bots, f"bundles/{seq}/policies.json": pol}
    manifest = {
        "format": FORMAT,
        "seq": seq,
        "published_at": published_at,
        "bots_version": bots_version,
        "sites": len(policies),
        "files": {
            "bots": _file(f"bundles/{seq}/bots.json", bots),
            "policies": _file(f"bundles/{seq}/policies.json", pol),
        },
    }
    if not_after is not None:
        manifest["not_after"] = not_after
    if environment is not None:
        manifest["environment"] = environment
    return manifest, files


#: How long a signed manifest is valid. decide refuses an expired one (a
#: frozen or replayed latest.json); unchanged bundles are re-signed once half
#: of it is gone.
MANIFEST_VALIDITY_S = 7 * 24 * 3600


def _rfc3339(when: float) -> str:
    return datetime.fromtimestamp(when, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _fresh(manifest: dict[str, Any], when: float) -> bool:
    """True while more than half of the manifest's validity is left."""
    try:
        not_after = datetime.strptime(manifest["not_after"], "%Y-%m-%dT%H:%M:%SZ")
    except (KeyError, TypeError, ValueError):
        return False
    return not_after.replace(tzinfo=UTC).timestamp() - when > MANIFEST_VALIDITY_S / 2


def seal(manifest: dict[str, Any], key: Ed25519PrivateKey | None) -> bytes:
    raw = _dumps(manifest)
    envelope = {"manifest": base64.b64encode(raw).decode(), "signature": "", "key_id": ""}
    if key is not None:
        envelope["signature"] = base64.b64encode(key.sign(raw)).decode()
        envelope["key_id"] = key_id(key)
    return _dumps(envelope)


def open_envelope(data: bytes, public: Ed25519PublicKey | None = None) -> dict[str, Any]:
    """The manifest of a latest.json; with ``public`` the signature must verify."""
    envelope = json.loads(data)
    raw = base64.b64decode(envelope["manifest"])
    if public is not None:
        public.verify(_b64decode(envelope.get("signature") or ""), raw)
    return json.loads(raw)


def bots_document() -> bytes:
    path = _bots_file()
    if path is None:
        raise PublishError("no bot tables: set FENCEPOST_BOTS_FILE (packages/bots/bots.json)")
    return path.read_bytes()


async def served_policies(db: AsyncSession) -> dict[str, dict[str, Any]]:
    """Every site's latest compiled policy exactly as /internal/v1/policies/{site}
    serves it (monitor-only once the org is on a plan without enforce)."""
    plans = dict(
        (await db.execute(select(Site.id, Org.plan).join(Org, Org.id == Site.org_id))).all()
    )
    rows = await db.scalars(
        select(Policy)
        .where(Policy.is_draft.is_(False))
        .order_by(Policy.site_id, Policy.version.desc())
    )
    out: dict[str, dict[str, Any]] = {}
    for policy in rows:
        if policy.site_id in out or policy.site_id not in plans or not policy.compiled_json:
            continue
        compiled = policy.compiled_json
        out[policy.site_id] = (
            compiled if plan_allows(plans[policy.site_id], "enforce") else monitor_only(compiled)
        )
    return out


# --- publish ----------------------------------------------------------------


@dataclass
class PublishResult:
    seq: int
    published: bool
    sites: int = 0
    bots_version: str = ""
    reason: str = ""


async def _notify(settings: Settings, seq: int) -> bool:
    if not settings.redis_url:
        return False
    import redis.asyncio as aioredis

    client = aioredis.from_url(settings.redis_url, socket_timeout=2, socket_connect_timeout=2)
    try:
        await client.publish(settings.tables_channel, str(seq))
        return True
    except Exception as exc:  # noqa: BLE001 - decide's poll catches up
        log.warning("tables: notification failed (decide polls anyway): %s", exc)
        return False
    finally:
        await client.aclose()


async def publish(
    settings: Settings,
    db: AsyncSession,
    *,
    s3: S3Client | None = None,
    force: bool = False,
    now: float | None = None,
) -> PublishResult:
    """Publish the current bundle unless it is unchanged. Raises PublishError."""
    if not enabled(settings):
        raise PublishError("table publisher is off (FENCEPOST_TABLES_S3_BUCKET is empty)")
    key = load_signing_key(settings)
    if key is None and settings.environment not in DEV_ENVIRONMENTS:
        raise PublishError("FENCEPOST_TABLES_SIGNING_KEY is required outside dev/test")
    s3 = s3 or s3_client(settings)
    base = prefix(settings)

    bots = bots_document()
    policies = await served_policies(db)

    previous: dict[str, Any] | None = None
    raw = await s3.get(base + "latest.json")
    if raw is not None:
        try:
            previous = open_envelope(raw, key.public_key() if key else None)
        except Exception:  # noqa: BLE001 - foreign or corrupt: replaced below
            log.warning("tables: latest.json unreadable or signed by another key; replacing it")

    when = time.time() if now is None else now
    seq = int(when * 1000)
    if previous:
        seq = max(seq, int(previous.get("seq", 0)) + 1)
    published_at = _rfc3339(when)
    manifest, files = build_bundle(
        bots, policies, seq, published_at,
        not_after=_rfc3339(when + MANIFEST_VALIDITY_S), environment=settings.environment,
    )

    if previous and not force:
        old = previous.get("files", {})
        same = all(
            old.get(name, {}).get("sha256") == manifest["files"][name]["sha256"]
            for name in ("bots", "policies")
        )
        # An unchanged bundle is still re-signed once half its validity is
        # gone (the periodic publish does that), so decide never sees it expire.
        if same and _fresh(previous, when) and previous.get("environment") == settings.environment:
            return PublishResult(
                seq=int(previous["seq"]),
                published=False,
                sites=len(policies),
                bots_version=manifest["bots_version"],
                reason="unchanged",
            )

    # Payloads first, the pointer last: a decide never sees a manifest whose
    # files are not there yet.
    for rel, data in files.items():
        await s3.put(base + rel, data)
    await s3.put(base + "latest.json", seal(manifest, key))
    notified = await _notify(settings, seq)
    log.info(
        "tables: published seq %s (tables %s, %d sites, signed %s, notified %s)",
        seq, manifest["bots_version"], len(policies), key is not None, notified,
    )
    return PublishResult(
        seq=seq, published=True, sites=len(policies), bots_version=manifest["bots_version"]
    )


# --- triggers ---------------------------------------------------------------


class PublishScheduler:
    """Debounced publishes after relevant commits, plus the periodic one."""

    def __init__(
        self,
        sessionmaker: async_sessionmaker[AsyncSession],
        settings: Settings,
        *,
        s3: S3Client | None = None,
        delay: float = PUBLISH_DELAY,
    ) -> None:
        self.sessionmaker = sessionmaker
        self.settings = settings
        self.s3 = s3
        self.delay = delay
        self._loop: asyncio.AbstractEventLoop | None = None
        self._pending: asyncio.Task | None = None
        self._periodic: asyncio.Task | None = None
        self.last: PublishResult | None = None
        self.requests = 0

    def start(self, periodic: bool = True) -> None:
        global _active
        self._loop = asyncio.get_running_loop()
        _active = self
        if periodic and self.settings.tables_publish_interval > 0:
            self._periodic = asyncio.create_task(self._every(), name="fencepost-tables-periodic")

    async def stop(self) -> None:
        global _active
        if _active is self:
            _active = None
        for task in (self._pending, self._periodic):
            if task is not None and not task.done():
                task.cancel()
                with contextlib.suppress(asyncio.CancelledError, Exception):
                    await task

    def request(self) -> None:
        """Ask for a publish soon; requests inside the delay coalesce."""
        self.requests += 1
        if self._loop is None or (self._pending is not None and not self._pending.done()):
            return
        self._loop.call_soon(self._kick)

    def _kick(self) -> None:
        if self._pending is None or self._pending.done():
            self._pending = asyncio.ensure_future(self._delayed())

    async def _delayed(self) -> None:
        await asyncio.sleep(self.delay)
        await self.run_once()

    async def run_once(self, force: bool = False) -> PublishResult | None:
        try:
            async with self.sessionmaker() as db:
                self.last = await publish(self.settings, db, s3=self.s3, force=force)
            return self.last
        except Exception:
            log.exception("tables: publish failed; decide keeps the last good bundle")
            return None

    async def _every(self) -> None:
        await self.run_once()
        while True:
            await asyncio.sleep(self.settings.tables_publish_interval)
            await self.run_once()


_active: PublishScheduler | None = None


def _plan_changed(org: Org) -> bool:
    return inspect(org).attrs.plan.history.has_changes()


@event.listens_for(Session, "after_flush")
def _note_changes(session: Session, _ctx) -> None:
    if _active is None:
        return
    for obj in chain(session.new, session.dirty, session.deleted):
        if (
            (isinstance(obj, Policy) and not obj.is_draft)
            or (isinstance(obj, Org) and _plan_changed(obj))
            or (isinstance(obj, Site) and obj in session.deleted)
        ):
            session.info["tables_dirty"] = True
            return


@event.listens_for(Session, "after_commit")
def _publish_after_commit(session: Session) -> None:
    if session.info.pop("tables_dirty", False) and _active is not None:
        _active.request()


@event.listens_for(Session, "after_rollback")
def _forget_on_rollback(session: Session) -> None:
    session.info.pop("tables_dirty", None)
