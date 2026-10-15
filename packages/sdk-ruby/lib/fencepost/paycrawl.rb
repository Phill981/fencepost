# frozen_string_literal: true

module Fencepost
  # Pay-per-crawl (beta) on the SDK side.
  #
  # The decision API answers a charge decision with additive fields: a
  # +headers+ map to set on the response (crawler-price on a 402,
  # crawler-charged on a charged allow, crawler-error for a wrong exact
  # price), a plain-text +body+ for the 402 and <tt>charged: true</tt> on a
  # charged allow. Those fields come from the network, so they are never
  # applied blindly:
  #
  # - header names must match DECIDE_HEADER_NAME_PATTERN (crawler-*, the only
  #   names the decision API documents); Set-Cookie, Location, Content-Type,
  #   anything with CR/LF or other punctuation is dropped;
  # - values must be at most MAX_DECIDE_HEADER_VALUE characters of printable
  #   ASCII (space and tab allowed, no CR, LF or NUL);
  # - at most MAX_DECIDE_HEADERS headers are kept (names taken sorted);
  # - the body must be at most MAX_DECIDE_BODY_BYTES bytes without NUL,
  #   otherwise the SDK's default text is used.
  module PayCrawl
    DECIDE_HEADER_NAME_PATTERN = /\Acrawler-[a-z0-9-]{1,48}\z/
    MAX_DECIDE_HEADERS = 8
    MAX_DECIDE_HEADER_VALUE = 256
    MAX_DECIDE_BODY_BYTES = 2048
    PRICE_REQUEST_HEADERS = %w[crawler-max-price crawler-exact-price].freeze

    module_function

    def safe_header_value?(v)
      v.each_byte.all? { |b| b == 0x09 || (b >= 0x20 && b <= 0x7e) }
    end

    # The decide +headers+ map reduced to the allowlist (lower-case names).
    def safe_headers(raw)
      return {} unless raw.is_a?(Hash)

      out = {}
      raw.keys.select { |k| k.is_a?(String) }.sort.each do |name|
        break if out.size >= MAX_DECIDE_HEADERS

        v = raw[name]
        next unless v.is_a?(String)

        key = name.downcase
        next unless DECIDE_HEADER_NAME_PATTERN.match?(key)

        v = v.strip
        next if v.empty? || v.bytesize > MAX_DECIDE_HEADER_VALUE || !safe_header_value?(v)

        out[key] = v
      end
      out
    rescue StandardError
      {}
    end

    # Decide's body, or "" when it is too long or unsafe.
    def safe_body(body)
      return "" unless body.is_a?(String)
      return "" if body.empty? || body.bytesize > MAX_DECIDE_BODY_BYTES || body.include?("\u0000")

      body
    end

    # A pay-per-crawl decision: never cached whatever its ttl says (decide
    # sends ttl 0 anyway): every request is priced and ledgered.
    def charge_response?(dr, headers)
      (dr.key?("charge") && !dr["charge"].nil?) || !dr["charged"].nil? ||
        dr["status"] == 402 || !headers.empty?
    end
  end
end
