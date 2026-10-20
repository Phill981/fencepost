# frozen_string_literal: true

require "test_helper"

class FastPathTest < Minitest::Test
  include FencepostTestHelpers

  def setup
    super
    @api.tables_inline = sample_tables
    @api.policy = { "families" => { "openai:gptbot" => "block", "microsoft:bingbot-ai" => "block" },
                    "raw_tools" => "limit" }
  end

  def test_verified_family_decided_locally
    c = new_client(mode: "enforce")
    status, headers, body, reached = serve(c, env_for("GET", "/blog/x", GPTBOT_UA, remote: "20.171.206.9"))
    assert_equal 403, status
    refute reached
    assert_match(/\AAccess denied\. \(fencepost request [0-9A-Z]{26}\)\n\z/, body)
    assert_match(/\A[0-9A-Z]{26}\z/, headers["x-fencepost-request-id"])
    assert_equal 0, @api.count(:decide), "a fast-path verdict makes no network call"
    d = c.decide(env_for("GET", "/blog/x", GPTBOT_UA, remote: "2a01:4f8::9"))
    assert_equal "fastpath", d.source
    assert d.verified
    assert_equal "openai:gptbot", d.family
  end

  def test_impersonator_defers_to_api
    c = new_client(mode: "enforce")
    d = c.decide(env_for("GET", "/blog/x", GPTBOT_UA, remote: "198.51.100.1"))
    assert_equal "api", d.source
    assert_equal 1, @api.count(:decide)
  end

  def test_search_engine_tie_defers
    c = new_client(mode: "enforce")
    d = c.decide(env_for("GET", "/", "Mozilla/5.0 (compatible; bingbot/2.0)", remote: "157.55.39.1"))
    assert_equal "api", d.source, "a UA naming a search engine always goes to the API"
  end

  def test_raw_tool_is_never_verified
    c = new_client(mode: "enforce")
    d = c.decide(env_for("GET", "/", "curl/8.4.0"))
    assert_equal "fastpath", d.source
    assert_equal "limit", d.verdict
    assert_equal "raw-tool", d.family
    refute d.verified
    assert_equal 429, d.plan.status
  end

  def test_no_policy_entry_defers
    @api.policy = {}
    c = new_client(mode: "enforce")
    assert_equal "api", c.decide(env_for("GET", "/", GPTBOT_UA, remote: "20.171.206.9")).source
    assert_equal "api", c.decide(env_for("GET", "/", "curl/8")).source
  end

  def test_tables_by_version_are_fetched_gzipped
    @api.tables_inline = nil
    @api.tables_version = "v-test"
    @api.tables_served = sample_tables
    c = new_client(mode: "enforce")
    assert_equal "fastpath", c.decide(env_for("GET", "/", GPTBOT_UA, remote: "20.171.206.9")).source
    assert_equal 1, @api.count(:tables)
  end
end

