# frozen_string_literal: true

module Fencepost
  # Idle keep-alive. Without traffic the SDK makes no authenticated call, so
  # the dashboard would show an idle site as stale. About every 5 minutes
  # (+-10 %), and only when no decide call or event batch went out in that
  # time, POST /v1/heartbeat with the license jwt. A background thread (Ruby
  # does not wait for it at exit), never raises, never on the request path.
  class KeepAlive
    INTERVAL = 300.0
    TIMEOUT = 5.0
    JITTER = 0.1

    attr_reader :interval, :sent, :failed

    # Why no background thread can run between requests here, or nil.
    def self.unavailable_reason(env = ENV)
      return nil if env["AWS_LAMBDA_FUNCTION_NAME"].to_s.empty? && env["FUNCTION_TARGET"].to_s.empty?

      "serverless function: frozen between invocations; the site reports while it serves traffic"
    end

    def initialize(http:, jwt:, last_contact:, interval: INTERVAL, timeout: TIMEOUT)
      @http = http
      @jwt = jwt
      @last_contact = last_contact
      @interval = interval.is_a?(Numeric) && interval.positive? ? interval.to_f : INTERVAL
      @timeout = timeout
      @sent = 0
      @failed = 0
      @thread = nil
      init_sync
    end

    def init_sync
      @mutex = Mutex.new
      @cond = ConditionVariable.new
      @stopping = false
    end

    # Starts (or, after a fork, restarts) the thread.
    def start
      init_sync
      @thread = Thread.new { run }
      @thread.name = "fencepost-keepalive" if @thread.respond_to?(:name=)
      @thread.report_on_exception = false
      self
    end

    def stop
      @mutex.synchronize do
        @stopping = true
        @cond.broadcast
      end
    end

    # One keep-alive, if due. Public for tests; the thread calls it.
    def tick
      jwt = @jwt.call
      return if jwt.nil? || jwt.empty? # no license yet (or 402): the license retry handles that

      last = @last_contact.call
      return if last && monotonic - last < @interval * (1 - JITTER)

      @sent += 1
      res = @http.request("POST", "/v1/heartbeat", headers: { "Authorization" => "Bearer #{jwt}" },
                                                   timeout: @timeout, limit: 4096)
      @failed += 1 if res.nil? || !res[0].between?(200, 299)
    rescue Exception => e # rubocop:disable Lint/RescueException
      raise if Fencepost.fatal?(e)

      @failed += 1
    end

    private

    def monotonic
      Process.clock_gettime(Process::CLOCK_MONOTONIC)
    end

    def run
      loop do
        stop_now = @mutex.synchronize do
          @cond.wait(@mutex, @interval * (1 - JITTER + (rand * 2 * JITTER))) unless @stopping
          @stopping
        end
        break if stop_now

        tick
      end
    rescue Exception => e # rubocop:disable Lint/RescueException
      raise if Fencepost.fatal?(e)
    end
  end
end
