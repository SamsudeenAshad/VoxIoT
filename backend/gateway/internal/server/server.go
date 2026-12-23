package server

import (
	"encoding/json"
	"errors"
	"net/http"
	"net/http/httputil"
	"net/url"
	"strings"
	"time"

	"github.com/gorilla/websocket"

	"github.com/SamsudeenAshad/VoxIoT/backend/gateway/internal/config"
	"github.com/SamsudeenAshad/VoxIoT/backend/gateway/internal/hub"
	"github.com/SamsudeenAshad/VoxIoT/backend/gateway/internal/protocol"
	"github.com/SamsudeenAshad/VoxIoT/backend/gateway/internal/registry"
)

// Server wires HTTP REST endpoints, AI reverse proxy routes, and WebSocket hubs.
type Server struct {
	cfg      config.Config
	reg      *registry.Registry
	hub      *hub.Hub
	upgrader websocket.Upgrader
	handler  http.Handler
}

// New constructs a configured HTTP/WebSocket Server.
func New(cfg config.Config, reg *registry.Registry, h *hub.Hub) *Server {
	s := &Server{
		cfg: cfg,
		reg: reg,
		hub: h,
		upgrader: websocket.Upgrader{
			ReadBufferSize:  4096,
			WriteBufferSize: 4096,
			CheckOrigin: func(r *http.Request) bool {
				return true
			},
		},
	}
	s.handler = s.withCORS(s.routes())
	return s
}

// Handler returns the root HTTP handler (useful for httptest).
func (s *Server) Handler() http.Handler {
	return s.handler
}

func (s *Server) routes() http.Handler {
	mux := http.NewServeMux()

	// Health & State
	mux.HandleFunc("GET /health", s.handleHealth)
	mux.HandleFunc("GET /api/state", s.handleState)
	mux.HandleFunc("GET /api/devices", s.handleListDevices)

	// Device, Module & Audio Route Controls
	mux.HandleFunc("POST /api/devices/{id}/modules/{module}/toggle", s.handleToggleModule)
	mux.HandleFunc("POST /api/devices/{id}/command", s.handleDeviceCommand)
	mux.HandleFunc("POST /api/audio/route", s.handleSetAudioRoute)
	mux.HandleFunc("POST /api/manual/prompt", s.handleManualPrompt)
	mux.HandleFunc("POST /api/assistant/wake", s.handleAssistantWake)
	mux.HandleFunc("POST /api/pipeline/interrupt", s.handleInterrupt)

	// WebSocket Endpoints
	mux.HandleFunc("GET /ws/edge", s.handleEdgeWS)
	mux.HandleFunc("GET /ws/ai", s.handleAIWS)
	mux.HandleFunc("GET /ws/dashboard", s.handleDashboardWS)

	// Reverse proxy OKF Knowledge Base & Memory endpoints to AI Engine
	if target, err := url.Parse(s.cfg.AIEngineURL); err == nil && target.Host != "" {
		proxy := httputil.NewSingleHostReverseProxy(target)
		proxy.ErrorHandler = func(w http.ResponseWriter, r *http.Request, err error) {
			writeJSON(w, http.StatusBadGateway, map[string]any{
				"error":   "ai_engine_unavailable",
				"details": err.Error(),
			})
		}
		mux.Handle("/api/knowledge/", proxy)
		mux.Handle("/api/knowledge", proxy)
		mux.Handle("/api/memory/", proxy)
		mux.Handle("/api/memory", proxy)
	}

	return mux
}

func (s *Server) handleHealth(w http.ResponseWriter, r *http.Request) {
	writeJSON(w, http.StatusOK, map[string]any{
		"status":           "ok",
		"service":          "voxiot-gateway",
		"audio_route_mode": s.reg.AudioRoute(),
		"active_clients":   s.hub.ActiveClientCount(),
		"ts":               time.Now().UTC(),
	})
}

func (s *Server) handleState(w http.ResponseWriter, r *http.Request) {
	writeJSON(w, http.StatusOK, s.reg.Snapshot(s.hub.ActiveClientCount()))
}

func (s *Server) handleListDevices(w http.ResponseWriter, r *http.Request) {
	writeJSON(w, http.StatusOK, map[string]any{
		"devices": s.reg.ListDevices(),
	})
}

func (s *Server) handleToggleModule(w http.ResponseWriter, r *http.Request) {
	deviceID := r.PathValue("id")
	moduleID := r.PathValue("module")
	var body struct {
		Enabled bool `json:"enabled"`
	}
	if err := json.NewDecoder(r.Body).Decode(&body); err != nil {
		writeJSON(w, http.StatusBadRequest, map[string]any{"error": "invalid json body"})
		return
	}
	dev, err := s.hub.ToggleModule(deviceID, moduleID, body.Enabled)
	if err != nil {
		code := http.StatusInternalServerError
		if errors.Is(err, registry.ErrDeviceNotFound) || errors.Is(err, registry.ErrModuleNotFound) {
			code = http.StatusNotFound
		}
		writeJSON(w, code, map[string]any{"error": err.Error()})
		return
	}
	writeJSON(w, http.StatusOK, dev)
}