class DecideTest < Minitest::Test
  include FencepostTestHelpers

  def test_request_body_shape
    c = new_client(site: "site_x")
    c.decide(env_for("POST", "/blog/x?secret=1", "UA/1", { "accept" => "*/*", "cookie" => "_fencepost=t1" }))
    req = @api.last_decide
    assert_equal %w[site rid ip method path ua hdr ja4 tok], req.keys
    assert_equal "site_x", req["site"]
    assert_equal "/blog/x", req["path"], "unsigned: bare path"
    assert_equal [["accept", "*/*"]], req["hdr"]
    assert_nil req["ja4"]
    assert_equal "t1", req["tok"]
    c2 = new_client
    c2.decide(env_for("GET", "/a?q=1", "UA", { "signature-input" => "x" }, host: "h.example"))
    req = @api.last_decide
    assert_nil req["site"]
    assert_equal "h.example", req["authority"]
    assert_equal "/a?q=1", req["path"]
    assert_nil req["tok"]
  end

  def test_timeout_fails_open_within_budget_and_flags
    @api.decide_fn = ->(_) { [200, { "verdict" => "block", "mode" => "enforce" }, 0.3] }
    c = new_client(mode: "enforce", on_error: "allow-flagged")
    t0 = Process.clock_gettime(Process::CLOCK_MONOTONIC)
    status, headers, _, reached = serve(c, env_for("GET", "/", "UA"))
    elapsed = Process.clock_gettime(Process::CLOCK_MONOTONIC) - t0
    assert_equal 200, status
    assert reached
    assert_equal "1", headers["x-fencepost-flagged"]
    assert_operator elapsed, :<, 0.15, "decide must give up after 25 ms (took #{elapsed})"
    d = c.decide(env_for("GET", "/", "UA2"))
    assert_equal "error", d.source
    assert d.flagged
  end

  def test_timeout_on_a_kept_alive_connection_ends_on_time
    @api.decide_fn = ->(_) { [200, { "verdict" => "block" }, 0.3] }
    c = new_client
    http = c.instance_variable_get(:@http)
    3.times do |i|
      http.warm # the decide call goes out on a pooled keep-alive connection
      t0 = Process.clock_gettime(Process::CLOCK_MONOTONIC)
      assert_equal "error", c.decide(env_for("GET", "/", "UA-#{i}")).source
      elapsed = Process.clock_gettime(Process::CLOCK_MONOTONIC) - t0
      assert_operator elapsed, :<, 0.09, "pooled decide must give up after 25 ms, not when the API answers (#{elapsed})"
    end
  end

  def test_timeout_plain_allow_has_no_flag
    @api.decide_fn = ->(_) { [200, { "verdict" => "block" }, 0.2] }
    c = new_client(mode: "enforce")
    _, headers, _, reached = serve(c, env_for("GET", "/", "UA"))
    assert reached
    assert_nil headers["x-fencepost-flagged"]
  end

  def test_server_errors_and_bad_bodies_fail_open
    c = new_client(mode: "enforce")
    [[500, { "verdict" => "block" }], [200, { "verdict" => "charge" }], [200, "not json"],
     [200, { "verdict" => "block", "score" => "high" }], [200, { "verdict" => "block", "charged" => "yes" }]].each do |st, doc|
      @api.decide_fn = ->(_) { [st, doc, 0] }
      d = c.decide(env_for("GET", "/", "UA-#{st}-#{doc.hash}"))
      assert_equal "allow", d.verdict, doc.inspect
      assert_equal "error", d.source
    end
  end

  def test_no_key_is_a_warned_noop
    logs = LogSink.new
    c = new_client(key: "", logs: logs)
    2.times { assert_equal "noop", c.decide(env_for("GET", "/", "UA")).source }
    assert_equal 1, logs.count("no key configured")
    assert_equal 0, @api.calls
  end
end

class LicenseTest < Minitest::Test
  include FencepostTestHelpers

  def test_payment_required_is_a_noop_warned_hourly
    @api.license_status = 402
    clock = FakeClock.new
    logs = LogSink.new
    c = new_client(mode: "enforce", clock: clock, logs: logs)
    @api.verdict({ "verdict" => "block" })
    3.times do
      status, _, _, reached = serve(c, env_for("GET", "/", "UA"))
      assert_equal 200, status
      assert reached
    end
    assert_equal 0, @api.count(:decide)
    assert_equal "noop", c.decide(env_for("GET", "/", "UA")).source
    assert_equal 1, logs.count("402")
    clock.advance(3601)
    c.decide(env_for("GET", "/", "UA"))
    assert_equal 2, logs.count("402")
  end

  def test_unreachable_keeps_cached_jwt_until_expiry
    clock = FakeClock.new
    @api.jwt_exp = (clock.call + 100).to_i
    c = new_client(clock: clock)
    lic = c.instance_variable_get(:@license)
    refute_nil lic.jwt
    @api.license_status = 503
    lic.refresh_once
    refute_nil lic.jwt, "a failed refresh keeps the cached license"
    clock.advance(101)
    assert_nil lic.jwt
    assert_equal "noop", c.decide(env_for("GET", "/", "UA")).source
  end

  def test_hanging_license_costs_one_ready_timeout_in_total
    server = TCPServer.new("127.0.0.1", 0)
    held = []
    acceptor = Thread.new { loop { held << server.accept } }
    c = Fencepost::Client.new(key: "fp_test_dev", api_url: "http://127.0.0.1:#{server.addr[1]}",
                              ready_timeout: 0.04, logger: ->(_m) {})
    t = Process.clock_gettime(Process::CLOCK_MONOTONIC)
    assert_equal "noop", c.decide(env_for("GET", "/", "UA")).source
    assert_operator Process.clock_gettime(Process::CLOCK_MONOTONIC) - t, :<, 0.2
    t = Process.clock_gettime(Process::CLOCK_MONOTONIC)
    5.times { c.decide(env_for("GET", "/", "UA")) }
    assert_operator Process.clock_gettime(Process::CLOCK_MONOTONIC) - t, :<, 0.02,
                    "the boot wait must be paid once, not per request"
  ensure
    c&.close
    acceptor&.kill
    held&.each(&:close)
    server&.close
  end

  def test_jwt_expiry_decoding
    assert_equal 1_900_000_000, Fencepost::License.decode_jwt_expiry(FakeAPI.fake_jwt(1_900_000_000))
    assert_nil Fencepost::License.decode_jwt_expiry("garbage")
  end
