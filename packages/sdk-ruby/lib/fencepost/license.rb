# frozen_string_literal: true

require "json"
require "uri"
require_relative "fastpath"

module Fencepost
  # Behaviour 6: GET /v1/license on first use and every 6 h, in a background
  # thread. 402 turns the SDK into a no-op (warned at most once per hour); an
  # unreachable API keeps the cached jwt + tables until the jwt expires, then
  # no-op. The license lives in memory only.
  class License
    REFRESH_DEFAULT = 6 * 3600
    JWT_FALLBACK_TTL = 24 * 3600
    WARN_INTERVAL = 3600
    FETCH_TIMEOUT = 10.0
    # While no license was obtained yet: retry after 5 s, doubling, at most
    # 5 min apart, each wait +-20 % (the same schedule in every SDK).
    RETRY_BASE = 5.0
    RETRY_MAX = 300.0
    MAX_TABLES_BYTES = 16 << 20

    State = Struct.new(:jwt, :tables, :policy, :expires_at, keyword_init: true)

    attr_reader :refresh

    def initialize(key:, http:, clock:, logger:, refresh: REFRESH_DEFAULT, on_ready: nil, retry_base: RETRY_BASE)
      @key = key
      @http = http
      @clock = clock
      @logger = logger
      @refresh = refresh.is_a?(Numeric) && refresh.positive? ? refresh : REFRESH_DEFAULT
      @on_ready = on_ready
      @retry_base = retry_base.is_a?(Numeric) && retry_base.positive? ? retry_base.to_f : RETRY_BASE
      @state = nil
      @payment_required = false
      @last_warn = nil
      @ready = false
      @notified = false
      @stopping = false
      @thread = nil
      init_sync
    end

    def init_sync
      @mutex = Mutex.new
      @cond = ConditionVariable.new
      @warn_mutex = Mutex.new
    end

    # Starts (or, after a fork, restarts) the refresh thread.
    def start
      init_sync
      @stopping = false
      @thread = Thread.new { run }
      @thread.name = "fencepost-license" if @thread.respond_to?(:name=)
      @thread.report_on_exception = false
      self
    end

    def stop
      @mutex.synchronize do
        @stopping = true
        @cond.broadcast
      end
    end

    # Waits at most +timeout+ seconds for the first fetch to finish.
    def wait_ready(timeout)
      deadline = Process.clock_gettime(Process::CLOCK_MONOTONIC) + timeout
      @mutex.synchronize do
        until @ready || @stopping
          left = deadline - Process.clock_gettime(Process::CLOCK_MONOTONIC)
          break if left <= 0

          @cond.wait(@mutex, left)
        end
        @ready
      end
    end

    def ready?
      @ready
    end

    # Delay before bootstrap retry +attempt+ (0-based): capped doubling, +-20 %.
    def retry_delay(attempt)
      delay = [@retry_base * (2**[attempt, 30].min), [RETRY_MAX, @retry_base].max].min
      delay * (0.8 + (rand * 0.4))
    end

    # The current license jwt, or nil when the SDK must no-op.
    def jwt
      pay, st = @mutex.synchronize { [@payment_required, @state] }
      if pay
        warn("license is 402 (payment required); requests pass through unfiltered")
        return nil
      end
      return nil if st.nil?
      if @clock.call >= st.expires_at
        warn("cached license jwt expired and the API is unreachable; requests pass through unfiltered")
        return nil
      end
      st.jwt
    end

    # [compiled tables, policy hash] of the current license.
    def snapshot
      st = @mutex.synchronize { @state }
      st ? [st.tables, st.policy] : [nil, nil]
    end

    # One fetch. Public for tests; the thread calls it.
    def refresh_once
      err = fetch
      log("[fencepost] license refresh failed: #{err} (keeping cached license)") if err
    rescue Exception => e # rubocop:disable Lint/RescueException
      raise if Fencepost.fatal?(e)

      log("[fencepost] license refresh failed: #{e.class} (keeping cached license)")
    end

    def self.decode_jwt_expiry(jwt)
      parts = jwt.to_s.split(".")
      return nil if parts.length < 2

      b64 = parts[1].delete("=").tr("-_", "+/")
      b64 += "=" * ((4 - (b64.length % 4)) % 4)
      claims = JSON.parse(b64.unpack1("m0"))
      exp = claims.is_a?(Hash) ? claims["exp"] : nil
      exp.is_a?(Numeric) ? exp.to_i : nil
    rescue StandardError
      nil
    end

    private

    def run
      refresh_once
      mark_ready
      attempt = 0
      loop do
        stop_now = @mutex.synchronize do
          if @state.nil? && !@payment_required
            wait = retry_delay(attempt)
            attempt += 1
          else
            wait = @refresh
            attempt = 0
          end
          @cond.wait(@mutex, wait) unless @stopping
          @stopping
        end
        break if stop_now

        refresh_once
        first_license
      end
    rescue Exception => e # rubocop:disable Lint/RescueException
      raise if Fencepost.fatal?(e)
    ensure
      mark_ready
    end

    def mark_ready
      @mutex.synchronize do
        @ready = true
        @cond.broadcast
      end
      first_license
    end

    # Runs on_ready (warming the decide connection) once, when the first
    # license is there: at boot, or after a retry when the boot fetch failed,
    # so the first decide call after a late license does not pay a connect.
    def first_license
      return if @notified || @state.nil?

      @notified = true
      @on_ready&.call
    rescue StandardError
      nil
    end

    # Returns nil on success (including a 402), an error string otherwise.
    def fetch
      res = @http.request("GET", "/v1/license", headers: { "Authorization" => "Bearer #{@key}" },
                                                timeout: FETCH_TIMEOUT, limit: MAX_TABLES_BYTES)
      return "unreachable" if res.nil?

      status, raw = res
      if status == 402
        @mutex.synchronize { @payment_required = true }
        warn("license check returned 402 (payment required); SDK is now a no-op (fail-open)")
        return nil
      end
      return "HTTP #{status}" unless status.between?(200, 299)

      body = JSON.parse(raw)
      return "malformed license response" unless body.is_a?(Hash)

      jwt = body["jwt"]
      return "license response missing jwt" unless jwt.is_a?(String) && !jwt.empty?

      tables = case (t = body["tables"])
               when String then t.empty? ? nil : fetch_tables(t, jwt)
               when Hash then FastPath.compile(t)
               end
      policy = body["policy"].is_a?(Hash) ? body["policy"] : nil
      exp = License.decode_jwt_expiry(jwt) || (@clock.call + JWT_FALLBACK_TTL)
      @mutex.synchronize do
        tables ||= @state&.tables
        @payment_required = false
        @state = State.new(jwt: jwt, tables: tables, policy: policy, expires_at: exp)
      end
      nil
    rescue JSON::ParserError
      "malformed license response"
    end

    def fetch_tables(version, jwt)
      res = @http.request("GET", "/v1/tables/#{URI.encode_www_form_component(version).gsub('+', '%20')}",
                          headers: { "Authorization" => "Bearer #{jwt}" },
                          timeout: FETCH_TIMEOUT, limit: MAX_TABLES_BYTES)
      return nil if res.nil? || res[0] != 200

      # Net::HTTP asks for gzip itself and inflates transparently.
      FastPath.compile(JSON.parse(res[1]))
    rescue StandardError
      nil
    end

    def warn(msg)
      now = @clock.call
      due = @warn_mutex.synchronize do
        next false if @last_warn && now - @last_warn < WARN_INTERVAL

        @last_warn = now
        true
      end
      log("[fencepost] #{msg}") if due
    end

    def log(msg)
      @logger.call(msg)
    rescue StandardError
      nil
    end
  end
end
