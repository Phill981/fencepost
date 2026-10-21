# frozen_string_literal: true

require "test_helper"

# Shared path vectors (packages/testdata/paths.json) and what they protect.
class PathVectorsTest < Minitest::Test
  VECTORS = JSON.parse(File.read(File.expand_path("../../testdata/paths.json", __dir__), encoding: "UTF-8"))

  VECTORS["normalize"].each_with_index do |c, i|
    define_method("test_normalize_#{i}") do
      assert_equal c["want"], Fencepost::Path.normalize(c["in"]), c["name"]
      assert_equal c["want"], Fencepost::Path.normalize(c["in"].b), c["name"]
      assert_equal c["want"], Fencepost::Path.normalize(Fencepost::Path.normalize(c["in"])), c["name"]
    end
  end

  VECTORS["returnTo"].each_with_index do |c, i|
    define_method("test_return_to_#{i}") do
      assert_equal c["want"], Fencepost::Path.safe_return_to(c["in"]), c["name"]
    end
  end

  VECTORS["routes"].each_with_index do |c, i|
    define_method("test_routes_#{i}") do
      assert_equal c["want"], Fencepost::Routes.match?(Fencepost::Path.normalize(c["path"]), c["patterns"]),
                   "#{c['patterns']} #{c['path']}"
    end
  end

  def test_hostile_return_to_stays_in_the_script
    page = Fencepost::Challenge.page("t.x", 1, VECTORS["hostileReturnTo"])
    assert_equal 1, page.scan("</script>").length
    assert_equal 1, page.scan("<script>").length
    raw = page[/var c = (\{.*?\});\n/, 1]
    refute_match(/[<>&  ]/, raw)
    assert_equal VECTORS["hostileReturnTo"], JSON.parse(raw)["returnTo"]
  end
end

class PathThroughClientTest < Minitest::Test
  include FencepostTestHelpers

  HTML = "text/html,application/xhtml+xml"

  def return_to(body)
    JSON.parse(body[/var c = (\{.*?\});\n/, 1])["returnTo"]
  end

  def test_challenge_never_returns_off_site
    @api.verdict({ "verdict" => "allow", "mode" => "enforce", "challenge_required" => true,
                   "challenge" => "eyJhIjoiYiJ9.c2ln", "challenge_difficulty" => 18 })
    c = new_client
    ["//evil.com", "//evil.com/x?y=1", "/%2F%2Fevil.com", "/%5C%5Cevil.com"].each do |target|
      _, _, body, reached = serve(c, env_for("GET", target, BROWSER_UA, { "accept" => HTML }))
      refute reached, target
      rt = return_to(body)
      refute rt.start_with?("//"), "#{target}: #{rt}"
      refute rt.start_with?("/\\"), "#{target}: #{rt}"
    end
  end

  def test_decide_gets_the_normalised_path_and_routes_match_it
    @api.verdict({ "verdict" => "allow", "ttl" => 0 })
    c = new_client(routes: ["/blog/*"])
    ["/%62log/x", "/BLOG/x", "//blog//x", "/a/../blog/x"].each do |target|
      c.decide(env_for("GET", target, BROWSER_UA))
      assert_equal "/blog/x", @api.last_decide["path"].downcase, target
    end
    before = @api.count(:decide)
    c.decide(env_for("GET", "/blog%2Fx", BROWSER_UA))
    assert_equal before, @api.count(:decide), "/blog%2Fx is not under /blog/*"
  end

  def test_signed_request_sends_the_exact_path
    @api.verdict({ "verdict" => "allow", "ttl" => 0 })
    c = new_client
    c.decide(env_for("GET", "/caf%C3%A9//x?q=1", "Bot/1.0",
                     { "signature-input" => 'sig1=("@authority");created=1', "signature" => "sig1=:AAAA:" }))
    assert_equal "/caf%C3%A9//x?q=1", @api.last_decide["path"]
  end

  def test_verdicts_are_cached_per_route
    @api.decide_fn = lambda do |req|
      [200, { "verdict" => req["path"].start_with?("/blog") ? "block" : "allow", "ttl" => 60, "mode" => "enforce" }, 0]
    end
    c = new_client(mode: "enforce")
    assert_equal "allow", c.decide(env_for("GET", "/", BROWSER_UA)).verdict
    assert_equal "block", c.decide(env_for("GET", "/blog/x", BROWSER_UA)).verdict
    c.decide(env_for("POST", "/blog/x", BROWSER_UA))
    assert_equal "cache", c.decide(env_for("GET", "/blog/x?page=2", BROWSER_UA)).source
    assert_equal "cache", c.decide(env_for("GET", "/%62log/x", BROWSER_UA)).source
    assert_equal 3, @api.count(:decide)
  end
end
