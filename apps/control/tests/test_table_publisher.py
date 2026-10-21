"""Table publisher: bundle format, signing, S3 writes, triggers (services/table_publisher.py)."""

import asyncio
import base64
import json
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from sqlalchemy import update

from fencepost_control.models import Org
from fencepost_control.services import table_publisher as tp
from fencepost_control.services.s3 import EMPTY_SHA256, S3Client, sign_v4

DRAFT = {
    "default_mode": "enforce",
    "default_actions": {"ai_training": "block"},
    "routes": [{"pattern": "/blog/*", "mode": "enforce", "actions": {"ai_training": "block"}}],
}

# The cross-language fixture decide's Go test verifies
# (services/decide/internal/tablesync/testdata/fixture).
FIXTURE = Path(__file__).resolve().parents[3] / (
    "services/decide/internal/tablesync/testdata/fixture"
)
FIXTURE_SEED = bytes(range(1, 33))


class FakeS3:
    """An in-memory bucket behind httpx.MockTransport; refuses unsigned requests."""

    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}
        self.puts: list[str] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        if not request.headers.get("authorization", "").startswith("AWS4-HMAC-SHA256 "):
            return httpx.Response(403)
        key = request.url.path.removeprefix("/bkt/")
        if request.method == "PUT":
            self.objects[key] = request.content
            self.puts.append(key)
            return httpx.Response(200)
        if key not in self.objects:
            return httpx.Response(404)
        return httpx.Response(200, content=self.objects[key])

    def client(self) -> S3Client:
        return S3Client(
            endpoint="http://s3.test", bucket="bkt", access_key="ak", secret_key="sk",
            transport=httpx.MockTransport(self.handler),
        )


@pytest.fixture
def signing_key() -> Ed25519PrivateKey:
    return Ed25519PrivateKey.generate()


@pytest.fixture
def tables_settings(settings, signing_key):
    seed = base64.b64encode(signing_key.private_bytes_raw()).decode()
    return settings.model_copy(
        update={
            "tables_s3_endpoint": "http://s3.test",
            "tables_s3_bucket": "bkt",
            "tables_signing_key": seed,
            "tables_s3_prefix": "fp/tables",
        }
    )


def test_sign_v4_matches_the_aws_example():
    when = datetime(2013, 5, 24, tzinfo=UTC)
    got = sign_v4(
        "GET", "/test.txt",
        {
            "host": "examplebucket.s3.amazonaws.com",
            "range": "bytes=0-9",
            "x-amz-content-sha256": EMPTY_SHA256,
            "x-amz-date": "20130524T000000Z",
        },
        EMPTY_SHA256, when, "us-east-1",
        "AKIAIOSFODNN7EXAMPLE", "wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY",
    )
    assert got.endswith(
        "Signature=f0e8bdb87c964420e857bd35b5d6ed310bd44f0170aba48dd91039c6036bdb41"
    )


def test_object_urls():
    s3 = S3Client(endpoint="https://fsn1.example.com/", bucket="b")
    assert s3._url("fp/tables/latest.json")[0] == "https://fsn1.example.com/b/fp/tables/latest.json"
    assert s3._url("")[0] == "https://fsn1.example.com/b"
    s3.path_style = False
    assert s3._url("x.json")[0] == "https://b.fsn1.example.com/x.json"


def test_bundle_fixture_is_stable():
    """The bundle format and signature are byte-for-byte what decide's Go test
    verifies; regenerate both together if the format ever changes."""
    key = Ed25519PrivateKey.from_private_bytes(FIXTURE_SEED)
    bots = (FIXTURE / "bots.json").read_bytes()
    policies = {"site_fixture": {"site": "site_fixture", "version": 4, "default_mode": "enforce",
                                 "default_actions": {"ai_training": "block"}, "routes": []}}
    manifest, files = tp.build_bundle(bots, policies, 1760000000000, "2025-10-09T08:53:20Z")
    assert files["bundles/1760000000000/policies.json"] == (FIXTURE / "policies.json").read_bytes()
    assert tp.seal(manifest, key) == (FIXTURE / "latest.json").read_bytes()
    assert (FIXTURE / "public_key.txt").read_text().strip() == tp.public_key_b64(key)


async def test_publish_writes_signed_bundle_then_skips_unchanged(
    client, site, app, tables_settings, signing_key
):
    sid = site["id"]
    assert (await client.post(f"/api/v1/sites/{sid}/policy/compile", json=DRAFT)).status_code == 200
    fake = FakeS3()
    async with app.state.sessionmaker() as db:
        first = await tp.publish(tables_settings, db, s3=fake.client(), now=1_800_000_000.0)
    assert first.published and first.seq == 1_800_000_000_000 and first.sites == 1
    # Payloads first, the pointer last.
    assert fake.puts[-1] == "fp/tables/latest.json"
    assert len(fake.puts) == 3

    manifest = tp.open_envelope(fake.objects["fp/tables/latest.json"], signing_key.public_key())
    assert manifest["seq"] == first.seq and manifest["format"] == 1
    pol_key = "fp/tables/" + manifest["files"]["policies"]["key"]
    served = json.loads(fake.objects[pol_key])["sites"][sid]
    internal = await client.get(
        f"/internal/v1/policies/{sid}", headers={"X-Internal-Token": "dev-internal-token"}
    )
    assert served == internal.json(), "the bundle must carry exactly what decide would pull"
    bots = json.loads(fake.objects["fp/tables/" + manifest["files"]["bots"]["key"]])
    assert bots["version"] == manifest["bots_version"]

    async with app.state.sessionmaker() as db:
        again = await tp.publish(tables_settings, db, s3=fake.client(), now=1_800_000_100.0)
    assert not again.published and again.reason == "unchanged" and len(fake.puts) == 3

    # A new policy version publishes; seq never goes backwards, even with a
    # clock behind the previous publisher's.
    monitor = {**DRAFT, "default_mode": "monitor"}
    await client.post(f"/api/v1/sites/{sid}/policy/compile", json=monitor)
    async with app.state.sessionmaker() as db:
        third = await tp.publish(tables_settings, db, s3=fake.client(), now=1_700_000_000.0)
    assert third.published and third.seq == first.seq + 1


