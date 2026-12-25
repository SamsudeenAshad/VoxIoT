package protocol

import (
	"encoding/json"
	"time"
)

// Control event types matching protocol/schemas/events.schema.json.
const (
	EventDeviceHello       = "device.hello"
	EventDeviceHeartbeat   = "device.heartbeat"
	EventDeviceCommand     = "device.command"
	EventModuleToggle      = "module.toggle"
	EventAudioRouteSet     = "audio.route.set"
	EventSpeechStart       = "speech.start"
	EventSpeechEnd         = "speech.end"
	EventBargeIn           = "barge_in"
	EventManualPrompt      = "manual.prompt"
	EventAssistantWakeSet  = "assistant.wake.set"
	EventPipelineState     = "pipeline.state"
	EventTranscriptPartial = "transcript.partial"
	EventTranscriptFinal   = "transcript.final"
	EventAssistantDelta    = "assistant.text.delta"
	EventAssistantFinal    = "assistant.text.final"
	EventKnowledgeCitation = "knowledge.citation"
	EventAudioStreamStart  = "audio.stream.start"
	EventAudioStreamEnd    = "audio.stream.end"
	EventAudioFlush        = "audio.flush"
	EventStateSnapshot     = "state.snapshot"
)

// Pipeline stages.
const (
	StageSleeping     = "sleeping"
	StageIdle         = "idle"
	StageListening    = "listening"
	StageTranscribing = "transcribing"
	StageRetrieving   = "retrieving"
	StageThinking     = "thinking"
	StageSynthesizing = "synthesizing"
	StageSpeaking     = "speaking"
	StageError        = "error"
)

// Audio routing modes.
const (
	AudioRouteLaptopBridge   = "laptop_bridge"
	AudioRouteHybridESP32Spk = "hybrid_esp32_spk"
	AudioRouteESP32I2S       = "esp32_i2s"
)

// Envelope is the canonical JSON control frame exchanged across WebSockets.
type Envelope struct {
	Type      string          `json:"type"`
	TS        time.Time       `json:"ts"`
	Source    string          `json:"source,omitempty"`
	SessionID string          `json:"session_id,omitempty"`
	TurnID    string          `json:"turn_id,omitempty"`
	Payload   json.RawMessage `json:"payload"`
}

// NewEnvelope builds a timestamped Envelope with a marshaled payload.
func NewEnvelope(eventType, source, sessionID, turnID string, payload any) (Envelope, error) {
	if payload == nil {
		payload = map[string]any{}
	}
	raw, err := json.Marshal(payload)
	if err != nil {
		return Envelope{}, err
	}
	return Envelope{
		Type:      eventType,
		TS:        time.Now().UTC(),
		Source:    source,
		SessionID: sessionID,
		TurnID:    turnID,
		Payload:   raw,
	}, nil
}

// ModuleInfo represents a hardware peripheral or software subsystem on a node.
type ModuleInfo struct {
	ID       string         `json:"id"`
	Name     string         `json:"name"`
	Kind     string         `json:"kind"`
	Attached bool           `json:"attached"`
	Enabled  bool           `json:"enabled"`
	Status   string         `json:"status"`
	Details  map[string]any `json:"details,omitempty"`
}

// DeviceInfo represents a physical or logical node in the VoxIoT topology.
type DeviceInfo struct {
	ID              string         `json:"id"`
	Name            string         `json:"name"`
	Kind            string         `json:"kind"` // esp32 | laptop_bridge | ai_engine | database
	Status          string         `json:"status"`
	Enabled         bool           `json:"enabled"`
	FirmwareVersion string         `json:"firmware_version,omitempty"`
	Transport       string         `json:"transport,omitempty"` // websocket | usb_serial | internal
	LastSeen        *time.Time     `json:"last_seen,omitempty"`
	Metrics         map[string]any `json:"metrics,omitempty"`
	Modules         []ModuleInfo   `json:"modules"`
}

// PipelineStatus tracks current stage and latency metrics.
type PipelineStatus struct {
	Stage         string         `json:"stage"`
	TurnID        string         `json:"turn_id,omitempty"`
	Detail        string         `json:"detail,omitempty"`
	UpdatedAt     time.Time      `json:"updated_at"`
	LatencyMs     map[string]int `json:"latency_ms,omitempty"`
	ActiveClients int            `json:"active_clients"`
}

// TurnRecord captures a summarized conversation turn for dashboard display.
type TurnRecord struct {
	TurnID    string           `json:"turn_id"`
	SessionID string           `json:"session_id"`
	Role      string           `json:"role"` // user | assistant
	Text      string           `json:"text"`
	Source    string           `json:"source,omitempty"`
	Citations []map[string]any `json:"citations,omitempty"`
	LatencyMs map[string]int   `json:"latency_ms,omitempty"`
	CreatedAt time.Time        `json:"created_at"`
}

// StateSnapshot is sent to dashboard clients on connect and after topology changes.
type StateSnapshot struct {
	AudioRouteMode string         `json:"audio_route_mode"`
	Pipeline       PipelineStatus `json:"pipeline"`
	Devices        []DeviceInfo   `json:"devices"`
	RecentTurns    []TurnRecord   `json:"recent_turns"`
}

// Payload helpers for control events.
type DeviceHelloPayload struct {
	DeviceID        string         `json:"device_id"`
	Name            string         `json:"name"`
	Kind            string         `json:"kind"`
	FirmwareVersion string         `json:"firmware_version,omitempty"`
	Transport       string         `json:"transport,omitempty"`
	Metrics         map[string]any `json:"metrics,omitempty"`
	Modules         []ModuleInfo   `json:"modules,omitempty"`
}

type DeviceHeartbeatPayload struct {
	DeviceID string         `json:"device_id"`
	Metrics  map[string]any `json:"metrics,omitempty"`
	Modules  []ModuleInfo   `json:"modules,omitempty"`
}

type ModuleTogglePayload struct {
	DeviceID string `json:"device_id"`
	ModuleID string `json:"module_id"`
	Enabled  bool   `json:"enabled"`
}

type AudioRoutePayload struct {
	Mode string `json:"mode"`
}

type ManualPromptPayload struct {
	Text      string `json:"text"`
	Speak     bool   `json:"speak"`
	SessionID string `json:"session_id,omitempty"`
}

type DeviceCommandPayload struct {
	DeviceID string         `json:"device_id"`
	Command  string         `json:"command"`
	Args     map[string]any `json:"args,omitempty"`
}

type PipelineStatePayload struct {
	Stage     string         `json:"stage"`
	Detail    string         `json:"detail,omitempty"`
	LatencyMs map[string]int `json:"latency_ms,omitempty"`
}
