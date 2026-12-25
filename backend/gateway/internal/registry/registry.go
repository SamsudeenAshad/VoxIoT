package registry

import (
	"errors"
	"sort"
	"sync"
	"time"

	"github.com/SamsudeenAshad/VoxIoT/backend/gateway/internal/protocol"
)

var (
	ErrDeviceNotFound   = errors.New("device not found")
	ErrModuleNotFound   = errors.New("module not found")
	ErrInvalidAudioMode = errors.New("invalid audio route mode")
)

const maxRecentTurns = 50

// Registry maintains thread-safe state for devices, peripheral modules, pipeline stage, and audio routing.
type Registry struct {
	mu             sync.RWMutex
	devices        map[string]*protocol.DeviceInfo
	audioRouteMode string
	pipeline       protocol.PipelineStatus
	recentTurns    []protocol.TurnRecord
}

func isValidAudioRoute(mode string) bool {
	return mode == protocol.AudioRouteLaptopBridge ||
		mode == protocol.AudioRouteHybridESP32Spk ||
		mode == protocol.AudioRouteESP32I2S
}

// New creates a Registry pre-seeded with the default VoxIoT topology nodes.
func New(defaultAudioRoute string) *Registry {
	if !isValidAudioRoute(defaultAudioRoute) {
		defaultAudioRoute = protocol.AudioRouteLaptopBridge
	}
	r := &Registry{
		devices:        make(map[string]*protocol.DeviceInfo),
		audioRouteMode: defaultAudioRoute,
		pipeline: protocol.PipelineStatus{
			Stage:     protocol.StageIdle,
			UpdatedAt: time.Now().UTC(),
		},
		recentTurns: make([]protocol.TurnRecord, 0, maxRecentTurns),
	}
	r.seedDefaultTopology()
	return r
}

func (r *Registry) seedDefaultTopology() {
	r.devices["esp32-main"] = &protocol.DeviceInfo{
		ID:        "esp32-main",
		Name:      "ESP32 Voice Node (CP2102)",
		Kind:      "esp32",
		Status:    "offline",
		Enabled:   true,
		Transport: "usb_serial",
		Metrics:   map[string]any{},
		Modules: []protocol.ModuleInfo{
			{ID: "i2s_mic", Name: "I2S Microphone (INMP441)", Kind: "microphone", Attached: false, Enabled: true, Status: "not_attached"},
			{ID: "i2s_speaker", Name: "I2S Speaker Amp (MAX98357A)", Kind: "speaker", Attached: false, Enabled: true, Status: "not_attached"},
			{ID: "onboard_led", Name: "Status LED (GPIO 2)", Kind: "led", Attached: true, Enabled: true, Status: "offline"},
		},
	}

	r.devices["laptop-bridge"] = &protocol.DeviceInfo{
		ID:        "laptop-bridge",
		Name:      "Laptop Audio Bridge",
		Kind:      "laptop_bridge",
		Status:    "offline",
		Enabled:   true,
		Transport: "websocket",
		Metrics:   map[string]any{},
		Modules: []protocol.ModuleInfo{
			{ID: "laptop_mic", Name: "Laptop Microphone (VAD)", Kind: "microphone", Attached: true, Enabled: true, Status: "offline"},
			{ID: "laptop_speaker", Name: "Laptop Speaker Output", Kind: "speaker", Attached: true, Enabled: true, Status: "offline"},
		},
	}

	r.devices["ai-engine"] = &protocol.DeviceInfo{
		ID:        "ai-engine",
		Name:      "LlamaIndex AI & Memory Engine",
		Kind:      "ai_engine",
		Status:    "offline",
		Enabled:   true,
		Transport: "websocket",
		Metrics:   map[string]any{},
		Modules: []protocol.ModuleInfo{
			{ID: "stt", Name: "STT Adapter", Kind: "ai", Attached: true, Enabled: true, Status: "offline"},
			{ID: "llm", Name: "LLM Orchestrator", Kind: "ai", Attached: true, Enabled: true, Status: "offline"},
			{ID: "tts", Name: "TTS Synthesizer", Kind: "ai", Attached: true, Enabled: true, Status: "offline"},
			{ID: "okf_kb", Name: "OKF Knowledge Base", Kind: "database", Attached: true, Enabled: true, Status: "offline"},
			{ID: "pgvector_rag", Name: "PostgreSQL pgvector RAG", Kind: "database", Attached: false, Enabled: false, Status: "disabled"},
		},
	}
}

