package config

import (
	"os"
	"strconv"
	"strings"
	"time"
)

// Config holds runtime settings for the VoxIoT Edge Gateway.
type Config struct {
	Host               string
	Port               int
	AIEngineURL        string
	DefaultAudioRoute  string
	CORSAllowedOrigins []string
	HeartbeatTimeout   time.Duration
}

// Load reads gateway configuration from environment variables with safe defaults.
func Load() Config {
	port := getEnvInt("GATEWAY_PORT", 8080)
	timeoutSec := getEnvInt("HEARTBEAT_TIMEOUT_SEC", 20)
	originsRaw := getEnv("CORS_ALLOWED_ORIGINS", "http://localhost:3000")
	var origins []string
	for _, o := range strings.Split(originsRaw, ",") {
		trimmed := strings.TrimSpace(o)
		if trimmed != "" {
			origins = append(origins, trimmed)
		}
	}

	route := getEnv("AUDIO_ROUTE_MODE", "laptop_bridge")
	if route != "laptop_bridge" && route != "hybrid_esp32_spk" && route != "esp32_i2s" {
		route = "laptop_bridge"
	}

	return Config{
		Host:               getEnv("GATEWAY_HOST", "0.0.0.0"),
		Port:               port,
		AIEngineURL:        strings.TrimRight(getEnv("AI_ENGINE_URL", "http://localhost:8000"), "/"),
		DefaultAudioRoute:  route,
		CORSAllowedOrigins: origins,
		HeartbeatTimeout:   time.Duration(timeoutSec) * time.Second,
	}
}

func getEnv(key, fallback string) string {
	if v := strings.TrimSpace(os.Getenv(key)); v != "" {
		return v
	}
	return fallback
}

func getEnvInt(key string, fallback int) int {
	if v := strings.TrimSpace(os.Getenv(key)); v != "" {
		if parsed, err := strconv.Atoi(v); err == nil && parsed > 0 {
			return parsed
		}
	}
	return fallback
}
