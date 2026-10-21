# frozen_string_literal: true

module Fencepost
  # Request-path normalisation, the same in every Fencepost SDK and pinned by
  # packages/testdata/paths.json. The normalised path is what the decision
  # API sees, what +routes+ matches, what the verdict cache is keyed by and
  # what events report: "/%62log/x", "//blog//x" and "/a/../blog/x" are all
  # "/blog/x", so an encoding trick cannot dodge a route rule.
  module Path
    # Escapes that stay encoded: they would change the path's structure.
    KEEP_ENCODED = "%/?#".bytes.freeze
    HEX = /\A[0-9A-Fa-f]{2}\z/

    module_function

    def pct(byte)
      format("%%%02X", byte)
    end

    def control?(byte)
      byte < 0x20 || byte == 0x7f
    end

    # Length of the valid UTF-8 sequence starting at +i+, or 0.
    def utf8_length(data, i)
      b0 = data[i]
      lo = 0x80
      hi = 0xbf
      if b0.between?(0xc2, 0xdf)
        n = 2
      elsif b0.between?(0xe0, 0xef)
        n = 3
        lo = 0xa0 if b0 == 0xe0
        hi = 0x9f if b0 == 0xed
      elsif b0.between?(0xf0, 0xf4)
        n = 4
        lo = 0x90 if b0 == 0xf0
        hi = 0x8f if b0 == 0xf4
      else
        return 0
      end
      return 0 if i + n > data.length

      (1...n).each do |k|
        b = data[i + k]
        return 0 unless b.between?(k == 1 ? lo : 0x80, k == 1 ? hi : 0xbf)
      end
      n
    end

    def decode(raw)
      input = raw.b
      data = []
      escaped = []
      i = 0
      while i < input.bytesize
        b = input.getbyte(i)
        if b == 0x25 && i + 2 < input.bytesize && input.byteslice(i + 1, 2).match?(HEX)
          data << input.byteslice(i + 1, 2).hex
          escaped << true
          i += 3
          next
        end
        data << b
        escaped << false
        i += 1
      end
      out = +""
      i = 0
      while i < data.length
        b = data[i]
        if b < 0x80
          keep = control?(b) || (escaped[i] && KEEP_ENCODED.include?(b))
          out << (keep ? pct(b) : b.chr)
          i += 1
          next
        end
        n = utf8_length(data, i)
        if n.zero?
          out << pct(b)
          i += 1
          next
        end
        out << data[i, n].pack("C*").force_encoding(Encoding::UTF_8)
        i += n
      end
      out.force_encoding(Encoding::UTF_8)
    end

    def resolve_dots(path)
      segs = path.split("/", -1)
      stack = []
      trailing = false
      (1...segs.length).each do |i|
        seg = segs[i]
        last = i == segs.length - 1
        if seg.empty? || seg == "." || seg == ".."
          stack.pop if seg == ".."
          trailing = true if last
          next
        end
        stack << seg
      end
      return "/" if stack.empty?

      "/#{stack.join('/')}#{trailing ? '/' : ''}"
    end

    # The normalised form of a request path (no query). Never raises.
    def normalize(raw)
      raw = raw.to_s
      return "/" if raw.empty?

      decoded = decode(raw)
      resolve_dots(decoded.start_with?("/") ? decoded : "/#{decoded}")
    rescue StandardError
      "/"
    end

    # The challenge page's return address: a same-origin path, else "/". A
    # leading "//" or "/\" is another host to the browser, and browsers drop
    # tabs and newlines before parsing ("/\t/evil.com" is "//evil.com").
    def safe_return_to(target)
      target = target.to_s
      return "/" unless target.start_with?("/")
      return "/" if ["/", "\\"].include?(target[1])
      return "/" if target.b.match?(/[\x00-\x1f\x7f]/n)

      target
    end
  end
end
