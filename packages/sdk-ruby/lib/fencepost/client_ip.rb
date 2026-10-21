# frozen_string_literal: true

require "ipaddr"

module Fencepost
  # Client IP behind proxies (+trusted_proxies+). The same semantics in every
  # Fencepost SDK, pinned by packages/testdata/client-ip.json:
  #
  # 0. Not configured (+trusted_proxies+ nil, +trust_proxy+ false): the
  #    socket peer, nothing else. No header is read.
  # 1. A configured platform preset whose header carries one valid address
  #    wins (first configured first), but only when there is no socket peer,
  #    the peer is in the platform's published ranges (PLATFORM_RANGES) or
  #    the peer is itself a trusted proxy.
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

    # Where each platform's header may come from (packages/testdata/
    # platform-ranges.json; how to update it: its README). Empty: the
    # platform publishes no proxy ranges, so only a missing socket or a
    # trusted proxy vouches for its header.
    PLATFORM_RANGES = {
      "cloudflare" => [
        "173.245.48.0/20",
        "103.21.244.0/22",
        "103.22.200.0/22",
        "103.31.4.0/22",
        "141.101.64.0/18",
        "108.162.192.0/18",
        "190.93.240.0/20",
        "188.114.96.0/20",
        "197.234.240.0/22",
        "198.41.128.0/17",
        "162.158.0.0/15",
        "104.16.0.0/13",
        "104.24.0.0/14",
        "172.64.0.0/13",
        "131.0.72.0/22",
        "2400:cb00::/32",
        "2606:4700::/32",
        "2803:f800::/32",
        "2405:b500::/32",
        "2405:8100::/32",
        "2a06:98c0::/29",
        "2c0f:f248::/32"
      ].freeze,
      "fly" => ["172.16.0.0/12", "fdaa::/16"].freeze,
      "vercel" => [].freeze,
      "netlify" => [].freeze
    }.freeze

    MAPPED_DOTTED = /\A::ffff:(\d{1,3}(?:\.\d{1,3}){3})\z/
    PORT = /\A:\d{1,5}\z/
    DIGITS = /\A\d{1,5}\z/

    # +ranges+ are IPAddr prefixes, +platforms+ [header, ranges] pairs in
    # configured order, +invalid+ the entries that were ignored.
    Trust = Struct.new(:ranges, :platforms, :invalid, keyword_init: true)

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
      trust = Trust.new(ranges: [], platforms: [], invalid: [])
      Array(entries).each do |raw|
        entry = raw.is_a?(String) ? raw.strip : ""
        if PRESETS.key?(entry)
          PRESETS[entry].each { |cidr| trust.ranges << parse_range(cidr) }
        elsif PLATFORM_HEADERS.key?(entry)
          header = PLATFORM_HEADERS[entry]
          unless trust.platforms.any? { |h, _| h == header }
            trust.platforms << [header, PLATFORM_RANGES.fetch(entry, []).map { |c| parse_range(c) }]
          end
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
      peer = parse_address(env["REMOTE_ADDR"])
      peer_trusted = peer && trusted?(peer[1], trust.ranges)
      trust.platforms.each do |name, ranges|
        next if peer && !peer_trusted && !trusted?(peer[1], ranges)

        parsed = parse_address(env[env_key(name)])
        return parsed[0] if parsed
      end
      return peer[0] if peer && !peer_trusted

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

    # The client IP without +trusted_proxies+: the socket peer only ("" when
    # it is not an address).
    def peer(env)
      parsed = parse_address(env["REMOTE_ADDR"])
      parsed ? parsed[0] : ""
    end
  end
end
