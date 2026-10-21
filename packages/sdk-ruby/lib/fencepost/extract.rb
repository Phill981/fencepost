# frozen_string_literal: true

require_relative "client_ip"
require_relative "path"

module Fencepost
  # Behaviour 1: the compact feature set of a Rack request.
  module Extract
    # Forwarded to the decision API in this fixed order.
    SELECTED_HEADERS = [
      "accept",
      "accept-language",
      "accept-encoding",
      "referer",
      "sec-fetch-dest",
      "sec-fetch-mode",
      "sec-fetch-site",
      "sec-fetch-user",
      # Web Bot Auth (RFC 9421): forwarded verbatim so the decision API can
      # verify a signed crawler. Absent on ordinary traffic.
      "signature",
      "signature-input",
      "signature-agent",
      # Pay-per-crawl (beta): the price a crawler declares it will pay.
      "crawler-max-price",
      "crawler-exact-price"
    ].freeze

    TOKEN_HEADER = "HTTP_X_FENCEPOST_TOKEN"
    TOKEN_COOKIE = "_fencepost"

    # The extracted features. +query+ and +authority+ are set only for Web
    # Bot Auth signed requests; +raw_query+ is the request's query, used only
    # locally (the challenge marker and return address), never sent.
    # +path+ is normalised (Path); +raw_path+ is the path exactly as received,
    # set only for signed requests, whose signature covers it.
    Features = Struct.new(:ip, :ua, :hdr, :path, :method, :tok, :authority,
                          :query, :referer_host, :raw_query, :raw_path, keyword_init: true)

    # Rack env keys of the selected headers, in order.
    ENV_KEYS = SELECTED_HEADERS.to_h { |n| [n, "HTTP_#{n.upcase.tr('-', '_')}"] }.freeze

    module_function

    # The client IP: +trusted_proxies+ (a ClientIp::Trust) when configured,
    # else the socket peer only: no header is read. X-Forwarded-For is
    # client-controlled, and believing it would let anyone pick the IP the
    # fast path verifies against a crawler's published ranges.
    def client_ip(env, trust = nil)
      return ClientIp.resolve(env, trust) if trust

      ClientIp.peer(env)
    end

    # The path as the client sent it (Rack keeps PATH_INFO undecoded).
    def raw_request_path(env)
      p = "#{env['SCRIPT_NAME']}#{env['PATH_INFO']}"
      p.empty? ? "/" : p
    end

    # The normalised path (packages/testdata/paths.json).
    def request_path(env)
      Path.normalize(raw_request_path(env))
    end

    def percent_decode(v)
      v.gsub(/%[0-9A-Fa-f]{2}/) { |m| m[1, 2].hex.chr }.force_encoding(Encoding::UTF_8)
    end

    def token_from(env)
      t = env[TOKEN_HEADER].to_s
      return t unless t.empty?

      cookie = env["HTTP_COOKIE"].to_s
      return "" if cookie.empty?

      cookie.split(/;\s*/).each do |pair|
        name, value = pair.split("=", 2)
        next unless name&.strip == TOKEN_COOKIE

        value = value.to_s.strip
        value = value[1..-2] if value.length >= 2 && value.start_with?('"') && value.end_with?('"')
        return "" if value.empty?

        return percent_decode(value)
      end
      ""
    end

    def extract(env, trust = nil)
      hdr = []
      ENV_KEYS.each do |name, key|
        next unless env.key?(key)

        hdr << [name, env[key].to_s]
      end

      method = env["REQUEST_METHOD"].to_s.upcase
      method = "GET" if method.empty?

      f = Features.new(
        ip: client_ip(env, trust),
        ua: env["HTTP_USER_AGENT"].to_s,
        hdr: hdr,
        path: request_path(env),
        method: method,
        tok: token_from(env),
        authority: "",
        query: "",
        raw_query: env["QUERY_STRING"].to_s,
        raw_path: ""
      )
      request_host = env["HTTP_X_FORWARDED_HOST"].to_s
      request_host = env["HTTP_HOST"].to_s if request_host.empty?
      f.referer_host = referer_host(env["HTTP_REFERER"].to_s, request_host)

      # Only a signed request needs the host and query: the signature base
      # covers them. Everything else keeps sending the bare path (data
      # minimisation: query strings can carry personal parameters).
      if env.key?("HTTP_SIGNATURE_INPUT")
        authority = env["HTTP_HOST"].to_s
        authority = env["HTTP_X_FORWARDED_HOST"].to_s if authority.empty?
        f.authority = authority
        f.query = f.raw_query
        f.raw_path = raw_request_path(env)
      end
      f
    end

    def header_value(hdr, name)
      pair = hdr.find { |h| h[0] == name }
      pair ? pair[1] : ""
    end

    # Lowercases a host and drops a port, a trailing dot and a leading
    # "www.". IPv6 literals keep their brackets.
    def normalize_host(h)
      h = h.to_s.strip.downcase
      if h.start_with?("[")
        close = h.index("]")
        return "" if close.nil?

        h = h[0..close]
      elsif (i = h.index(":"))
        h = h[0, i]
      end
      h = h.delete_suffix(".")
      h.delete_prefix("www.")
    end

    # The data-minimised Referer: only the HOST of a cross-site referer. ""
    # when absent, unparsable, not http(s), or pointing at the request's own
    # host. Path, query, fragment, userinfo, scheme and port are never kept:
    # the same rule as the Node, Python and Go SDKs.
    def referer_host(referer, request_host)
      referer = referer.to_s.strip
      return "" if referer.empty? || referer.bytesize > 4096

      m = referer.match(%r{\A(https?)://([^/?#]*)}i)
      return "" if m.nil?

      authority = m[2]
      at = authority.rindex("@")
      authority = authority[(at + 1)..] if at
      host = normalize_host(authority)
      return "" if host.empty? || host.match?(%r{[@/ \\<>"{}|^`\t\r\n]})

      # X-Forwarded-Host may carry a proxy chain: the first entry is the client's.
      first = request_host.to_s.split(",", 2).first.to_s
      return "" if !request_host.to_s.empty? && normalize_host(first) == host

      host
    rescue StandardError
      ""
    end
  end
end
