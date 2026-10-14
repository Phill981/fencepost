async def test_robots_txt_disallows_blocked_families(client, site):
    sid = site["id"]
    draft = {
        "default_actions": {"ai_training": "block", "ai_search": "limit"},
        "routes": [],
        "allowlist": [],
    }
    await client.post(f"/api/v1/sites/{sid}/policy/compile", json=draft)

    resp = await client.get(f"/api/v1/sites/{sid}/robots.txt")
    assert resp.status_code == 200
    text = resp.text
    # ai_training families from the seeded catalog are disallowed
    for token in ("GPTBot", "ClaudeBot", "CCBot", "Bytespider", "Google-Extended"):
        assert f"User-agent: {token}\nDisallow: /" in text
    # search engines and limited (non-blocked) ai_search families are not
    assert "Googlebot" not in text
    assert "PerplexityBot" not in text


async def test_robots_txt_without_policy_has_no_disallows(client, site):
    resp = await client.get(f"/api/v1/sites/{site['id']}/robots.txt")
    assert resp.status_code == 200
    assert "Disallow" not in resp.text