// UpsertDevice registers or refreshes a device while preserving user-configured module enable toggles.
func (r *Registry) UpsertDevice(hello protocol.DeviceHelloPayload) protocol.DeviceInfo {
	r.mu.Lock()
	defer r.mu.Unlock()

	now := time.Now().UTC()
	existing, exists := r.devices[hello.DeviceID]
	if !exists {
		existing = &protocol.DeviceInfo{
			ID:      hello.DeviceID,
			Name:    hello.Name,
			Kind:    hello.Kind,
			Enabled: true,
			Metrics: map[string]any{},
		}
		r.devices[hello.DeviceID] = existing
	}

	if hello.Name != "" {
		existing.Name = hello.Name
	}
	if hello.Kind != "" {
		existing.Kind = hello.Kind
	}
	if hello.FirmwareVersion != "" {
		existing.FirmwareVersion = hello.FirmwareVersion
	}
	if hello.Transport != "" {
		existing.Transport = hello.Transport
	}
	existing.Status = "online"
	existing.LastSeen = &now
	if hello.Metrics != nil {
		if existing.Metrics == nil {
			existing.Metrics = map[string]any{}
		}
		for k, v := range hello.Metrics {
			existing.Metrics[k] = v
		}
	}

	if len(hello.Modules) > 0 {
		existing.Modules = mergeModules(existing.Modules, hello.Modules, true)
	} else {
		for i := range existing.Modules {
			existing.Modules[i].Status = computeModuleStatus(existing.Modules[i], true)
		}
	}

	return cloneDevice(*existing)
}

// Heartbeat updates metrics, module statuses, and last_seen timestamp for an active device.
func (r *Registry) Heartbeat(hb protocol.DeviceHeartbeatPayload) (protocol.DeviceInfo, error) {
	r.mu.Lock()
	defer r.mu.Unlock()

	dev, ok := r.devices[hb.DeviceID]
	if !ok {
		return protocol.DeviceInfo{}, ErrDeviceNotFound
	}
	now := time.Now().UTC()
	dev.LastSeen = &now
	dev.Status = "online"
	if hb.Metrics != nil {
		if dev.Metrics == nil {
			dev.Metrics = map[string]any{}
		}
		for k, v := range hb.Metrics {
			dev.Metrics[k] = v
		}
	}
	if len(hb.Modules) > 0 {
		dev.Modules = mergeModules(dev.Modules, hb.Modules, true)
	}
	return cloneDevice(*dev), nil
}

// MarkOffline marks a device and its attached modules offline.
func (r *Registry) MarkOffline(deviceID string) bool {
	r.mu.Lock()
	defer r.mu.Unlock()

	dev, ok := r.devices[deviceID]
	if !ok {
		return false
	}
	if dev.Status == "offline" {
		return false
	}
	dev.Status = "offline"
	for i := range dev.Modules {
		dev.Modules[i].Status = computeModuleStatus(dev.Modules[i], false)
	}
	return true
}

// SweepStale marks devices offline if they haven't sent a heartbeat within timeout.
func (r *Registry) SweepStale(timeout time.Duration) []string {
	r.mu.Lock()
	defer r.mu.Unlock()

	cutoff := time.Now().UTC().Add(-timeout)
	var expired []string
	for id, dev := range r.devices {
		if dev.Status == "online" && dev.LastSeen != nil && dev.LastSeen.Before(cutoff) {
			dev.Status = "offline"
			for i := range dev.Modules {
				dev.Modules[i].Status = computeModuleStatus(dev.Modules[i], false)
			}
			expired = append(expired, id)
		}
	}
	return expired
}

// ToggleModule enables or disables a specific module on a device.
func (r *Registry) ToggleModule(deviceID, moduleID string, enabled bool) (protocol.DeviceInfo, error) {
	r.mu.Lock()
	defer r.mu.Unlock()

	dev, ok := r.devices[deviceID]
	if !ok {
		return protocol.DeviceInfo{}, ErrDeviceNotFound
	}
	found := false
	deviceOnline := dev.Status == "online"
	for i := range dev.Modules {
		if dev.Modules[i].ID == moduleID {
			dev.Modules[i].Enabled = enabled
			dev.Modules[i].Status = computeModuleStatus(dev.Modules[i], deviceOnline)
			found = true
			break
		}
	}
	if !found {
		return protocol.DeviceInfo{}, ErrModuleNotFound
	}
	return cloneDevice(*dev), nil
}

// IsModuleEnabled checks whether a device's module kind (e.g., "microphone", "speaker") is enabled.
func (r *Registry) IsModuleEnabled(deviceID, kind string) bool {
	r.mu.RLock()
	defer r.mu.RUnlock()

	dev, ok := r.devices[deviceID]
	if !ok || !dev.Enabled {
		return false
	}
	for _, m := range dev.Modules {
		if m.Kind == kind {
			return m.Enabled && m.Attached
		}
	}
	return true
}

