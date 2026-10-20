# frozen_string_literal: true

require "ipaddr"

module Fencepost
  # Client IP behind proxies (+trusted_proxies+). The same semantics in every
  # Fencepost SDK, pinned by packages/testdata/client-ip.json:
  #
  # 1. A configured platform preset whose header carries one valid address
  #    wins (first configured first).
  # 2. A known peer outside the trusted ranges is the client.
  # 3. Otherwise X-Forwarded-For is walked from the right; the first address
  #    outside the trusted ranges is the client. A malformed entry stops the
  #    walk at the nearest trusted hop; when every hop is trusted the leftmost
  #    entry wins. An unknown peer counts as trusted, so the walk starts at
  #    the rightmost entry.
  module ClientIp
    PRESETS = {
      "loopback" => ["127.0.0.0/8", "::1/128"].freeze,
      "private" => [
        "10.0.0.0/8",
        "172.16.0.0/12",
        "192.168.0.0/16",
        "100.64.0.0/10",
        "169.254.0.0/16",
        "fc00::/7",
        "fe80::/10"
      ].freeze
    }.freeze

    # Platform presets: the header the platform sets and a client cannot.
    PLATFORM_HEADERS = {
      "cloudflare" => "cf-connecting-ip",
      "vercel" => "x-vercel-forwarded-for",
      "fly" => "fly-client-ip",
      "netlify" => "x-nf-client-connection-ip"
    }.freeze

    MAPPED_DOTTED = /\A::ffff:(\d{1,3}(?:\.\d{1,3}){3})\z/
    PORT = /\A:\d{1,5}\z/
    DIGITS = /\A\d{1,5}\z/

    # +ranges+ are IPAddr prefixes, +headers+ platform header names in
    # configured order, +invalid+ the entries that were ignored.
    Trust = Struct.new(:ranges, :headers, :invalid, keyword_init: true)

    module_function

    # [text, IPAddr] or nil.
    def parse_strict(host)
      return nil if host.empty? || host.bytesize > 64 || host.match?(%r{[\[\]/\s]})

      host = host.sub(/%.*\z/m, "") if host.include?(":")
      ip = IPAddr.new(host)
      text = host.downcase
      if (m = text.match(MAPPED_DOTTED))
        text = m[1]
      end
      ip = ip.native if ip.ipv6? && ip.ipv4_mapped?
      [text, ip]
    rescue StandardError
      nil
    end

    # One address token: surrounding blanks, brackets and a port are dropped.
    def parse_address(raw)
      s = raw.to_s.strip
      if s.start_with?("[")
        close = s.index("]")
        return nil if close.nil?

        rest = s[(close + 1)..]
        return nil unless rest.empty? || rest.match?(PORT)

        s = s[1...close]
      elsif s.count(":") == 1
        # "a.b.c.d:port" (one colon is never IPv6)
        host, port = s.split(":", 2)
        return nil unless port.to_s.match?(DIGITS)

        s = host.to_s
      end
      parse_strict(s)
    end

    def parse_range(entry)
      base, bits = entry.split("/", 2)
      parsed = parse_strict(base.to_s)
      return nil if parsed.nil?

      ip = parsed[1]
      width = ip.ipv4? ? 32 : 128
      return ip.mask(width) if bits.nil?
      return nil unless bits.match?(/\A\d{1,3}\z/)

      n = bits.to_i
      n -= 96 if ip.ipv4? && base.include?(":") # "::ffff:1.2.3.0/120" -> "1.2.3.0/24"
      return nil if n.negative? || n > width

      ip.mask(n)
    end

    # Compiles a +trusted_proxies+ list once; invalid entries are kept aside.
    def compile(entries)
      trust = Trust.new(ranges: [], headers: [], invalid: [])
      Array(entries).each do |raw|
        entry = raw.is_a?(String) ? raw.strip : ""
        if PRESETS.key?(entry)
          PRESETS[entry].each { |cidr| trust.ranges << parse_range(cidr) }
        elsif PLATFORM_HEADERS.key?(entry)
          trust.headers << PLATFORM_HEADERS[entry] unless trust.headers.include?(PLATFORM_HEADERS[entry])
        elsif !entry.empty? && (range = parse_range(entry))
          trust.ranges << range
        else
          trust.invalid << raw.to_s
        end
      end
      trust
    end

    def trusted?(ip, ranges)
      ranges.any? { |r| r.family == ip.family && r.include?(ip) }
    end

    def env_key(name)
      "HTTP_#{name.upcase.tr('-', '_')}"
    end

    # The client IP of a Rack env; "" when nothing usable is known.
    def resolve(env, trust)
      trust.headers.each do |name|
        parsed = parse_address(env[env_key(name)])
        return parsed[0] if parsed
      end
      peer = parse_address(env["REMOTE_ADDR"])
      return peer[0] if peer && !trusted?(peer[1], trust.ranges)

      candidate = peer ? peer[0] : ""
      entries = env["HTTP_X_FORWARDED_FOR"].to_s
      return candidate if entries.strip.empty?

      entries.split(",", -1).reverse_each do |hop|
        parsed = parse_address(hop)
        return candidate if parsed.nil?
        return parsed[0] unless trusted?(parsed[1], trust.ranges)

        candidate = parsed[0]
      end
      candidate
    end
  end
end