async def test_free_plan_is_published_monitor_only(client, site, app, tables_settings):
    sid = site["id"]
    await client.post(f"/api/v1/sites/{sid}/policy/compile", json=DRAFT)
    async with app.state.sessionmaker() as db:
        await db.execute(update(Org).values(plan="free"))
        await db.commit()
    fake = FakeS3()
    async with app.state.sessionmaker() as db:
        await tp.publish(tables_settings, db, s3=fake.client())
    manifest = tp.open_envelope(fake.objects["fp/tables/latest.json"])
    served = json.loads(fake.objects["fp/tables/" + manifest["files"]["policies"]["key"]])
    pol = served["sites"][sid]
    assert pol["default_mode"] == "monitor"
    assert all(r["mode"] == "monitor" for r in pol["routes"])


async def test_policy_commit_triggers_a_debounced_publish(client, site, app, tables_settings):
    fake = FakeS3()
    sm = app.state.sessionmaker
    sched = tp.PublishScheduler(sm, tables_settings, s3=fake.client(), delay=0.5)
    sched.start(periodic=False)
    try:
        sid = site["id"]
        # A draft save is not a publish trigger; a compile is.
        await client.put(f"/api/v1/sites/{sid}/policy/draft", json=DRAFT)
        assert sched.requests == 0
        for mode in ("enforce", "monitor", "enforce"):  # a burst coalesces
            await client.post(
                f"/api/v1/sites/{sid}/policy/compile", json={**DRAFT, "default_mode": mode}
            )
        assert sched.requests == 3
        for _ in range(150):
            if "fp/tables/latest.json" in fake.objects:
                break
            await asyncio.sleep(0.02)
        assert sched.last is not None and sched.last.published
        assert fake.puts.count("fp/tables/latest.json") == 1
        # A plan change is a trigger too (the free plan is served monitor-only).
        async with app.state.sessionmaker() as db:
            org = await db.get(Org, site["org_id"])
            org.plan = "free"
            await db.commit()
        assert sched.requests == 4
    finally:
        await sched.stop()


async def test_unsigned_publish_refused_outside_dev(app, tables_settings):
    staging = tables_settings.model_copy(
        update={"environment": "staging", "tables_signing_key": ""}
    )
    async with app.state.sessionmaker() as db:
        with pytest.raises(tp.PublishError, match="SIGNING_KEY"):
            await tp.publish(staging, db, s3=FakeS3().client())
    off = tables_settings.model_copy(update={"tables_s3_bucket": ""})
    async with app.state.sessionmaker() as db:
        with pytest.raises(tp.PublishError, match="off"):
            await tp.publish(off, db, s3=FakeS3().client())


def test_keygen_round_trip(settings):
    private, public = tp.generate_key()
    key = tp.load_signing_key(settings.model_copy(update={"tables_signing_key": private}))
    assert tp.public_key_b64(key) == public
    with pytest.raises(tp.PublishError):
        tp.load_signing_key(settings.model_copy(update={"tables_signing_key": "c2hvcnQ="}))


async def test_manifest_carries_expiry_and_environment_and_is_resigned_before_expiry(
    client, site, app, tables_settings, signing_key
):
    """decide refuses expired manifests and other environments' (audit M6)."""
    await client.post(f"/api/v1/sites/{site['id']}/policy/compile", json=DRAFT)
    fake = FakeS3()
    t = 1_800_000_000.0
    async with app.state.sessionmaker() as db:
        first = await tp.publish(tables_settings, db, s3=fake.client(), now=t)
    manifest = tp.open_envelope(fake.objects["fp/tables/latest.json"], signing_key.public_key())
    assert manifest["environment"] == tables_settings.environment
    assert manifest["not_after"] == tp._rfc3339(t + tp.MANIFEST_VALIDITY_S)

    # Unchanged and still fresh: skipped. Past half its validity: re-signed.
    async with app.state.sessionmaker() as db:
        skipped = await tp.publish(tables_settings, db, s3=fake.client(), now=t + 3600)
    assert not skipped.published
    later = t + tp.MANIFEST_VALIDITY_S * 0.6
    async with app.state.sessionmaker() as db:
        resigned = await tp.publish(tables_settings, db, s3=fake.client(), now=later)
    assert resigned.published and resigned.seq > first.seq
    manifest = tp.open_envelope(fake.objects["fp/tables/latest.json"], signing_key.public_key())
    assert manifest["not_after"] == tp._rfc3339(later + tp.MANIFEST_VALIDITY_S)
