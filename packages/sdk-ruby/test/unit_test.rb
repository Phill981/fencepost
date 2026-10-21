# frozen_string_literal: true

require "test_helper"

class CidrTest < Minitest::Test
  C = Fencepost::Cidr

  def test_ipv4
    assert C.contains?("20.171.206.0/24", "20.171.206.9")
    refute C.contains?("20.171.206.0/24", "20.171.207.9")
    assert C.contains?("20.15.240.77/20", "20.15.255.1"), "host bits are ignored"
    assert C.contains?("192.0.2.1", "192.0.2.1"), "a bare IP is a /32"
    refute C.contains?("192.0.2.1", "192.0.2.2")
  end

  def test_ipv6_and_mapped
    assert C.contains?("2a01:4f8::/32", "2a01:4f8:c17:1::5")
    refute C.contains?("2a01:4f8::/32", "2a01:4f9::1")
    assert C.contains?("20.171.206.0/24", "::ffff:20.171.206.9"), "IPv4-mapped IPv6 matches IPv4 ranges"
    assert C.contains?("::ffff:1.2.3.0/120", "1.2.3.4")
    assert C.contains?("fe80::/10", "fe80::1%eth0"), "zones are dropped"
    refute C.contains?("2a01:4f8::/32", "20.171.206.9"), "families never cross"
  end

  def test_invalid_input_never_raises
    refute C.contains?("not-a-cidr", "1.2.3.4")
    refute C.contains?("1.2.3.0/33", "1.2.3.4")
    refute C.contains?("1.2.3.0/24", "")
    refute C.contains?("1.2.3.0/24", "1.2.3.4/24")
    refute C.contains?(nil, nil)
    assert_equal 1, C.compile(["1.2.3.0/24", "junk", 42]).size
  end
end

class RoutesTest < Minitest::Test
  def test_patterns
    cases = [
      ["/blog", "/blog", true], ["/blog", "/blog/x", false],
      ["/blog/:slug", "/blog/x", true], ["/blog/:slug", "/blog/x/y", false], ["/blog/:slug", "/blog", false],
      ["/blog/:path*", "/blog", true], ["/blog/:path*", "/blog/a/b/c", true], ["/blog/:path*", "/blog2", false],
      ["/docs/:rest+", "/docs", false], ["/docs/:rest+", "/docs/a/b", true],
      ["/docs/*", "/docs", false], ["/docs/*", "/docs/a/b", true],
      ["/api/*/items", "/api/v1/items", true], ["/api/*/items", "/api/v1/x/items", false]
    ]
    cases.each do |pattern, path, want|
      assert_equal want, Fencepost::Routes.match?(path, [pattern]), "#{pattern} vs #{path}"
    end
    assert Fencepost::Routes.match?("/anything", []), "no routes means every path"
  end
end

class ExtractTest < Minitest::Test
  include FencepostTestHelpers

  def test_selected_headers_in_order
    env = env_for("get", "/x", "UA", {
                    "sec-fetch-mode" => "navigate", "accept" => "text/html", "x-other" => "drop",
                    "accept-language" => "en", "crawler-max-price" => "USD 0.01", "sec-fetch-dest" => "document"
                  })
    f = Fencepost::Extract.extract(env)
    assert_equal [["accept", "text/html"], ["accept-language", "en"], ["sec-fetch-dest", "document"],
                  ["sec-fetch-mode", "navigate"], ["crawler-max-price", "USD 0.01"]], f.hdr
    assert_equal "GET", f.method
    assert_equal "203.0.113.7", f.ip
  end

  def test_web_bot_auth_signed_only_authority_and_query
    signed = env_for("GET", "/a?q=1", "UA", {
                       "signature" => "sig1=:abc:", "signature-input" => 'sig1=("@authority");tag="web-bot-auth"',
                       "signature-agent" => '"https://chatgpt.com"'
                     }, host: "shop.example")
    f = Fencepost::Extract.extract(signed)
    assert_equal %w[signature signature-input signature-agent], f.hdr.map(&:first)
    assert_equal "shop.example", f.authority
    assert_equal "q=1", f.query

    plain = Fencepost::Extract.extract(env_for("GET", "/a?q=1", "UA"))
    assert_equal "", plain.authority
    assert_equal "", plain.query, "unsigned traffic never sends the query"
  end

  def test_token_from_header_and_cookie
    f = Fencepost::Extract.extract(env_for("GET", "/", "UA", { "cookie" => "a=1; _fencepost=tok%2Ex.42" }))
    assert_equal "tok.x.42", f.tok
    f = Fencepost::Extract.extract(env_for("GET", "/", "UA", { "x-fencepost-token" => "hdr", "cookie" => "_fencepost=c" }))
    assert_equal "hdr", f.tok
  end

  def test_trust_proxy
    env = env_for("GET", "/", "UA", { "x-forwarded-for" => "192.0.2.66, 20.171.206.9 , 10.0.0.1" })
    assert_equal "203.0.113.7", Fencepost::Extract.extract(env).ip, "XFF is ignored by default"
    # trust_proxy is loopback + private walked from the right: never the
    # spoofable leftmost entry, and a public peer is the client itself.
    trust = Fencepost::Client.new(trust_proxy: true).instance_variable_get(:@trust)
    assert_equal "203.0.113.7", Fencepost::Extract.extract(env, trust).ip
    env["REMOTE_ADDR"] = "10.0.0.2"
    assert_equal "20.171.206.9", Fencepost::Extract.extract(env, trust).ip
  end

  def test_referer_host_rule
    r = Fencepost::Extract
    assert_equal "news.ycombinator.com", r.referer_host("https://News.YCombinator.com:443/item?id=1#x", "example.com")
    assert_equal "google.com", r.referer_host("https://www.google.com/search?q=secret", "example.com")
    assert_equal "evil.com", r.referer_host("http://user:pw@evil.com/p", "example.com")
    assert_equal "", r.referer_host("https://www.example.com/page", "example.com:8080"), "same site"
    assert_equal "", r.referer_host("https://example.com/", "example.com, proxy.internal"), "first XFH entry"
    assert_equal "", r.referer_host("ftp://files.example.org/", "example.com")
    assert_equal "", r.referer_host("android-app://com.x", "example.com")
    assert_equal "", r.referer_host("not a url", "example.com")
    assert_equal "[2001:db8::1]", r.referer_host("http://[2001:DB8::1]:8080/x", "example.com")
    env = env_for("GET", "/", "UA", { "referer" => "https://other.org/a?b", "x-forwarded-host" => "public.example" },
                  host: "internal:3000")
    assert_equal "other.org", r.extract(env, false).referer_host
  end