end

class CacheBehaviourTest < Minitest::Test
  include FencepostTestHelpers

  def test_ttl_is_honoured
    clock = FakeClock.new
    @api.verdict({ "verdict" => "allow", "ttl" => 30 })
    c = new_client(clock: clock)
    env = env_for("GET", "/", "UA")
    assert_equal "api", c.decide(env).source
    assert_equal "cache", c.decide(env).source
    assert_equal 1, @api.count(:decide)
    clock.advance(31)
    assert_equal "api", c.decide(env).source
  end

  def test_challenge_and_charge_and_ttl0_never_cached
    c = new_client
    [{ "verdict" => "allow", "ttl" => 0 },
     { "verdict" => "allow", "ttl" => 60, "challenge_required" => true, "challenge" => "t" },
     { "verdict" => "allow", "ttl" => 60, "charged" => true, "headers" => { "crawler-charged" => "USD 0.01" } },
     { "verdict" => "block", "ttl" => 60, "status" => 402 }].each_with_index do |doc, i|
      @api.verdict(doc)
      env = env_for("GET", "/", "UA#{i}")
      c.decide(env)
      assert_equal "api", c.decide(env).source, doc.inspect
    end
    assert_equal 0, c.cache.size
  end
end

class EnforceTest < Minitest::Test
  include FencepostTestHelpers

  def enforce(doc, **cfg)
    @api.verdict(doc)
    serve(new_client(mode: "enforce", **cfg), env_for("GET", "/blog/x", GPTBOT_UA))
  end

  def test_limit
    status, headers, body, reached = enforce({ "verdict" => "limit", "ttl" => 0 })
    assert_equal 429, status
    refute reached
    assert_equal "60", headers["retry-after"]
    assert_match(/\AToo many requests\. \(fencepost request [0-9A-Z]{26}\)\n\z/, body)
    assert_equal body.bytesize.to_s, headers["content-length"]
  end

  def test_limit_retry_after_is_ttl
    _, headers, = enforce({ "verdict" => "limit", "ttl" => 7 })
    assert_equal "7", headers["retry-after"]
  end

  def test_block_status_from_server_then_policy
    status, = enforce({ "verdict" => "block", "status" => 451 })
    assert_equal 451, status
    @api.policy = { "block_status" => 410 }
    status, = enforce({ "verdict" => "block", "status" => 200 })
    assert_equal 410, status
    @api.policy = nil
    status, headers, = enforce({ "verdict" => "block" })
    assert_equal 403, status
    assert_equal "text/plain; charset=utf-8", headers["content-type"]
  end

  def test_cache_hint_passes
    status, headers, _, reached = enforce({ "verdict" => "cache", "ttl" => 120 })
    assert_equal 200, status
    assert reached
    assert_equal "120", headers["x-fencepost-cache-hint"]
  end

  def test_tarpit_waits_then_passes
    t0 = Process.clock_gettime(Process::CLOCK_MONOTONIC)
    status, _, _, reached = enforce({ "verdict" => "tarpit" }, tarpit_delay: 0.2)
    assert_operator Process.clock_gettime(Process::CLOCK_MONOTONIC) - t0, :>=, 0.2
    assert_equal 200, status
    assert reached
    assert_equal 5.0, new_client(tarpit_delay: 60).instance_variable_get(:@tarpit), "capped at 5 s"
  end

  def test_head_gets_no_body
    @api.verdict({ "verdict" => "block" })
    status, headers, body, = serve(new_client(mode: "enforce"), env_for("HEAD", "/", "UA"))
    assert_equal 403, status
    assert_equal "", body
    refute_equal "0", headers["content-length"]
  end

  def test_payment_required_402_with_allowlisted_headers_and_body
    status, headers, body, reached = enforce({
                                               "verdict" => "block", "status" => 402, "ttl" => 0, "mode" => "enforce",
                                               "headers" => { "crawler-price" => "USD 0.002", "Set-Cookie" => "pwn=1",
                                                              "crawler-x" => "a\r\nLocation: https://evil" },
                                               "body" => "Payment required.", "charge" => { "outcome" => "payment_required" }
                                             })
    assert_equal 402, status
    refute reached
    assert_equal "USD 0.002", headers["crawler-price"]
    assert_nil headers["set-cookie"], "Set-Cookie is never applied"
    assert_nil headers["crawler-x"], "CRLF values are dropped"
    assert_nil headers["location"]
    assert_match(/\APayment required\.\n\(fencepost request [0-9A-Z]{26}\)\n\z/, body)
  end

  def test_oversized_body_falls_back_to_default
    _, _, body, = enforce({ "verdict" => "block", "status" => 402, "body" => "x" * 3000 })
    assert_match(/\AAccess denied\./, body)
  end

  def test_charged_allow_passes_with_header
    @api.verdict({ "verdict" => "allow", "status" => 200, "charged" => true, "ttl" => 0,
                   "headers" => { "crawler-charged" => "USD 0.002" } })
    c = new_client(mode: "enforce")
    status, headers, body, reached = serve(c, env_for("GET", "/blog/x", GPTBOT_UA, { "crawler-max-price" => "USD 0.01" }))
    assert_equal 200, status
    assert reached
    assert_equal "origin", body
    assert_equal "USD 0.002", headers["crawler-charged"]
    assert_equal [["crawler-max-price", "USD 0.01"]], @api.last_decide["hdr"]
    assert_equal true, c.decide(env_for("GET", "/blog/x", GPTBOT_UA)).charged
  end

  def test_monitor_never_enforces_or_adds_pay_headers
    status, headers, _, reached = enforce({ "verdict" => "block", "status" => 200, "mode" => "monitor",
                                            "headers" => { "crawler-price" => "USD 0.002" } })
    assert_equal 200, status
    assert reached
    assert_nil headers["crawler-price"]
    refute_nil headers["x-fencepost-request-id"]
  end
