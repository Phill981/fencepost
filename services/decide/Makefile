GO ?= go
BIN := bin/decide

.PHONY: build test run lint vet tidy clean

build:
	CGO_ENABLED=0 $(GO) build -trimpath -ldflags="-s -w" -o $(BIN) ./cmd/decide

test:
	$(GO) test ./...

run:
	$(GO) run ./cmd/decide

vet:
	$(GO) vet ./...

lint: vet
	@command -v staticcheck >/dev/null 2>&1 && staticcheck ./... || echo "staticcheck not installed; ran go vet only"

tidy:
	$(GO) mod tidy

clean:
	rm -rf bin
