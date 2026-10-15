# frozen_string_literal: true

require "ipaddr"

module Fencepost
  # CIDR matching for IPv4 and IPv6 on top of the stdlib IPAddr. Nothing here
  # raises: unparseable input is simply "no match".
  module Cidr
    module_function

    # Parses an IPv4 or IPv6 address, dropping any zone ("fe80::1%eth0") and
    # unmapping IPv4-mapped IPv6 ("::ffff:192.0.2.1") so it matches IPv4
    # ranges. Returns nil when the input is not an address.
    def parse_addr(raw)
      s = raw.to_s.strip
      return nil if s.empty? || s.bytesize > 64 || s.include?("/")

      s = s.sub(/%.*\z/m, "")
      addr = IPAddr.new(s)
      addr = addr.native if addr.ipv6? && addr.ipv4_mapped?
      addr
    rescue StandardError
      nil
    end

    # Parses "20.15.240.0/20", "2a01:4f8::/32" or a bare IP (a single-host
    # prefix). Host bits are allowed and ignored. Returns nil when invalid.
    def parse_prefix(raw)
      s = raw.to_s.strip
      return parse_addr(s) unless s.include?("/")

      addr_part, bits_part = s.split("/", 2)
      return nil unless bits_part.match?(/\A\d{1,3}\z/)

      bits = bits_part.to_i
      addr = IPAddr.new(addr_part.sub(/%.*\z/m, ""))
      max = addr.ipv4? ? 32 : 128
      return nil if bits > max

      if addr.ipv6? && addr.ipv4_mapped?
        # "::ffff:1.2.3.0/120" -> "1.2.3.0/24"
        bits -= 96
        return nil if bits.negative?

        addr = addr.native
      end
      addr.mask(bits)
    rescue StandardError
      nil
    end

    # Whether ip falls inside cidr.
    def contains?(cidr, ip)
      prefix = parse_prefix(cidr)
      addr = parse_addr(ip)
      return false if prefix.nil? || addr.nil? || prefix.family != addr.family

      prefix.include?(addr)
    rescue StandardError
      false
    end

    # Parses ranges once; unparseable entries are skipped.
    def compile(ranges)
      Array(ranges).filter_map { |r| r.is_a?(String) ? parse_prefix(r) : nil }
    end

    def in_prefixes?(ip, prefixes)
      return false if prefixes.nil? || prefixes.empty?

      addr = parse_addr(ip)
      return false if addr.nil?

      prefixes.any? { |p| p.family == addr.family && p.include?(addr) }
    rescue StandardError
      false
    end
  end
end
