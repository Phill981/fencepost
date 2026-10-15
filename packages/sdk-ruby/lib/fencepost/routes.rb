# frozen_string_literal: true

module Fencepost
  # Route patterns (the same grammar as @fencepost/node and the Go SDK):
  #
  #   literal   matches that exact segment
  #   :name     exactly one segment
  #   :name*    zero or more remaining segments (must be last)
  #   :name+    one or more remaining segments (must be last)
  #   *         as last segment: one or more remaining; mid-pattern: exactly one
  #
  # No configured routes means every path matches.
  module Routes
    module_function

    def segments(path)
      path.to_s.split("/").reject(&:empty?)
    end

    def match_one(pattern, path)
      pattern.each_with_index do |seg, i|
        last = i == pattern.length - 1
        if seg == "*"
          return path.length >= i + 1 if last
          return false if i >= path.length

          next
        end
        if seg.start_with?(":")
          return true if seg.end_with?("*")
          return path.length >= i + 1 if seg.end_with?("+")
          return false if i >= path.length

          next
        end
        return false if i >= path.length || path[i] != seg
      end
      path.length == pattern.length
    end

    # Whether path matches any pattern (or none are configured). Fails open:
    # when in doubt, the request is processed.
    def match?(path, patterns)
      return true if patterns.nil? || patterns.empty?

      segs = segments(path)
      patterns.any? { |p| match_one(segments(p), segs) }
    rescue StandardError
      true
    end
  end
end