// SetAudioRoute changes the active audio route ("laptop_bridge", "hybrid_esp32_spk", or "esp32_i2s").
func (r *Registry) SetAudioRoute(mode string) error {
	if !isValidAudioRoute(mode) {
		return ErrInvalidAudioMode
	}
	r.mu.Lock()
	defer r.mu.Unlock()
	r.audioRouteMode = mode
	return nil
}

// AudioRoute returns the active audio routing mode.
func (r *Registry) AudioRoute() string {
	r.mu.RLock()
	defer r.mu.RUnlock()
	return r.audioRouteMode
}

// SetPipelineState updates the live pipeline stage and telemetry.
func (r *Registry) SetPipelineState(stage, turnID, detail string, latency map[string]int) protocol.PipelineStatus {
	r.mu.Lock()
	defer r.mu.Unlock()

	r.pipeline.Stage = stage
	if turnID != "" {
		r.pipeline.TurnID = turnID
	}
	r.pipeline.Detail = detail
	if latency != nil {
		if r.pipeline.LatencyMs == nil {
			r.pipeline.LatencyMs = map[string]int{}
		}
		for k, v := range latency {
			r.pipeline.LatencyMs[k] = v
		}
	}
	r.pipeline.UpdatedAt = time.Now().UTC()
	return r.pipeline
}

// RecordTurn appends a user or assistant turn to the bounded history buffer.
func (r *Registry) RecordTurn(turn protocol.TurnRecord) {
	r.mu.Lock()
	defer r.mu.Unlock()

	if turn.CreatedAt.IsZero() {
		turn.CreatedAt = time.Now().UTC()
	}
	if len(r.recentTurns) >= maxRecentTurns {
		copy(r.recentTurns, r.recentTurns[1:])
		r.recentTurns[len(r.recentTurns)-1] = turn
		return
	}
	r.recentTurns = append(r.recentTurns, turn)
}

// ListDevices returns all devices sorted deterministically by ID.
func (r *Registry) ListDevices() []protocol.DeviceInfo {
	r.mu.RLock()
	defer r.mu.RUnlock()

	out := make([]protocol.DeviceInfo, 0, len(r.devices))
	for _, dev := range r.devices {
		out = append(out, cloneDevice(*dev))
	}
	sort.Slice(out, func(i, j int) bool { return out[i].ID < out[j].ID })
	return out
}

// Snapshot returns the full system snapshot for dashboard hydration.
func (r *Registry) Snapshot(activeClients int) protocol.StateSnapshot {
	r.mu.RLock()
	defer r.mu.RUnlock()

	devices := make([]protocol.DeviceInfo, 0, len(r.devices))
	for _, dev := range r.devices {
		devices = append(devices, cloneDevice(*dev))
	}
	sort.Slice(devices, func(i, j int) bool { return devices[i].ID < devices[j].ID })

	pipeline := r.pipeline
	pipeline.ActiveClients = activeClients

	turns := make([]protocol.TurnRecord, len(r.recentTurns))
	copy(turns, r.recentTurns)

	return protocol.StateSnapshot{
		AudioRouteMode: r.audioRouteMode,
		Pipeline:       pipeline,
		Devices:        devices,
		RecentTurns:    turns,
	}
}

func mergeModules(existing, incoming []protocol.ModuleInfo, deviceOnline bool) []protocol.ModuleInfo {
	prevEnabled := make(map[string]bool, len(existing))
	hasPrev := make(map[string]bool, len(existing))
	for _, m := range existing {
		prevEnabled[m.ID] = m.Enabled
		hasPrev[m.ID] = true
	}

	merged := make([]protocol.ModuleInfo, 0, len(incoming))
	for _, inc := range incoming {
		mod := inc
		if hasPrev[mod.ID] {
			mod.Enabled = prevEnabled[mod.ID]
		}
		mod.Status = computeModuleStatus(mod, deviceOnline)
		merged = append(merged, mod)
	}
	return merged
}

func computeModuleStatus(m protocol.ModuleInfo, deviceOnline bool) string {
	if !m.Attached {
		return "not_attached"
	}
	if !m.Enabled {
		return "disabled"
	}
	if !deviceOnline {
		return "offline"
	}
	return "online"
}

func cloneDevice(d protocol.DeviceInfo) protocol.DeviceInfo {
	cp := d
	if d.LastSeen != nil {
		t := *d.LastSeen
		cp.LastSeen = &t
	}
	if d.Metrics != nil {
		cp.Metrics = make(map[string]any, len(d.Metrics))
		for k, v := range d.Metrics {
			cp.Metrics[k] = v
		}
	}
	if d.Modules != nil {
		cp.Modules = make([]protocol.ModuleInfo, len(d.Modules))
		copy(cp.Modules, d.Modules)
	}
	return cp
}