end

class PayCrawlTest < Minitest::Test
  P = Fencepost::PayCrawl

  def test_header_allowlist
    out = P.safe_headers({
                           "crawler-price" => "USD 0.002", "Crawler-Error" => "InvalidCrawlerExactPrice",
                           "set-cookie" => "a=b", "location" => "https://evil", "content-type" => "x",
                           "crawler-bad" => "a\r\nSet-Cookie: x=y", "crawler-nul" => "a\u0000b",
                           "crawler-long" => "x" * 257, "crawler-num" => 5, "crawler_bad" => "x"
                         })
    assert_equal({ "crawler-error" => "InvalidCrawlerExactPrice", "crawler-price" => "USD 0.002" }, out)
    many = (1..12).to_h { |i| [format("crawler-h%02d", i), "v"] }
    assert_equal 8, P.safe_headers(many).size
    assert_equal({}, P.safe_headers("nope"))
  end

  def test_body_limits
    assert_equal "pay", P.safe_body("pay")
    assert_equal "", P.safe_body("x" * 2049)
    assert_equal "", P.safe_body("a\u0000b")
    assert_equal "", P.safe_body(42)
  end
end

class CacheTest < Minitest::Test
  def test_ttl_and_lru
    clock = FakeClock.new
    c = Fencepost::Cache.new(2, clock)
    c.set("a", 1, 10)
    c.set("z", 0, 0)
    assert_nil c.get("z"), "ttl 0 is never cached"
    assert_equal 1, c.get("a")
    clock.advance(10)
    assert_nil c.get("a"), "expired at ttl"
    c.set("a", 1, 10)
    c.set("b", 2, 10)
    c.get("a")
    c.set("c", 3, 10)
    assert_nil c.get("b"), "least recently used is evicted"
    assert_equal 2, c.size
  end
end

class ChallengeUnitTest < Minitest::Test
  FIX = File.join(__dir__, "fixtures")

  def test_page_is_byte_identical_to_go
    page = Fencepost::Challenge.page("eyJhIjoiYiJ9.c2ln", 18, "/blog/x?a=1&b=</script><b> é")
    assert_equal File.binread(File.join(FIX, "page1.html")).force_encoding("UTF-8"), page
    assert_equal File.binread(File.join(FIX, "page2.html")).force_encoding("UTF-8"),
                 Fencepost::Challenge.page("tok.sig", 0, "/")
  end

  def test_can_challenge
    ch = Fencepost::Challenge
    assert ch.can_challenge?("/blog/x", "", "text/html,application/xhtml+xml")
    refute ch.can_challenge?("/api/x", "", "application/json")
    refute ch.can_challenge?("/app.js", "", "text/html")
    refute ch.can_challenge?("/img/a.PNG", "", "text/html")
    assert ch.can_challenge?("/v1.2/page", "", "text/html"), "a dot in a directory is not an extension"
    refute ch.can_challenge?("/blog/x", "a=1&__fp_c=1", "text/html")
  end
end
