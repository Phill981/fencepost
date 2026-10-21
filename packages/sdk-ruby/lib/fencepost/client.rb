# frozen_string_literal: true

require "json"
require "securerandom"
require_relative "http"
require_relative "cidr"
require_relative "routes"
require_relative "extract"
require_relative "fastpath"
require_relative "cache"
require_relative "paycrawl"
require_relative "challenge"
require_relative "license"
require_relative "events"
require_relative "keepalive"

module Fencepost
  # The enforcement plan for one request. +kind+ is "pass" (forward the
  # request, adding +headers+ to the response after waiting +delay+ seconds)
  # or "respond" (terminate it with +status+, +headers+ and +body+).
  Plan = Struct.new(:kind, :headers, :status, :body, :delay, keyword_init: true)

  # The outcome for one request. Client#decide never raises: every internal
  # failure yields an allow decision (fail-open).
  #
  # +charged+ (pay-per-crawl, beta) is nil unless this was a charge decision;
  # true for a charged allow, false for a payment demand or a would-charge.
  Decision = Struct.new(:verdict, :request_id, :mode, :enforced, :source, :plan, :score,
                        :family, :verified, :ttl, :reason, :flagged, :charged, keyword_init: true) do
    def enforced?
      enforced == true
    end

    def respond?
      plan&.kind == Client::PLAN_RESPOND
    end
  end

  # A configured Fencepost SDK instance. Safe for concurrent use and fork
  # aware: background threads start lazily on the first request in each
  # process, so preloading app servers (Puma cluster, Unicorn, Passenger)
  # need no hook.
  class Client
    DECIDE_TIMEOUT = 0.025
    MAX_TARPIT = 5.0
    DEFAULT_TARPIT = 2.0
    DEFAULT_API_URL = "https://api.fencepost.dev"
    DEFAULT_READY_TIMEOUT = 0.5
    CLOSE_WAIT = 2.0

    HEADER_REQUEST_ID = "X-Fencepost-Request-Id"
    HEADER_CACHE_HINT = "X-Fencepost-Cache-Hint"
    HEADER_FLAGGED = "X-Fencepost-Flagged"

    MODE_MONITOR = "monitor"
    MODE_ENFORCE = "enforce"
    MODE_OFF = "off"
    ON_ERROR_ALLOW = "allow"
    ON_ERROR_ALLOW_FLAGGED = "allow-flagged"

    PLAN_PASS = "pass"
    PLAN_RESPOND = "respond"

    SOURCE_FASTPATH = "fastpath"
    SOURCE_CACHE = "cache"
    SOURCE_API = "api"
    SOURCE_ERROR = "error"
    SOURCE_NOOP = "noop"
    SOURCE_BYPASS = "bypass"
    SOURCE_OFF = "off"

    CROCKFORD = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"

    InvalidResponse = Class.new(StandardError)

    attr_reader :mode, :routes, :cache

    # Options (only +key+ is required; without it the SDK warns once and
    # passes everything):
    #
    # key:: Fencepost secret key (fp_live_... / fp_test_...).
    # api_url:: defaults to $FENCEPOST_API_URL, else https://api.fencepost.dev.
    # site:: site identifier sent with decide and event calls.
    # mode:: "monitor" (default) | "enforce": the default for decisions that
    #        carry no mode of their own; a mode from the decision API always
    #        wins. "off" is the kill switch. Anything else means "monitor".
    # routes:: path patterns; requests matching none bypass the SDK (matched
    #          case-insensitively against the normalised path).
    # on_error:: "allow" (default) | "allow-flagged".
    # tarpit_delay:: seconds (default 2, capped at 5).
    # trusted_proxies:: proxies whose X-Forwarded-For entries are believed:
    #                    CIDRs, addresses, "loopback", "private", or a
    #                    platform ("cloudflare", "vercel", "fly", "netlify";
    #                    counted only without a socket peer, from its published
    #                    ranges or through a trusted proxy). nil: the socket
    #                    peer only, no header is read (warned once when
    #                    X-Forwarded-For is present); [] trusts nothing.
    #                    README "Client IP and proxies".
    # trust_proxy:: legacy, ignored with trusted_proxies: shorthand for
    #               trusted_proxies: %w[loopback private] (no longer the
    #               leftmost X-Forwarded-For).
    # max_cache_entries:: verdict LRU bound (default 10000).
    # ready_timeout:: seconds the first requests wait for the license (0.5).
    # flush_interval:: event flush interval in seconds (5).
    # license_refresh:: license refresh interval in seconds (6 h).
    # license_retry:: first retry delay while no license was obtained yet
    #                 (5 s; doubles per try, at most 5 min apart).
    # keep_alive:: idle keep-alive (README "Keep-alive"): nil = on, except in
    #              a serverless function; true forces it on, false switches it off.
    # keep_alive_interval:: seconds between keep-alives (300).
    # logger:: a Logger (gets #warn) or a callable; default Kernel#warn.
    def initialize(key: nil, api_url: nil, site: nil, mode: nil, routes: nil, on_error: nil,
                   tarpit_delay: nil, trust_proxy: false, trusted_proxies: nil, max_cache_entries: nil,
                   ready_timeout: nil, flush_interval: nil, license_refresh: nil,
                   license_retry: nil, keep_alive: nil, keep_alive_interval: nil,
                   logger: nil, clock: nil, hook: nil)
      @clock = clock || -> { Time.now.to_f }
      @hook = hook
      @logger = build_logger(logger)
      @mode = MODE_MONITOR
      @off = false
      @closed = false
      @warned_no_key = false
      @pid = nil
      @start_mutex = Mutex.new

      url = api_url.to_s
      url = ENV["FENCEPOST_API_URL"].to_s if url.empty?
      url = DEFAULT_API_URL if url.empty?
      @api_url = url.sub(%r{/+\z}, "")
      @site = site.to_s
      @routes = Array(routes).map(&:to_s)
      @on_error = on_error.to_s == ON_ERROR_ALLOW_FLAGGED ? ON_ERROR_ALLOW_FLAGGED : ON_ERROR_ALLOW
      tarpit = tarpit_delay.is_a?(Numeric) ? tarpit_delay.to_f : DEFAULT_TARPIT
      @tarpit = tarpit.clamp(0.0, MAX_TARPIT)
      @warned_xff = false
      # trust_proxy (legacy) is shorthand for trusted_proxies: loopback + private.
      @trust = trust_proxy == true ? ClientIp.compile(%w[loopback private]) : nil
      unless trusted_proxies.nil?
        @trust = ClientIp.compile(trusted_proxies)
        unless @trust.invalid.empty?
          log("[fencepost] trusted_proxies ignores #{@trust.invalid.map(&:inspect).join(', ')} " \
              "(not a preset, address or CIDR)")
        end
      end
      @ready_timeout = ready_timeout.is_a?(Numeric) && ready_timeout.positive? ? ready_timeout.to_f : DEFAULT_READY_TIMEOUT
      @cache = Cache.new(max_cache_entries, @clock)

      case mode.to_s.strip.downcase
      when MODE_ENFORCE then @mode = MODE_ENFORCE
      when MODE_OFF
        # Kill switch: no license thread, no reporter, nothing.
        @off = true
        return
      end

      return if key.to_s.empty?

      @http = Http.new(@api_url)
      @license = License.new(key: key.to_s, http: @http, clock: @clock, logger: @logger,
                             refresh: license_refresh, on_ready: -> { @http.warm },
                             retry_base: license_retry)
      @events = Events.new(http: @http, jwt: -> { @license.jwt }, interval: flush_interval)
      @last_decide_at = nil
      @keep_alive_reason = if keep_alive == false then "keep_alive: false"
                           elsif keep_alive == true then nil
                           else KeepAlive.unavailable_reason
                           end
      if @keep_alive_reason.nil?
        @keep_alive = KeepAlive.new(http: @http, jwt: -> { @license.jwt }, interval: keep_alive_interval,
                                    last_contact: -> { [@last_decide_at, @events.last_post_at].compact.max })
      end
      at_exit { close }
    rescue Exception => e # rubocop:disable Lint/RescueException
      raise if Fencepost.fatal?(e)

      # A bad config degrades to a pass-through no-op.
      @license = nil
      @events = nil
      @closed = true
    end

    def off?
      @off
    end

    # Why the idle keep-alive does not run ("keep_alive: false", a serverless
    # function), or nil while it runs (or there is no key).
    attr_reader :keep_alive_reason

    # Stops background work and flushes pending events (waiting at most
    # 2 s). Safe to call more than once; the client then passes everything.
    def close
      return if @closed

      @closed = true
      @license&.stop
      @keep_alive&.stop
      @events&.stop(CLOSE_WAIT) if @pid == Process.pid
      @http&.close
    rescue StandardError
      nil
    end

    # Starts the background threads in this process (idempotent, fork aware).
    # Called on the first request; call it yourself to fetch the license at
    # boot instead.
    def start
      return self if @off || @license.nil? || @closed || @pid == Process.pid

      @start_mutex.synchronize do
        return self if @pid == Process.pid

        forked = !@pid.nil?
        @http.reset_after_fork if forked
        @license.start
        # The boot wait ends for good one ready_timeout after the fetch
        # starts: a hanging license API costs the first requests their share
        # of it, never every request a full one.
        @ready_by = Process.clock_gettime(Process::CLOCK_MONOTONIC) + @ready_timeout
        @events.start
        @keep_alive&.start
        @pid = Process.pid
      end
      self
    rescue StandardError
      self
    end

    # Classifies one Rack request (env) without touching the response. Never
    # raises and never blocks on reporting; it may wait up to 25 ms for the
    # API (and, on the first requests, up to ready_timeout for the license).
    # A tarpit verdict is returned as plan.delay, not slept.
    def decide(env)
      rid = Client.request_id(@clock.call)
      begin
        decide!(env, rid)
      rescue Exception => e # rubocop:disable Lint/RescueException
        raise if Fencepost.fatal?(e)

        pass_decision(rid, SOURCE_ERROR)
      end
    end

    # Carries out a decision: returns a Rack response triple for a "respond"
    # plan, or waits out any tarpit delay and returns nil for a "pass" plan
    # (the caller then calls the app and adds plan.headers). Never raises.
    def apply(env, decision)
      plan = decision&.plan
      return nil if plan.nil?

      if plan.kind == PLAN_RESPOND
        body = plan.body.to_s
        headers = {}
        plan.headers.each { |k, v| headers[k.downcase] = v }
        headers["content-length"] = body.bytesize.to_s
        status = plan.status.to_i.positive? ? plan.status.to_i : 403
        return [status, headers, env["REQUEST_METHOD"] == "HEAD" ? [] : [body]]
      end
      sleep([plan.delay.to_f, MAX_TARPIT].min) if plan.delay.to_f.positive?
      nil
    rescue Exception => e # rubocop:disable Lint/RescueException
      raise if Fencepost.fatal?(e)

      nil
    end

    # ulid-like: 10 chars Crockford base32 time + 16 random.
    def self.request_id(now = Time.now.to_f)
      t = [(now * 1000).to_i, 0].max
      out = +""
      10.times do
        out.prepend(CROCKFORD[t % 32])
        t /= 32
      end
      SecureRandom.random_bytes(16).each_byte { |b| out << CROCKFORD[b & 31] }
      out
    end

    private

    def build_logger(logger)
      if logger.respond_to?(:warn) && !logger.is_a?(Proc)
        ->(msg) { logger.warn(msg) }
      elsif logger.respond_to?(:call)
        logger
      else
        ->(msg) { Kernel.warn(msg) }
      end
    end

    def stage(name)
      @hook&.call(name)
    end

    def log(msg)
      @logger.call(msg)
    rescue StandardError
      nil
    end

    def decide!(env, rid)
      if @off
        return Decision.new(verdict: "allow", request_id: rid, mode: MODE_OFF, enforced: false,
                            source: SOURCE_OFF, plan: Plan.new(kind: PLAN_PASS, headers: {}, delay: 0),
                            score: 0, family: "", verified: false, ttl: 0, reason: "", flagged: false)
      end
      stage("routes")
      unless Routes.match?(Extract.request_path(env), @routes)
        return Decision.new(verdict: "allow", request_id: rid, mode: @mode, enforced: false,
                            source: SOURCE_BYPASS, plan: Plan.new(kind: PLAN_PASS, headers: {}, delay: 0),
                            score: 0, family: "", verified: false, ttl: 0, reason: "", flagged: false)
      end

      if @trust.nil? && !@warned_xff && env.key?("HTTP_X_FORWARDED_FOR")
        @warned_xff = true
        log("[fencepost] requests carry X-Forwarded-For but trusted_proxies is not set: the client " \
            "IP is the socket peer only and X-Forwarded-For is ignored. Behind a proxy, set " \
            "trusted_proxies (README \"Client IP and proxies\").")
      end

      if @license.nil? || @closed
        if @license.nil? && !@warned_no_key
          @warned_no_key = true
          log("[fencepost] no key configured; SDK is a no-op (requests pass through)")
        end
        return pass_decision(rid, SOURCE_NOOP)
      end

      start
      # Wait briefly for the first license fetch; never block for longer.
      unless @license.ready?
        left = (@ready_by || 0) - Process.clock_gettime(Process::CLOCK_MONOTONIC)
        @license.wait_ready(left) if left.positive?
      end
      jwt = @license.jwt
      return pass_decision(rid, SOURCE_NOOP) if jwt.nil? # 402, expired or not loaded

      stage("extract")
      f = Extract.extract(env, @trust)
      tables, policy = @license.snapshot

      flagged = false
      stage("fastpath")
      if (fp = FastPath.decide(f, tables, policy))
        info = fp
        source = SOURCE_FASTPATH
      else
        key = Cache.key(f.ip, f.ua, f.method, f.path)
        if (cached = @cache.get(key))
          info = cached
          source = SOURCE_CACHE
        else
          stage("decide")
          api = call_decide(f, rid, jwt)
          if api
            info = api
            source = SOURCE_API
            # A challenge is per navigation: never cache a challenged verdict.
            # A pay-per-crawl decision is never cached either: every request
            # is priced and ledgered (decide sends ttl 0 anyway).
            @cache.set(key, api, api.ttl) if api.ttl.positive? && !api.challenge_required && !api.charge
          else
            info = FastPath::Info.build(verdict: "allow", reason: "decide-unavailable")
            source = SOURCE_ERROR
            flagged = @on_error == ON_ERROR_ALLOW_FLAGGED
          end
        end
      end

      mode = effective_mode(info.mode)

      stage("enforce")
      if info.challenge_required && !info.challenge.empty? && mode == MODE_ENFORCE &&
         Challenge.can_challenge?(f.path, f.raw_query, Extract.header_value(f.hdr, "accept"))
        d = challenge_decision(info, f.path, f.raw_query, rid, mode)
        if d
          report(f, d)
          return d
        end
      end

      d = build_decision(info, source, mode, rid, flagged, policy)
      report(f, d)
      d
    end

    # The decision API's mode wins: it is the matched route rule's mode (or
    # the site default) set in the dashboard, so flipping a route to enforce
    # there takes effect with no redeploy. The configured mode is only the
    # default for decisions that carry none (fast-path, fail-open).
    def effective_mode(server)
      server == MODE_MONITOR || server == MODE_ENFORCE ? server : @mode
    end

    def utf8(s)
      s.to_s.dup.force_encoding(Encoding::UTF_8).scrub("�")
    end

    # Behaviour 3: POST /v1/decide with a hard 25 ms deadline.
    def call_decide(f, rid, jwt)
      # A signed request sends the exact path its signature covers; the
      # decision API normalises it before matching routes.
      path = f.raw_path.to_s.empty? ? f.path : f.raw_path
      path += "?#{f.query}" unless f.query.empty?
      body = {
        "site" => @site.empty? ? nil : @site,
        "rid" => rid, "ip" => utf8(f.ip), "method" => utf8(f.method), "path" => utf8(path),
        "ua" => utf8(f.ua)
      }
      body["authority"] = utf8(f.authority) unless f.authority.empty?
      body["hdr"] = f.hdr.map { |n, v| [n, utf8(v)] }
      body["ja4"] = nil
      body["tok"] = f.tok.empty? ? nil : utf8(f.tok)

      @last_decide_at = Process.clock_gettime(Process::CLOCK_MONOTONIC)
      res = @http.request("POST", "/v1/decide",
                          headers: { "Authorization" => "Bearer #{jwt}", "Content-Type" => "application/json" },
                          body: JSON.generate(body), timeout: DECIDE_TIMEOUT, pooled: true)
      return nil if res.nil? || !res[0].between?(200, 299)

      parse_decide(JSON.parse(res[1]))
    rescue Exception => e # rubocop:disable Lint/RescueException
      raise if Fencepost.fatal?(e)

      nil
    end

    def typed(dr, key, klass, default)
      v = dr[key]
      return default if v.nil?
      raise InvalidResponse, key unless Array(klass).any? { |k| v.is_a?(k) }

      v
    end

    # Validates a decide response the way the Go SDK's JSON decoding does: a
    # field of the wrong type makes the whole response invalid (fail open).
    def parse_decide(dr)
      return nil unless dr.is_a?(Hash) && FastPath.valid_verdict?(dr["verdict"])

      bool = [TrueClass, FalseClass]
      body = typed(dr, "body", String, "")
      charged_raw = typed(dr, "charged", bool, nil)
      info = FastPath::Info.build(
        verdict: dr["verdict"],
        challenge_required: typed(dr, "challenge_required", bool, false),
        challenge: typed(dr, "challenge", String, ""),
        challenge_difficulty: typed(dr, "challenge_difficulty", Integer, 0),
        score: typed(dr, "score", Integer, 0),
        family: typed(dr, "family", String, ""),
        verified: typed(dr, "verified", bool, false),
        ttl: typed(dr, "ttl", Integer, 0),
        reason: typed(dr, "reason", String, ""),
        status: typed(dr, "status", Integer, 0),
        mode: typed(dr, "mode", String, "")
      )
      info.headers = PayCrawl.safe_headers(dr["headers"])
      info.body = PayCrawl.safe_body(body)
      if PayCrawl.charge_response?(dr, info.headers)
        info.charge = true
        info.charged = charged_raw == true
      end
      info
    rescue InvalidResponse
      nil
    end

    # Serves the proof-of-work page; nil passes the request instead: a
    # challenge is never worth failing a request.
    def challenge_decision(info, path, query, rid, mode)
      return_to = path
      return_to += "?#{query}" unless query.empty?
      html = Challenge.page(info.challenge, info.challenge_difficulty, return_to)
      Decision.new(
        verdict: info.verdict, request_id: rid, mode: mode, enforced: true, source: SOURCE_API,
        score: info.score, family: info.family, verified: info.verified, ttl: 0, reason: "challenge",
        flagged: false, charged: nil,
        plan: Plan.new(kind: PLAN_RESPOND, status: 200, body: html, delay: 0, headers: {
                         "Content-Type" => "text/html; charset=utf-8",
                         "Cache-Control" => "no-store",
                         HEADER_REQUEST_ID => rid
                       })
      )
    rescue StandardError
      nil
    end

    # Behaviour 4: the enforcement plan. Monitor never enforces.
    def build_decision(info, source, mode, rid, flagged, policy)
      headers = { HEADER_REQUEST_ID => rid }
      headers[HEADER_FLAGGED] = "1" if flagged
      plan = Plan.new(kind: PLAN_PASS, headers: headers, delay: 0)
      enforced = false

      if mode == MODE_ENFORCE
        # Pay-per-crawl headers (crawler-price on a 402, crawler-charged on a
        # charged allow), allowlisted to crawler-* names. Never in monitor.
        headers.merge!(info.headers)
        case info.verdict
        when "cache"
          # Serving snapshots is the platform's job in v1: pass with a hint.
          headers[HEADER_CACHE_HINT] = info.ttl.positive? ? info.ttl.to_s : "1"
          enforced = true
        when "limit"
          headers["Retry-After"] = (info.ttl.positive? ? info.ttl : 60).to_s
          headers["Content-Type"] = "text/plain; charset=utf-8"
          plan = Plan.new(kind: PLAN_RESPOND, status: 429, headers: headers, delay: 0,
                          body: "Too many requests. (fencepost request #{rid})\n")
          enforced = true
        when "tarpit"
          plan.delay = @tarpit
          enforced = true
        when "block"
          status = 403
          bs = policy.is_a?(Hash) ? policy["block_status"] : nil
          if info.status.between?(400, 599)
            status = info.status
          elsif bs.is_a?(Integer) && bs.between?(400, 599)
            status = bs
          end
          headers["Content-Type"] = "text/plain; charset=utf-8"
          body = "Access denied. (fencepost request #{rid})\n"
          unless info.body.empty?
            # A pay-per-crawl 402: decide's explanation, then the request id.
            body = info.body
            body += "\n" unless body.end_with?("\n")
            body += "(fencepost request #{rid})\n"
          end
          plan = Plan.new(kind: PLAN_RESPOND, status: status, headers: headers, body: body, delay: 0)
          enforced = true
        end
      end

      Decision.new(verdict: info.verdict, request_id: rid, mode: mode, enforced: enforced,
                   source: source, plan: plan, score: info.score, family: info.family,
                   verified: info.verified, ttl: info.ttl, reason: info.reason,
                   flagged: flagged, charged: info.charged)
    end

    def pass_decision(rid, source)
      Decision.new(verdict: "allow", request_id: rid, mode: @mode, enforced: false, source: source,
                   plan: Plan.new(kind: PLAN_PASS, headers: { HEADER_REQUEST_ID => rid }, delay: 0),
                   score: 0, family: "", verified: false, ttl: 0, reason: "", flagged: false)
    end

    # Event fields exactly as the Go SDK sends them, in the same order.
    def report(f, d)
      return if @events.nil?

      e = { "rid" => d.request_id, "ts" => (@clock.call * 1000).to_i }
      e["site"] = @site unless @site.empty?
      e.merge!("ip" => utf8(f.ip), "ua" => utf8(f.ua), "path" => utf8(f.path), "method" => utf8(f.method),
               "verdict" => d.verdict, "source" => d.source, "mode" => d.mode)
      e["family"] = d.family unless d.family.to_s.empty?
      e["score"] = d.score if d.score.to_i != 0
      e["flagged"] = true if d.flagged
      e["charged"] = d.charged unless d.charged.nil?
      e["verified"] = d.verified == true
      e["referer_host"] = f.referer_host.to_s
      @events.record(e)
    rescue StandardError
      nil
    end
  end
end
