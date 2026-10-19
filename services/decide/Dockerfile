# Fencepost decision API: static binary on distroless. Build context is the
# REPO ROOT (the image carries packages/bots/bots.json as its bot tables):
#   docker build -f services/decide/Dockerfile .
# services/decide/Dockerfile.dockerignore trims the context (BuildKit).
FROM golang:1.26-alpine AS build
WORKDIR /src
COPY services/decide/go.mod services/decide/go.sum ./
RUN go mod download
COPY services/decide/ .
# service.version on traces; override with --build-arg VERSION=...
ARG VERSION=dev
RUN CGO_ENABLED=0 GOOS=linux go build -trimpath \
    -ldflags="-s -w -X github.com/fencepost-dev/fencepost/services/decide/internal/telemetry.Version=${VERSION}" \
    -o /out/decide ./cmd/decide

FROM gcr.io/distroless/static-debian12:nonroot
COPY --from=build /out/decide /decide
# The versioned operator table; BOTS_FILE points at it so the embedded
# fixture is never served. Mount a newer bots.json over it to update.
COPY packages/bots/bots.json /data/bots.json
ENV BOTS_FILE=/data/bots.json
EXPOSE 8080
USER nonroot
# Container health: `/decide healthcheck` (no shell or curl on distroless).
HEALTHCHECK --interval=10s --timeout=3s --start-period=5s --retries=5 CMD ["/decide", "healthcheck"]
ENTRYPOINT ["/decide"]
