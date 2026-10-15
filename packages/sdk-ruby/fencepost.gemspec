# frozen_string_literal: true

require_relative "lib/fencepost/version"

Gem::Specification.new do |spec|
  spec.name = "fencepost"
  spec.version = Fencepost::VERSION
  spec.authors = ["Fencepost"]
  spec.summary = "Fencepost SDK for Ruby: Rack middleware that filters AI scrapers."
  spec.description = "Extracts request features, consults the Fencepost decision API and " \
                     "enforces its verdicts. Works with Rails, Sinatra, Hanami and any Rack app. " \
                     "Stdlib only; fails open."
  spec.homepage = "https://fencepost.dev"
  spec.license = "MIT"
  spec.required_ruby_version = ">= 3.0"
  spec.files = Dir["lib/**/*.rb"] + ["README.md"]
  spec.require_paths = ["lib"]
  spec.metadata["rubygems_mfa_required"] = "true"
end