end

class ModeTest < Minitest::Test
  include FencepostTestHelpers

  def test_server_enforce_wins_over_local_monitor
    @api.verdict({ "verdict" => "block", "mode" => "enforce" })
    status, _, _, reached = serve(new_client(mode: "monitor"), env_for("GET", "/", "UA"))
    assert_equal 403, status
    refute reached
  end

  def test_server_monitor_wins_over_local_enforce
    @api.verdict({ "verdict" => "block", "mode" => "monitor" })
    c = new_client(mode: "enforce")
    status, = serve(c, env_for("GET", "/", "UA"))
    assert_equal 200, status
    d = c.decide(env_for("GET", "/", "UA2"))
    assert_equal "monitor", d.mode
    refute d.enforced
  end

  def test_modeless_decision_uses_local_default
    @api.verdict({ "verdict" => "block" })
    assert_equal 403, serve(new_client(mode: "enforce"), env_for("GET", "/", "UA")).first
    assert_equal 200, serve(new_client, env_for("GET", "/", "UA")).first, "default is monitor"
    assert_equal 200, serve(new_client(mode: "bogus"), env_for("GET", "/", "UA")).first
  end

  def test_off_is_a_kill_switch
    @api.verdict({ "verdict" => "block", "mode" => "enforce" })
    c = new_client(mode: "off")
    status, headers, _, reached = serve(c, env_for("GET", "/", "UA"))
    assert_equal 200, status
    assert reached
    assert_equal({ "content-type" => "text/plain" }, headers, "no headers at all")
    assert_equal "off", c.decide(env_for("GET", "/", "UA")).source
    sleep 0.05
    assert_equal 0, @api.calls, "zero network calls"
  end

  def test_routes_bypass
    c = new_client(routes: ["/blog/:path*"], mode: "enforce")
    @api.verdict({ "verdict" => "block" })
    status, headers, _, reached = serve(c, env_for("GET", "/shop", "UA"))
    assert_equal 200, status
    assert reached
    assert_nil headers["x-fencepost-request-id"]
    assert_equal 0, @api.count(:decide)
    assert_equal 403, serve(c, env_for("GET", "/blog/a", "UA")).first
  end
