# frozen_string_literal: true

module Fencepost
  # A bounded LRU with per-entry TTL, keyed ip+ua. Thread-safe.
  class Cache
    DEFAULT_MAX = 10_000

    # decide's answer depends on the path (route rules and their mode,
    # honeypots, challenge and charge routes) but not on the query, so a
    # verdict for "/" is never reused for "/blog/x" while repeat requests for
    # one page stay cached.
    def self.key(ip, ua, method, path)
      "#{ip}\u0000#{ua}\u0000#{method}\u0000#{path}"
    end

    def initialize(max = DEFAULT_MAX, clock = nil)
      @max = max.is_a?(Integer) && max.positive? ? max : DEFAULT_MAX
      @clock = clock || -> { Process.clock_gettime(Process::CLOCK_MONOTONIC) }
      @items = {} # insertion order = recency (oldest first)
      @mutex = Mutex.new
    end

    def get(key)
      @mutex.synchronize do
        entry = @items.delete(key)
        return nil if entry.nil?
        return nil if @clock.call >= entry[1]

        @items[key] = entry # most recent
        entry[0]
      end
    end

    # Stores value for ttl seconds. A ttl of 0 (or less) is never cached.
    def set(key, value, ttl)
      return unless ttl.is_a?(Integer) && ttl.positive?

      @mutex.synchronize do
        @items.delete(key)
        @items.shift while @items.size >= @max
        @items[key] = [value, @clock.call + ttl]
      end
    end

    def size
      @mutex.synchronize { @items.size }
    end
  end
end
