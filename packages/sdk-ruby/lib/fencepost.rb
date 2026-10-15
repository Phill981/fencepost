# frozen_string_literal: true

# Fencepost SDK for Ruby: Rack middleware that extracts request features,
# consults the Fencepost decision API and enforces its verdicts
# (allow | limit | cache | tarpit | block).
#
# The one absolute rule: nothing here raises on your request path. Every
# internal failure resolves to an allow decision (fail-open).
module Fencepost
  # Exceptions the SDK never swallows: process control, not failures. That
  # includes an outer Timeout.timeout firing while SDK code runs (the SDK's
  # own deadlines surface as Timeout::Error and are handled).
  def self.fatal?(error)
    error.is_a?(SignalException) || error.is_a?(SystemExit) || error.is_a?(NoMemoryError) ||
      (defined?(Timeout::ExitException) && error.is_a?(Timeout::ExitException)) || false
  end

  # Shorthand for Fencepost::Client.new(**options).
  def self.new(**options)
    Client.new(**options)
  end
end

require_relative "fencepost/version"
require_relative "fencepost/client"
require_relative "fencepost/middleware"