end

class ChallengeTest < Minitest::Test
  include FencepostTestHelpers

  HTML = "text/html,application/xhtml+xml"

  def setup
    super
    @api.verdict({ "verdict" => "allow", "ttl" => 60, "mode" => "enforce", "challenge_required" => true,
                   "challenge" => "eyJhIjoiYiJ9.c2ln", "challenge_difficulty" => 18 })
  end

  def test_html_navigation_gets_the_page_with_query_kept
    status, headers, body, reached = serve(new_client, env_for("GET", "/blog/x?a=1", BROWSER_UA, { "accept" => HTML }))
    assert_equal 200, status
    refute reached
    assert_equal "text/html; charset=utf-8", headers["content-type"]
    assert_equal "no-store", headers["cache-control"]
    assert_equal Fencepost::Challenge.page("eyJhIjoiYiJ9.c2ln", 18, "/blog/x?a=1"), body
    assert_includes body, '"returnTo":"/blog/x?a=1"'
  end

  def test_never_api_calls_assets_or_the_marker_reload
    c = new_client
    [env_for("GET", "/api/x", BROWSER_UA, { "accept" => "application/json" }),
     env_for("GET", "/app.css", BROWSER_UA, { "accept" => HTML }),
     env_for("GET", "/blog/x?a=1&__fp_c=1", BROWSER_UA, { "accept" => HTML })].each do |env|
      _, _, body, reached = serve(c, env)
      assert reached, env["PATH_INFO"]
      assert_equal "origin", body
    end
  end

  def test_monitor_never_challenges
    @api.verdict({ "verdict" => "allow", "mode" => "monitor", "challenge_required" => true, "challenge" => "t" })
    _, _, _, reached = serve(new_client(mode: "enforce"), env_for("GET", "/", BROWSER_UA, { "accept" => HTML }))
    assert reached
  end
end

