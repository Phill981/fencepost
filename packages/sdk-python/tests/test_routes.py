from fencepost.routes import RouteMatcher


def test_wildcard_matches_subpaths():
    matcher = RouteMatcher(["/blog/*"])
    assert matcher.matches("/blog/post-1")
    assert matcher.matches("/blog/a/b/c")


def test_wildcard_matches_base_path():
    matcher = RouteMatcher(["/blog/*"])
    assert matcher.matches("/blog")
    assert matcher.matches("/blog/")


def test_wildcard_does_not_match_siblings():
    matcher = RouteMatcher(["/blog/*"])
    assert not matcher.matches("/blogroll")
    assert not matcher.matches("/api/blog")


def test_exact_route():
    matcher = RouteMatcher(["/pricing"])
    assert matcher.matches("/pricing")
    assert not matcher.matches("/pricing/enterprise")


def test_none_matches_everything():
    assert RouteMatcher(None).matches("/anything")
    assert RouteMatcher([]).matches("/anything")


def test_root_wildcard_matches_everything():
    assert RouteMatcher(["/*"]).matches("/x/y")
    assert RouteMatcher(["*"]).matches("/x/y")


def test_multiple_patterns():
    matcher = RouteMatcher(["/blog/*", "/docs/*"])
    assert matcher.matches("/docs/api")
    assert matcher.matches("/blog/x")
    assert not matcher.matches("/admin")
