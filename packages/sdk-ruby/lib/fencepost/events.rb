# frozen_string_literal: true

require "json"

module Fencepost
  # Behaviour 5: sampled, batched, fire-and-forget reporting to
  # POST /v1/events as {"events":[...]}. A background thread drains a
  # bounded queue; #record never blocks: a full queue drops the event.
  class Events
    QUEUE_SIZE = 1000
    MAX_BATCH = 50
    FLUSH_DEFAULT = 5.0
    ALLOW_SAMPLING = 10
    POST_TIMEOUT = 5.0

    def initialize(http:, jwt:, interval: FLUSH_DEFAULT, sample: ALLOW_SAMPLING)
      @http = http
      @jwt = jwt
      @interval = interval.is_a?(Numeric) && interval.positive? ? interval.to_f : FLUSH_DEFAULT
      @sample = sample
      @allow_n = 0
      @queue = []
      @stopping = false
      @thread = nil
      init_sync
    end

    def init_sync
      @mutex = Mutex.new
      @cond = ConditionVariable.new
    end

    # Starts (or, after a fork, restarts) the flush thread. Events queued in
    # the parent before the fork are not posted twice.
    def start
      init_sync
      @queue = []
      @stopping = false
      @thread = Thread.new { run }
      @thread.name = "fencepost-events" if @thread.respond_to?(:name=)
      @thread.report_on_exception = false
      self
    end

    # Queues an event (a Hash in wire order). Allows are sampled 1-in-10 (the
    # 1st, 11th, ...); every non-allow, every flagged allow and every charged
    # allow is kept.
    def record(event)
      event["sample_rate"] = 1
      charged = event["charged"] == true
      @mutex.synchronize do
        return if @stopping

        if event["verdict"] == "allow" && !event["flagged"] && !charged && @sample > 1
          @allow_n += 1
          return if @allow_n % @sample != 1

          # This kept row stands for the @sample allows it was drawn from.
          event["sample_rate"] = @sample
        end
        return if @queue.size >= QUEUE_SIZE # full: drop rather than block

        @queue << event
        @cond.signal if @queue.size >= MAX_BATCH
      end
    rescue StandardError
      nil
    end

    # Flushes what is queued, waiting at most +wait+ seconds.
    def stop(wait = 2.0)
      @mutex.synchronize do
        @stopping = true
        @cond.broadcast
      end
      @thread&.join(wait)
    rescue StandardError
      nil
    end

    # Monotonic time of the last batch sent with a license, or nil.
    attr_reader :last_post_at

    def pending
      @mutex.synchronize { @queue.size }
    end

    private

    def monotonic
      Process.clock_gettime(Process::CLOCK_MONOTONIC)
    end

    def run
      last = monotonic
      loop do
        batch, done = @mutex.synchronize do
          left = @interval - (monotonic - last)
          @cond.wait(@mutex, left) if !@stopping && @queue.size < MAX_BATCH && left.positive?
          due = monotonic - last >= @interval
          if @stopping
            [@queue.slice!(0, MAX_BATCH) || [], @queue.empty?]
          elsif @queue.size >= MAX_BATCH || due
            [@queue.slice!(0, MAX_BATCH) || [], false]
          else
            [nil, false]
          end
        end
        last = monotonic if batch
        post(batch) if batch && !batch.empty?
        break if done
      end
    rescue Exception => e # rubocop:disable Lint/RescueException
      raise if Fencepost.fatal?(e)
    end

    # Sends one batch; any failure drops it.
    def post(batch)
      jwt = @jwt.call
      return if jwt.nil? || jwt.empty? # no license: drop silently

      @last_post_at = monotonic

      @http.request("POST", "/v1/events",
                    headers: { "Authorization" => "Bearer #{jwt}", "Content-Type" => "application/json" },
                    body: JSON.generate("events" => batch), timeout: POST_TIMEOUT, limit: 4096)
    rescue StandardError
      nil
    end
  end
end