func (s *Server) handleDeviceCommand(w http.ResponseWriter, r *http.Request) {
	deviceID := r.PathValue("id")
	var body struct {
		Command string         `json:"command"`
		Args    map[string]any `json:"args"`
	}
	if err := json.NewDecoder(r.Body).Decode(&body); err != nil || strings.TrimSpace(body.Command) == "" {
		writeJSON(w, http.StatusBadRequest, map[string]any{"error": "command is required"})
		return
	}
	if err := s.hub.SendDeviceCommand(protocol.DeviceCommandPayload{
		DeviceID: deviceID,
		Command:  body.Command,
		Args:     body.Args,
	}); err != nil {
		writeJSON(w, http.StatusInternalServerError, map[string]any{"error": err.Error()})
		return
	}
	writeJSON(w, http.StatusAccepted, map[string]any{"status": "dispatched", "device_id": deviceID, "command": body.Command})
}

func (s *Server) handleSetAudioRoute(w http.ResponseWriter, r *http.Request) {
	var body protocol.AudioRoutePayload
	if err := json.NewDecoder(r.Body).Decode(&body); err != nil {
		writeJSON(w, http.StatusBadRequest, map[string]any{"error": "invalid json body"})
		return
	}
	if err := s.hub.SetAudioRoute(body.Mode); err != nil {
		writeJSON(w, http.StatusBadRequest, map[string]any{"error": err.Error()})
		return
	}
	writeJSON(w, http.StatusOK, map[string]any{"audio_route_mode": body.Mode})
}

func (s *Server) handleManualPrompt(w http.ResponseWriter, r *http.Request) {
	var body protocol.ManualPromptPayload
	if err := json.NewDecoder(r.Body).Decode(&body); err != nil || strings.TrimSpace(body.Text) == "" {
		writeJSON(w, http.StatusBadRequest, map[string]any{"error": "text prompt is required"})
		return
	}
	if err := s.hub.SubmitManualPrompt(body); err != nil {
		writeJSON(w, http.StatusInternalServerError, map[string]any{"error": err.Error()})
		return
	}
	writeJSON(w, http.StatusAccepted, map[string]any{"status": "queued"})
}

func (s *Server) handleInterrupt(w http.ResponseWriter, r *http.Request) {
	s.hub.TriggerBargeIn("rest", "default", "")
	writeJSON(w, http.StatusOK, map[string]any{"status": "interrupted"})
}

func (s *Server) handleAssistantWake(w http.ResponseWriter, r *http.Request) {
	var body struct {
		Awake bool `json:"awake"`
	}
	if err := json.NewDecoder(r.Body).Decode(&body); err != nil {
		writeJSON(w, http.StatusBadRequest, map[string]any{"error": "invalid json body"})
		return
	}
	if err := s.hub.SetAssistantWake(body.Awake); err != nil {
		writeJSON(w, http.StatusInternalServerError, map[string]any{"error": err.Error()})
		return
	}
	writeJSON(w, http.StatusOK, map[string]any{"awake": body.Awake})
}

func (s *Server) handleEdgeWS(w http.ResponseWriter, r *http.Request) {
	conn, err := s.upgrader.Upgrade(w, r, nil)
	if err != nil {
		return
	}
	deviceID := r.URL.Query().Get("device_id")
	kind := r.URL.Query().Get("kind")
	s.hub.ServeEdge(deviceID, kind, conn)
}

func (s *Server) handleAIWS(w http.ResponseWriter, r *http.Request) {
	conn, err := s.upgrader.Upgrade(w, r, nil)
	if err != nil {
		return
	}
	s.hub.ServeAI(conn)
}

func (s *Server) handleDashboardWS(w http.ResponseWriter, r *http.Request) {
	conn, err := s.upgrader.Upgrade(w, r, nil)
	if err != nil {
		return
	}
	s.hub.ServeDashboard(conn)
}

func (s *Server) withCORS(next http.Handler) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		origin := r.Header.Get("Origin")
		if origin != "" && s.originAllowed(origin) {
			w.Header().Set("Access-Control-Allow-Origin", origin)
			w.Header().Set("Vary", "Origin")
		} else if len(s.cfg.CORSAllowedOrigins) == 1 && s.cfg.CORSAllowedOrigins[0] == "*" {
			w.Header().Set("Access-Control-Allow-Origin", "*")
		}
		w.Header().Set("Access-Control-Allow-Methods", "GET, POST, PUT, PATCH, DELETE, OPTIONS")
		w.Header().Set("Access-Control-Allow-Headers", "Content-Type, Authorization")
		if r.Method == http.MethodOptions {
			w.WriteHeader(http.StatusNoContent)
			return
		}
		next.ServeHTTP(w, r)
	})
}

func (s *Server) originAllowed(origin string) bool {
	for _, allowed := range s.cfg.CORSAllowedOrigins {
		if allowed == "*" || allowed == origin {
			return true
		}
	}
	return false
}

func writeJSON(w http.ResponseWriter, code int, v any) {
	w.Header().Set("Content-Type", "application/json")
	w.WriteHeader(code)
	_ = json.NewEncoder(w).Encode(v)
}
