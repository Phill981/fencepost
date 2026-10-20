# frozen_string_literal: true

require "minitest/autorun"
require "socket"
require "json"
require "zlib"
require "stringio"
require "fencepost"

# A stub HTTP/1.1 server standing in for services/decide (stdlib only: one
# thread per connection, keep-alive, Content-Length bodies, gzip tables).
class FakeAPI
  attr_accessor :license_status, :jwt_exp, :tables_inline, :tables_version, :tables_served,
                :policy, :decide_fn, :events_hang
  attr_reader :decide_bodies, :event_batches, :counts

  def initialize
    @server = TCPServer.new("127.0.0.1", 0)
    @mutex = Mutex.new
    @license_status = 200
    @jwt_exp = Time.now.to_i + 86_400
    @decide_bodies = []
    @event_batches = []
    @counts = Hash.new(0)
    @threads = []
    @accept = Thread.new do
      loop do
        sock = @server.accept
        @threads << Thread.new(sock) { |s| serve_conn(s) }
      end
    rescue IOError, Errno::EBADF
      nil
    end
  end

  def url
    "http://127.0.0.1:#{@server.addr[1]}"
  end

  def close
    @server.close
    @accept.kill
    @threads.each(&:kill)
  rescue StandardError
    nil
  end

  def count(name)
    @mutex.synchronize { @counts[name] }
  end

  def calls
    @mutex.synchronize { @counts.values.sum }
  end

  def verdict(body)
    @decide_fn = ->(_req) { [200, body, 0] }
  end

  def last_decide
    @mutex.synchronize { @decide_bodies.last }
  end

  def events
    @mutex.synchronize { @event_batches.flatten(1) }
  end

  def batches
    @mutex.synchronize { @event_batches.size }
  end

  def self.fake_jwt(exp)
    enc = ->(s) { [s].pack("m0").tr("+/", "-_").delete("=") }
    "#{enc.call('{"alg":"HS256"}')}.#{enc.call(%({"exp":#{exp},"site":"site_test"}))}.sig"
  end

  private

  def serve_conn(sock)
    loop do
      line = sock.gets
      break if line.nil?

      method, target, = line.split(" ")
      headers = {}
      while (h = sock.gets) && h != "\r\n"
        k, v = h.split(":", 2)
        headers[k.strip.downcase] = v.to_s.strip
      end
      body = headers["content-length"] ? sock.read(headers["content-length"].to_i) : ""
      status, resp_headers, resp_body = dispatch(method, target, headers, body)
      next if status.nil?

      out = +"HTTP/1.1 #{status} X\r\nContent-Length: #{resp_body.bytesize}\r\nConnection: keep-alive\r\n"
      resp_headers.each { |k, v| out << "#{k}: #{v}\r\n" }
      out << "\r\n" << resp_body
      sock.write(out)
    end
  rescue StandardError
    nil
  ensure
    sock.close rescue nil # rubocop:disable Style/RescueModifier
  end

  def dispatch(method, target, headers, body)
    path = target.split("?", 2).first
    case [method, path]
    in ["GET", "/v1/license"]
      @mutex.synchronize { @counts[:license] += 1 }
      return [401, {}, ""] unless headers["authorization"] == "Bearer fp_test_dev"
      return [license_status, {}, '{"error":"x"}'] if license_status != 200

      doc = { "jwt" => FakeAPI.fake_jwt(jwt_exp) }
      if tables_inline
        doc["tables"] = tables_inline
      elsif tables_version
        doc["tables"] = tables_version
      end
      doc["policy"] = policy if policy
      [200, { "Content-Type" => "application/json" }, JSON.generate(doc)]
    in ["GET", %r{\A/v1/tables/}]
      @mutex.synchronize { @counts[:tables] += 1 }
      io = StringIO.new(+"")
      gz = Zlib::GzipWriter.new(io)
      gz.write(JSON.generate(tables_served))
      gz.close
      [200, { "Content-Type" => "application/json", "Content-Encoding" => "gzip" }, io.string]
    in ["POST", "/v1/decide"]
      req = JSON.parse(body)
      @mutex.synchronize do
        @counts[:decide] += 1
        @decide_bodies << req
      end
      status, doc, delay = decide_fn ? decide_fn.call(req) : [200, { "verdict" => "allow", "ttl" => 0 }, 0]
      sleep(delay) if delay.to_f.positive?
      [status, { "Content-Type" => "application/json" }, doc.is_a?(String) ? doc : JSON.generate(doc)]
    in ["POST", "/v1/heartbeat"]
      @mutex.synchronize { @counts[:heartbeat] += 1 } if headers["authorization"].to_s.start_with?("Bearer ey")
      [204, {}, ""]
    in ["POST", "/v1/events"]
      sleep(0.01) while events_hang
      batch = JSON.parse(body)["events"]
      @mutex.synchronize do
        @counts[:events] += 1
        @event_batches << batch
      end
      [202, {}, ""]
    else
      [404, {}, ""]
    end
  end
