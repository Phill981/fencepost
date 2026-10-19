"""The sim lab seeds a management token with a known secret for the testbed."""

from sqlalchemy import select

from fencepost_control.models import MgmtToken
from fencepost_control.seed import seed_demo, seed_mgmt_token
from fencepost_control.services.security import sha256_hex

SECRET = "fpm_simlab_testbed_token_0000000000000000"


async def test_seed_mgmt_token_is_idempotent_and_usable(app, client):
    async with app.state.sessionmaker() as session:
        demo = await seed_demo(session)
        first = await seed_mgmt_token(session, SECRET)
        second = await seed_mgmt_token(session, SECRET)
        await session.commit()
    assert first["org"] == demo["org"]
    assert second == {"skipped": True, "reason": "token already exists"}

    async with app.state.sessionmaker() as session:
        query = select(MgmtToken).where(MgmtToken.org_id == demo["org"])
        rows = (await session.scalars(query)).all()
    assert len(rows) == 1
    assert rows[0].hash == sha256_hex(SECRET)
    assert rows[0].prefix == SECRET[:12]
    assert rows[0].expires_at is None

    # The token authenticates the dashboard-compat API for the demo site.
    resp = await client.get("/api/v1/policy", headers={"Authorization": f"Bearer {SECRET}"})
    assert resp.status_code == 200, resp.text
    assert resp.json()["routes"][0]["pattern"] == "/blog/*"


async def test_seed_mgmt_token_refuses_a_weak_or_foreign_secret(app):
    async with app.state.sessionmaker() as session:
        await seed_demo(session)
        assert (await seed_mgmt_token(session, "short"))["skipped"]
        assert (await seed_mgmt_token(session, "fp_test_not_a_mgmt_token_at_all"))["skipped"]
        await session.commit()
    async with app.state.sessionmaker() as session:
        assert (await session.scalars(select(MgmtToken))).all() == []
