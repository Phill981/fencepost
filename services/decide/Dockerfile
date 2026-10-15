# Build a static binary, run it on distroless.
FROM golang:1.23-alpine AS build
WORKDIR /src
COPY go.mod go.sum ./
RUN go mod download
COPY . .
# service.version on traces; override with --build-arg VERSION=...
ARG VERSION=dev
RUN CGO_ENABLED=0 GOOS=linux go build -trimpath \
    -ldflags="-s -w -X github.com/fencepost-dev/fencepost/services/decide/internal/telemetry.Version=${VERSION}" \
    -o /out/decide ./cmd/decide

FROM gcr.io/distroless/static-debian12:nonroot
COPY --from=build /out/decide /decide
EXPOSE 8080
USER nonroot
ENTRYPOINT ["/decide"]
