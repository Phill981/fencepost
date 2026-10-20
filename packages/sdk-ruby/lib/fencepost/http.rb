# frozen_string_literal: true

require "net/http"
require "uri"
require "timeout"
begin
  # Net::HTTP's error handling names OpenSSL::SSL::SSLError, and naming it
  # loads openssl on the spot: 30-60 ms (measured, Ruby 4.0) inside the first
  # failing decide call, e.g. the first one after the PoP died between
  # requests. Load it with the SDK instead.
  require "openssl"
rescue LoadError
  nil
end

module Fencepost
  # A minimal stdlib HTTP client for the Fencepost API. Every call has its
  # own hard deadline and returns [status, body] or nil; nothing raises.
  class Http
    POOL_MAX = 16
    # Net::HTTP's socket timeouts (connect, each read and write, capped by
    # what is left of the deadline) end a call on time. Timeout.timeout is
    # only the backstop for a server that trickles bytes: when it fires first
    # it takes 50-200 ms to unwind a blocked read (measured, Ruby 4.0), so it
    # must not race the socket timeouts.
    BACKSTOP = 0.1
    TooLarge = Class.new(StandardError)

    def initialize(api_url)
      @uri = URI.parse(api_url)
      @pool = []
      @mutex = Mutex.new
    end

    # One request. +pooled+ reuses kept-alive connections (decide's 25 ms
    # budget cannot afford a TCP + TLS handshake per call).
    def request(method, path, headers: {}, body: nil, timeout: 5.0, pooled: false, limit: 1 << 20)
      deadline = monotonic + timeout
      conn = pooled ? checkout : nil
      ok = false
      result = Timeout.timeout(timeout + BACKSTOP) do
        conn ||= open_connection(timeout)
        set_timeouts(conn, [deadline - monotonic, 0.001].max)
        req = build(method, path, headers, body)
        status = nil
        buf = +""
        conn.request(req) do |res|
          status = res.code.to_i
          res.read_body do |chunk|
            buf << chunk
            raise TooLarge if buf.bytesize > limit
          end
        end
        [status, buf]
      end
      ok = true
      result
    rescue Exception => e # rubocop:disable Lint/RescueException
      raise if Fencepost.fatal?(e)

      nil
    ensure
      if conn
        if ok && pooled
          checkin(conn)
        else
          close_quietly(conn)
        end
      end
    end

    # Opens one pooled connection ahead of time (called off the request path).
    def warm(timeout = 2.0)
      conn = Timeout.timeout(timeout) { open_connection(timeout) }
      checkin(conn)
    rescue Exception => e # rubocop:disable Lint/RescueException
      raise if Fencepost.fatal?(e)
    end

    def close
      conns = @mutex.synchronize { @pool.slice!(0..) }
      conns.each { |c| close_quietly(c) }
    end

    # After a fork the parent's sockets must not be shared.
    def reset_after_fork
      @mutex = Mutex.new
      @pool = []
    end

    private

    def monotonic
      Process.clock_gettime(Process::CLOCK_MONOTONIC)
    end

    def open_connection(timeout)
      conn = Net::HTTP.new(@uri.host, @uri.port)
      conn.use_ssl = @uri.scheme == "https"
      conn.keep_alive_timeout = 30
      set_timeouts(conn, timeout)
      conn.start
      conn
    end

    def set_timeouts(conn, seconds)
      conn.open_timeout = seconds
      conn.read_timeout = seconds
      conn.write_timeout = seconds if conn.respond_to?(:write_timeout=)
      conn.ssl_timeout = seconds if conn.use_ssl?
    end

    def build(method, path, headers, body)
      base = @uri.path.to_s.chomp("/")
      klass = method == "POST" ? Net::HTTP::Post : Net::HTTP::Get
      req = klass.new("#{base}#{path}")
      headers.each { |k, v| req[k] = v }
      req.body = body if body
      req
    end

    def checkout
      @mutex.synchronize { @pool.pop }
    end

    def checkin(conn)
      keep = @mutex.synchronize do
        next false if @pool.size >= POOL_MAX

        @pool.push(conn)
        true
      end
      close_quietly(conn) unless keep
    end

    def close_quietly(conn)
      conn.finish if conn.started?
    rescue StandardError
      nil
    end
  end
end
