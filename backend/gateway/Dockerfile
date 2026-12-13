# syntax=docker/dockerfile:1.7
FROM golang:1.24-alpine AS builder

WORKDIR /src
RUN apk add --no-cache ca-certificates git

COPY go.mod go.sum ./
RUN go mod download

COPY . .
RUN CGO_ENABLED=0 GOOS=linux go build -trimpath -ldflags="-s -w" -o /out/voxiot-gateway ./cmd/gateway

FROM alpine:3.21
RUN apk add --no-cache ca-certificates wget \
    && addgroup -S voxiot && adduser -S voxiot -G voxiot

WORKDIR /app
COPY --from=builder /out/voxiot-gateway /app/voxiot-gateway
USER voxiot

EXPOSE 8080
HEALTHCHECK --interval=10s --timeout=3s --retries=5 \
    CMD wget -qO- http://127.0.0.1:8080/health || exit 1

ENTRYPOINT ["/app/voxiot-gateway"]