end

# A settable wall clock.
class FakeClock
  def initialize(t = Time.now.to_f)
    @t = t
    @mutex = Mutex.new
  end

  def call
    @mutex.synchronize { @t }
  end

  def advance(seconds)
    @mutex.synchronize { @t += seconds }
  end
end

# Collects log lines.
class LogSink
  attr_reader :lines

  def initialize
    @lines = []
    @mutex = Mutex.new
  end

  def call(msg)
    @mutex.synchronize { @lines << msg }
  end

  def count(substr)
    @mutex.synchronize { @lines.count { |l| l.include?(substr) } }
  end
end

module FencepostTestHelpers
  GPTBOT_UA = "Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko; compatible; GPTBot/1.1; +https://openai.com/gptbot)"
  BROWSER_UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/605.1.15 Safari/605.1.15"

  def setup
    super
    @api = FakeAPI.new
    @clients = []
  end

  def teardown
    @clients.each(&:close)
    @api.close
    super
  end

  def new_client(api: @api, clock: nil, logs: LogSink.new, **cfg)
    cfg[:key] = "fp_test_dev" unless cfg.key?(:key)
    cfg[:api_url] ||= api.url if api
    cfg[:flush_interval] ||= 3600
    @logs = logs
    c = Fencepost::Client.new(logger: logs, clock: clock, **cfg)
    @clients << c
    c.start
    lic = c.instance_variable_get(:@license)
    lic&.wait_ready(3)
    # Warm a keep-alive connection so the 25 ms budget measures the API,
    # not the TCP handshake of the first test request.
    c.instance_variable_get(:@http)&.warm
    c
  end

  def env_for(method, target, ua = nil, headers = {}, remote: "203.0.113.7", host: "example.com")
    path, query = target.split("?", 2)
    env = {
      "REQUEST_METHOD" => method, "SCRIPT_NAME" => "", "PATH_INFO" => path,
      "QUERY_STRING" => query.to_s, "REMOTE_ADDR" => remote, "HTTP_HOST" => host,
      "rack.input" => StringIO.new(+"")
    }
    env["HTTP_USER_AGENT"] = ua if ua
    headers.each do |k, v|
      key = "HTTP_#{k.upcase.tr('-', '_')}"
      env[key] = env.key?(key) ? "#{env[key]}, #{v}" : v
    end
    env
  end

  # Runs one request through the middleware; returns [status, headers, body, reached].
  def serve(client, env)
    reached = false
    app = lambda do |_env|
      reached = true
      [200, { "content-type" => "text/plain" }, ["origin"]]
    end
    status, headers, body = Fencepost::Middleware.new(app, client: client).call(env)
    text = +""
    body.each { |chunk| text << chunk }
    [status, headers, text, reached]
  end

  def wait_for(what, timeout: 3)
    deadline = Time.now + timeout
    until Time.now > deadline
      return if yield

      sleep 0.005
    end
    flunk "timed out waiting for #{what}"
  end

  # One IP-verified AI family, one AI family that is also a search engine
  # (the Bingbot tie), and a search engine.
  def sample_tables
    {
      "version" => "v-test",
      "families" => [
        { "id" => "openai:gptbot", "ua_tokens" => ["GPTBot"], "purpose" => "training",
          "verify" => %w[ip wba], "ip_ranges" => ["20.171.206.0/24", "2a01:4f8::/32"] },
        { "id" => "microsoft:bingbot-ai", "ua_tokens" => ["bingbot"], "purpose" => "search",
          "verify" => ["ip"], "ip_ranges" => ["157.55.39.0/24"] }
      ],
      "search_engines" => [
        { "id" => "microsoft:bingbot", "ua_tokens" => ["bingbot"], "rdns_suffixes" => [".search.msn.com"] }
      ]
    }
  end
end
