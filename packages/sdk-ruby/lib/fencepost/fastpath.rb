# frozen_string_literal: true

require_relative "cidr"

module Fencepost
  # Behaviour 2: a confident local verdict from the license tables + policy.
  module FastPath
    VERDICTS = %w[allow limit cache tarpit block].freeze

    # Automation tools that identify themselves honestly.
    RAW_TOOL_RE = /\b(python-requests|python-urllib|curl|libcurl|wget|go-http-client|scrapy|aiohttp|httpie)\b/i

    CompiledFamily = Struct.new(:id, :purpose, :tokens, :by_ip, :prefixes, keyword_init: true)
    CompiledTables = Struct.new(:version, :families, :engines, keyword_init: true)

    # A verdict the fast path (or the API) produced; also what the cache stores.
    Info = Struct.new(:verdict, :challenge_required, :challenge, :challenge_difficulty,
                      :score, :family, :verified, :ttl, :reason, :status, :mode,
                      :headers, :body, :charged, :charge, keyword_init: true) do
      def self.build(**kw)
        new(verdict: "allow", challenge_required: false, challenge: "", challenge_difficulty: 0,
            score: 0, family: "", verified: false, ttl: 0, reason: "", status: 0, mode: "",
            headers: {}, body: "", charged: nil, charge: false, **kw)
      end
    end

    module_function

    def valid_verdict?(v)
      v.is_a?(String) && VERDICTS.include?(v)
    end

    def lower_tokens(list)
      Array(list).filter_map { |t| t.is_a?(String) && !t.empty? ? t.downcase : nil }
    end

    # Compiles the tables document (a Hash parsed from JSON) once.
    def compile(tables)
      return nil unless tables.is_a?(Hash)

      families = Array(tables["families"]).filter_map do |f|
        next nil unless f.is_a?(Hash)

        verify = Array(f["verify"])
        CompiledFamily.new(
          id: f["id"].to_s, purpose: f["purpose"].to_s,
          tokens: lower_tokens(f["ua_tokens"]),
          by_ip: verify.empty? || verify.include?("ip"),
          prefixes: Cidr.compile(f["ip_ranges"])
        )
      end
      engines = Array(tables["search_engines"]).filter_map do |e|
        e.is_a?(Hash) ? lower_tokens(e["ua_tokens"]) : nil
      end
      CompiledTables.new(version: tables["version"].to_s, families: families, engines: engines)
    rescue StandardError
      nil
    end

    def family_verdict(policy, id, purpose)
      return nil unless policy.is_a?(Hash)

      fams = policy["families"]
      return fams[id] if fams.is_a?(Hash) && valid_verdict?(fams[id])

      purposes = policy["purposes"]
      if !purpose.empty? && purposes.is_a?(Hash) && valid_verdict?(purposes[purpose])
        return purposes[purpose]
      end
      return policy["default_family"] if valid_verdict?(policy["default_family"])

      nil
    end

    # A confident local verdict, or nil to defer to the decide API. Confident
    # means a UA token match with the source IP inside the family's published
    # ranges, or a raw-tool UA, and a policy entry for it. A token match from
    # outside the ranges is an impersonator candidate and always defers. A UA
    # naming a search engine always defers: some operators are both an AI
    # family and a search engine (Bingbot, Applebot) and the API resolves that
    # tie in the search engine's favour.
    def decide(features, tables, policy)
      ua = features.ua.to_s
      return nil if ua.empty?

      if RAW_TOOL_RE.match?(ua)
        if policy.is_a?(Hash) && valid_verdict?(policy["raw_tools"])
          # Self-identified, but no operator vouches for it: not verified.
          return Info.build(verdict: policy["raw_tools"], family: "raw-tool", verified: false,
                            reason: "fastpath:raw-tool")
        end
        return nil
      end
      return nil if tables.nil?

      lua = ua.downcase
      return nil if tables.engines.any? { |tokens| tokens.any? { |t| lua.include?(t) } }

      tables.families.each do |fam|
        next if fam.tokens.empty? || fam.tokens.none? { |t| lua.include?(t) }

        if fam.by_ip && Cidr.in_prefixes?(features.ip, fam.prefixes)
          v = family_verdict(policy, fam.id, fam.purpose)
          return Info.build(verdict: v, family: fam.id, verified: true, reason: "fastpath:#{fam.id}") if v
        end
        # Token matched but not verified locally: impersonator candidate, no
        # ranges, or no policy entry. The API decides.
        return nil
      end
      nil
    rescue StandardError
      nil
    end
  end
end