class EventsTest < Minitest::Test
  include FencepostTestHelpers

  def test_batches_at_fifty
    c = new_client
    50.times { |i| @api.verdict({ "verdict" => "block" }) if i.zero?; c.decide(env_for("GET", "/", "UA#{i}")) }
    wait_for("a full batch") { @api.batches == 1 }
    assert_equal 50, @api.events.size
  end

  def test_flush_interval
    c = new_client(flush_interval: 0.05)
    @api.verdict({ "verdict" => "block" })
    c.decide(env_for("GET", "/", "UA"))
    wait_for("interval flush") { @api.events.size == 1 }
  end

  def test_sampling_and_fields
    @api.tables_inline = sample_tables
    c = new_client(site: "site_x")
    20.times { |i| c.decide(env_for("GET", "/p?q=secret", "UA#{i}", { "referer" => "https://www.news.example/x?y" })) }
    @api.verdict({ "verdict" => "block", "family" => "openai:gptbot", "verified" => true, "score" => 90 })
    c.decide(env_for("GET", "/blog", GPTBOT_UA))
    @api.verdict({ "verdict" => "allow", "charged" => true, "headers" => { "crawler-charged" => "USD 0.01" } })
    c.decide(env_for("GET", "/blog", GPTBOT_UA))
    c.close
    ev = @api.events
    allows = ev.select { |e| e["verdict"] == "allow" && !e.key?("charged") }
    assert_equal 2, allows.size, "1 allow in 10"
    assert(allows.all? { |e| e["sample_rate"] == 10 })
    allow = allows.first
    assert_equal %w[rid ts site ip ua path method verdict source mode verified referer_host sample_rate], allow.keys
    assert_equal "/p", allow["path"]
    assert_equal "news.example", allow["referer_host"]
    assert_equal false, allow["verified"]
    block = ev.find { |e| e["verdict"] == "block" }
    assert_equal 1, block["sample_rate"]
    assert_equal true, block["verified"]
    assert_equal 90, block["score"]
    assert_equal "openai:gptbot", block["family"]
    charged = ev.find { |e| e["charged"] == true }
    refute_nil charged, "a charged allow is never sampled away"
    assert_equal 1, charged["sample_rate"]
    assert_operator charged["ts"], :>, 1_600_000_000_000, "epoch milliseconds"
  end

  def test_flagged_allows_are_kept
    @api.decide_fn = ->(_) { [500, {}, 0] }
    c = new_client(on_error: "allow-flagged")
    3.times { |i| c.decide(env_for("GET", "/", "UA#{i}")) }
    c.close
    assert_equal 3, @api.events.size
    assert(@api.events.all? { |e| e["flagged"] == true && e["sample_rate"] == 1 })
  end

  def test_slow_events_endpoint_never_blocks_requests
    @api.events_hang = true
    c = new_client(flush_interval: 0.01)
    @api.verdict({ "verdict" => "block" })
    t0 = Process.clock_gettime(Process::CLOCK_MONOTONIC)
    60.times { |i| c.decide(env_for("GET", "/", "UA#{i}")) }
    assert_operator Process.clock_gettime(Process::CLOCK_MONOTONIC) - t0, :<, 2.0
    @api.events_hang = false
  end
end

class FailOpenTest < Minitest::Test
  include FencepostTestHelpers

  def test_internals_raising_at_every_stage_fail_open
    %w[routes extract fastpath decide enforce].each do |stage|
      @api.verdict({ "verdict" => "block", "mode" => "enforce" })
      c = new_client(mode: "enforce", hook: ->(s) { raise "boom at #{s}" if s == stage })
      status, headers, body, reached = serve(c, env_for("GET", "/", "UA"))
      assert_equal 200, status, stage
      assert reached, stage
      assert_equal "origin", body
      refute_nil headers["x-fencepost-request-id"]
      assert_equal "error", c.decide(env_for("GET", "/", "UA")).source
    end
  end

  def test_broken_internals_and_frozen_headers_never_raise
    c = new_client(mode: "enforce")
    c.instance_variable_set(:@cache, Object.new) # every cache call raises NoMethodError
    app = ->(_env) { [200, { "x" => "y" }.freeze, ["ok"]] }
    status, = Fencepost::Middleware.new(app, client: c).call(env_for("GET", "/", "UA"))
    assert_equal 200, status
    assert_nil c.apply({}, nil)
    assert_equal "allow", c.decide(nil).verdict
  end

  def test_app_exceptions_are_not_swallowed
    c = new_client
    app = ->(_env) { raise ArgumentError, "app bug" }
    assert_raises(ArgumentError) { Fencepost::Middleware.new(app, client: c).call(env_for("GET", "/", "UA")) }
  end

  def test_bad_config_never_raises
    c = Fencepost::Client.new(key: "k", api_url: "http://[bad", logger: LogSink.new)
    @clients << c
    assert_equal "allow", c.decide(env_for("GET", "/", "UA")).verdict
  end

  def test_close_is_idempotent_and_passes
    c = new_client(mode: "enforce")
    c.close
    c.close
    @api.verdict({ "verdict" => "block" })
    assert_equal "noop", c.decide(env_for("GET", "/", "UA")).source
  end
end
