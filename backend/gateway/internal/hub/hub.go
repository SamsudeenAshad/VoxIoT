package hub

import (
	"encoding/json"
	"log"
	"sync"
	"time"

	"github.com/gorilla/websocket"

	"github.com/SamsudeenAshad/VoxIoT/backend/gateway/internal/protocol"
	"github.com/SamsudeenAshad/VoxIoT/backend/gateway/internal/registry"
)

type outboundMsg struct {
	msgType int
	data    []byte
}

// Client wraps a single WebSocket connection with non-blocking outbound queueing.
type Client struct {
	ID      string
	Role    string // edge | ai | dashboard
	Kind    string // laptop_bridge | esp32 | ai_engine | dashboard
	conn    *websocket.Conn
	send    chan outboundMsg
	closeMu sync.Mutex
	closed  bool
}

func newClient(id, role, kind string, conn *websocket.Conn) *Client {
	return &Client{
		ID:   id,
		Role: role,
		Kind: kind,
		conn: conn,
		send: make(chan outboundMsg, 1024),
	}
}

func (c *Client) enqueue(msgType int, data []byte) bool {
	c.closeMu.Lock()
	defer c.closeMu.Unlock()
	if c.closed {
		return false
	}
	select {
	case c.send <- outboundMsg{msgType: msgType, data: data}:
		return true
	default:
		// Drop oldest/overflow frame under backpressure to maintain low latency.
		return false
	}
}

func (c *Client) sendEnvelope(env protocol.Envelope) {
	raw, err := json.Marshal(env)
	if err != nil {
		return
	}
	c.enqueue(websocket.TextMessage, raw)
}

func (c *Client) close() {
	c.closeMu.Lock()
	if !c.closed {
		c.closed = true
		close(c.send)
	}
	c.closeMu.Unlock()
	_ = c.conn.Close()
}

func (c *Client) writePump() {
	ticker := time.NewTicker(25 * time.Second)
	defer func() {
		ticker.Stop()
		_ = c.conn.Close()
	}()
	for {
		select {
		case msg, ok := <-c.send:
			if !ok {
				_ = c.conn.WriteMessage(websocket.CloseMessage, []byte{})
				return
			}
			_ = c.conn.SetWriteDeadline(time.Now().Add(10 * time.Second))
			if err := c.conn.WriteMessage(msg.msgType, msg.data); err != nil {
				return
			}
		case <-ticker.C:
			_ = c.conn.SetWriteDeadline(time.Now().Add(5 * time.Second))
			if err := c.conn.WriteMessage(websocket.PingMessage, nil); err != nil {
				return
			}
		}
	}
}

// Hub coordinates full-duplex binary audio and JSON events between Edge nodes, AI Engine, and Dashboards.
type Hub struct {
	reg        *registry.Registry
	mu         sync.RWMutex
	edges      map[string]*Client
	ai         *Client
	dashboards map[*Client]struct{}
}

// New creates a new Hub bound to the shared device/pipeline Registry.
func New(reg *registry.Registry) *Hub {
	return &Hub{
		reg:        reg,
		edges:      make(map[string]*Client),
		dashboards: make(map[*Client]struct{}),
	}
}

// ActiveClientCount returns total connected WebSocket clients.
func (h *Hub) ActiveClientCount() int {
	h.mu.RLock()
	defer h.mu.RUnlock()
	count := len(h.edges) + len(h.dashboards)
	if h.ai != nil {
		count++
	}
	return count
}

// ServeEdge handles an edge device WebSocket lifecycle (Laptop Audio Bridge or ESP32).
func (h *Hub) ServeEdge(deviceID, kind string, conn *websocket.Conn) {
	if deviceID == "" {
		deviceID = "edge-unknown"
	}
	if kind == "" {
		kind = "laptop_bridge"
	}
	client := newClient(deviceID, "edge", kind, conn)

	h.mu.Lock()
	if prev, ok := h.edges[deviceID]; ok {
		prev.close()
	}
	h.edges[deviceID] = client
	h.mu.Unlock()

	if kind != "web_mic" {
		h.reg.UpsertDevice(protocol.DeviceHelloPayload{
			DeviceID:  deviceID,
			Kind:      kind,
			Transport: "websocket",
		})
		h.BroadcastSnapshot()
	}

	go client.writePump()
	defer func() {
		h.mu.Lock()
		if h.edges[deviceID] == client {
			delete(h.edges, deviceID)
		}
		h.mu.Unlock()
		client.close()
		if kind != "web_mic" {
			h.reg.MarkOffline(deviceID)
			h.BroadcastSnapshot()
		}
	}()

	for {
		msgType, data, err := conn.ReadMessage()
		if err != nil {
			return
		}
		switch msgType {
		case websocket.BinaryMessage:
			h.routeEdgeAudioToAI(client, data)
		case websocket.TextMessage:
			h.handleEdgeEvent(client, data)
		}
	}
}

// ServeAI handles the Python LlamaIndex AI Engine WebSocket lifecycle.
func (h *Hub) ServeAI(conn *websocket.Conn) {
	client := newClient("ai-engine", "ai", "ai_engine", conn)

	h.mu.Lock()
	if h.ai != nil {
		h.ai.close()
	}
	h.ai = client
	h.mu.Unlock()

	h.reg.UpsertDevice(protocol.DeviceHelloPayload{
		DeviceID:  "ai-engine",
		Name:      "LlamaIndex AI & Memory Engine",
		Kind:      "ai_engine",
		Transport: "websocket",
	})
	h.BroadcastSnapshot()

	go client.writePump()
	defer func() {
		h.mu.Lock()
		if h.ai == client {
			h.ai = nil
		}
		h.mu.Unlock()
		client.close()
		h.reg.MarkOffline("ai-engine")
		h.BroadcastSnapshot()
	}()

	for {
		msgType, data, err := conn.ReadMessage()
		if err != nil {
			return
		}
		switch msgType {
		case websocket.BinaryMessage:
			h.routeAIAudioToEdge(data)
		case websocket.TextMessage:
			h.handleAIEvent(data)
		}
	}
}

// ServeDashboard handles a Next.js Mission Control client connection.
func (h *Hub) ServeDashboard(conn *websocket.Conn) {
	client := newClient("dashboard", "dashboard", "dashboard", conn)

	h.mu.Lock()
	h.dashboards[client] = struct{}{}
	h.mu.Unlock()

	go client.writePump()
	h.sendSnapshotTo(client)

	defer func() {
		h.mu.Lock()
		delete(h.dashboards, client)
		h.mu.Unlock()
		client.close()
	}()

	for {
		msgType, data, err := conn.ReadMessage()
		if err != nil {
			return
		}
		if msgType == websocket.TextMessage {
			h.handleDashboardEvent(data)
		}
	}
}

func (h *Hub) routeEdgeAudioToAI(edge *Client, pcm []byte) {
	if !h.isActiveAudioEdge(edge) {
		return
	}
	if edge.Kind != "web_mic" && !h.reg.IsModuleEnabled(edge.ID, "microphone") {
		return
	}
	h.mu.RLock()
	ai := h.ai
	h.mu.RUnlock()
	if ai != nil {
		ai.enqueue(websocket.BinaryMessage, pcm)
	}
}

func (h *Hub) routeAIAudioToEdge(pcm []byte) {
	target := h.activeAudioEdge()
	if target == nil {
		return
	}
	if !h.reg.IsModuleEnabled(target.ID, "speaker") {
		return
	}
	target.enqueue(websocket.BinaryMessage, pcm)
}

func (h *Hub) isActiveAudioEdge(edge *Client) bool {
	if edge.Kind == "web_mic" {
		return true
	}
	route := h.reg.AudioRoute()
	if (route == protocol.AudioRouteLaptopBridge || route == protocol.AudioRouteHybridESP32Spk) && edge.Kind == "laptop_bridge" {
		return true
	}
	if route == protocol.AudioRouteESP32I2S && edge.Kind == "esp32" {
		return true
	}
	return false
}

func (h *Hub) activeAudioEdge() *Client {
	route := h.reg.AudioRoute()
	wantKind := "laptop_bridge"
	if route == protocol.AudioRouteESP32I2S || route == protocol.AudioRouteHybridESP32Spk {
		wantKind = "esp32"
	}
	h.mu.RLock()
	defer h.mu.RUnlock()
	for _, c := range h.edges {
		if c.Kind == wantKind {
			return c
		}
	}
	return nil
}

func (h *Hub) handleEdgeEvent(edge *Client, raw []byte) {
	var env protocol.Envelope
	if err := json.Unmarshal(raw, &env); err != nil {
		log.Printf("[hub] invalid edge envelope from %s: %v", edge.ID, err)
		return
	}
	if env.Source == "" {
		env.Source = edge.ID
	}

	switch env.Type {
	case protocol.EventDeviceHello:
		var hello protocol.DeviceHelloPayload
		if err := json.Unmarshal(env.Payload, &hello); err == nil {
			if hello.DeviceID == "" {
				hello.DeviceID = edge.ID
			}
			if hello.Kind == "" {
				hello.Kind = edge.Kind
			}
			h.reg.UpsertDevice(hello)
			h.BroadcastSnapshot()
		}
	case protocol.EventDeviceHeartbeat:
		var hb protocol.DeviceHeartbeatPayload
		if err := json.Unmarshal(env.Payload, &hb); err == nil {
			if hb.DeviceID == "" {
				hb.DeviceID = edge.ID
			}
			if _, err := h.reg.Heartbeat(hb); err != nil {
				h.reg.UpsertDevice(protocol.DeviceHelloPayload{
					DeviceID: hb.DeviceID,
					Kind:     edge.Kind,
					Metrics:  hb.Metrics,
					Modules:  hb.Modules,
				})
			}
			h.BroadcastSnapshot()
		}
	case protocol.EventSpeechStart:
		if !h.isActiveAudioEdge(edge) || (edge.Kind != "web_mic" && !h.reg.IsModuleEnabled(edge.ID, "microphone")) {
			return
		}
		h.reg.SetPipelineState(protocol.StageListening, env.TurnID, "Speech detected on "+edge.ID, nil)
		h.forwardToAI(raw)
		h.notifyHardwareStage(protocol.StageListening, env.TurnID)
		h.broadcastDashboards(raw)
		h.BroadcastSnapshot()
	case protocol.EventSpeechEnd:
		if !h.isActiveAudioEdge(edge) {
			return
		}
		h.reg.SetPipelineState(protocol.StageTranscribing, env.TurnID, "Transcribing utterance", nil)
		h.forwardToAI(raw)
		h.notifyHardwareStage(protocol.StageTranscribing, env.TurnID)
		h.broadcastDashboards(raw)
		h.BroadcastSnapshot()
	case protocol.EventBargeIn:
		h.TriggerBargeIn(edge.ID, env.SessionID, env.TurnID)
	default:
		h.broadcastDashboards(raw)
	}
}

func (h *Hub) handleAIEvent(raw []byte) {
	var env protocol.Envelope
	if err := json.Unmarshal(raw, &env); err != nil {
		log.Printf("[hub] invalid AI envelope: %v", err)
		return
	}

	switch env.Type {
	case protocol.EventDeviceHello:
		var hello protocol.DeviceHelloPayload
		if err := json.Unmarshal(env.Payload, &hello); err == nil {
			if hello.DeviceID == "" {
				hello.DeviceID = "ai-engine"
			}
			h.reg.UpsertDevice(hello)
			h.BroadcastSnapshot()
		}
	case protocol.EventDeviceHeartbeat:
		var hb protocol.DeviceHeartbeatPayload
		if err := json.Unmarshal(env.Payload, &hb); err == nil {
			if hb.DeviceID == "" {
				hb.DeviceID = "ai-engine"
			}
			_, _ = h.reg.Heartbeat(hb)
			h.BroadcastSnapshot()
		}
	case protocol.EventPipelineState:
		var ps protocol.PipelineStatePayload
		if err := json.Unmarshal(env.Payload, &ps); err == nil && ps.Stage != "" {
			h.reg.SetPipelineState(ps.Stage, env.TurnID, ps.Detail, ps.LatencyMs)
			h.notifyHardwareStage(ps.Stage, env.TurnID)
		}
		h.broadcastDashboards(raw)
		h.BroadcastSnapshot()
	case protocol.EventTranscriptFinal:
		var p struct {
			Text string `json:"text"`
		}
		if err := json.Unmarshal(env.Payload, &p); err == nil && p.Text != "" {
			h.reg.RecordTurn(protocol.TurnRecord{
				TurnID:    env.TurnID,
				SessionID: env.SessionID,
				Role:      "user",
				Text:      p.Text,
				Source:    env.Source,
			})
		}
		h.broadcastDashboards(raw)
		h.BroadcastSnapshot()
	case protocol.EventAssistantFinal:
		var p struct {
			Text      string           `json:"text"`
			Citations []map[string]any `json:"citations"`
			LatencyMs map[string]int   `json:"latency_ms"`
		}
		if err := json.Unmarshal(env.Payload, &p); err == nil && p.Text != "" {
			h.reg.RecordTurn(protocol.TurnRecord{
				TurnID:    env.TurnID,
				SessionID: env.SessionID,
				Role:      "assistant",
				Text:      p.Text,
				Source:    "ai-engine",
				Citations: p.Citations,
				LatencyMs: p.LatencyMs,
			})
		}
		h.broadcastDashboards(raw)
		h.BroadcastSnapshot()
	case protocol.EventAudioStreamStart, protocol.EventAudioStreamEnd:
		// Notify all edge nodes so both speaker output and laptop mic echo-guard stay synchronized.
		h.broadcastAllEdges(raw)
		h.broadcastDashboards(raw)
	default:
		h.broadcastDashboards(raw)
	}
}

func (h *Hub) handleDashboardEvent(raw []byte) {
	var env protocol.Envelope
	if err := json.Unmarshal(raw, &env); err != nil {
		return
	}

	switch env.Type {
	case protocol.EventModuleToggle:
		var p protocol.ModuleTogglePayload
		if err := json.Unmarshal(env.Payload, &p); err == nil {
			_, _ = h.ToggleModule(p.DeviceID, p.ModuleID, p.Enabled)
		}
	case protocol.EventAudioRouteSet:
		var p protocol.AudioRoutePayload
		if err := json.Unmarshal(env.Payload, &p); err == nil {
			_ = h.SetAudioRoute(p.Mode)
		}
	case protocol.EventManualPrompt:
		var p protocol.ManualPromptPayload
		if err := json.Unmarshal(env.Payload, &p); err == nil && p.Text != "" {
			_ = h.SubmitManualPrompt(p)
		}
	case protocol.EventBargeIn:
		h.TriggerBargeIn("dashboard", env.SessionID, env.TurnID)
	case protocol.EventDeviceCommand:
		var p protocol.DeviceCommandPayload
		if err := json.Unmarshal(env.Payload, &p); err == nil {
			_ = h.SendDeviceCommand(p)
		}
	}
}

// ToggleModule updates registry state, notifies the target device, and broadcasts to dashboards.
func (h *Hub) ToggleModule(deviceID, moduleID string, enabled bool) (protocol.DeviceInfo, error) {
	dev, err := h.reg.ToggleModule(deviceID, moduleID, enabled)
	if err != nil {
		return protocol.DeviceInfo{}, err
	}
	if env, err := protocol.NewEnvelope(protocol.EventModuleToggle, "gateway", "", "", protocol.ModuleTogglePayload{
		DeviceID: deviceID,
		ModuleID: moduleID,
		Enabled:  enabled,
	}); err == nil {
		h.sendToDevice(deviceID, env)
	}
	h.BroadcastSnapshot()
	return dev, nil
}

// SetAudioRoute switches active audio routing and notifies AI + all connected clients.
func (h *Hub) SetAudioRoute(mode string) error {
	if err := h.reg.SetAudioRoute(mode); err != nil {
		return err
	}
	if env, err := protocol.NewEnvelope(protocol.EventAudioRouteSet, "gateway", "", "", protocol.AudioRoutePayload{Mode: mode}); err == nil {
		if raw, mErr := json.Marshal(env); mErr == nil {
			h.forwardToAI(raw)
			h.broadcastAllEdges(raw)
		}
	}
	h.BroadcastSnapshot()
	return nil
}

// SubmitManualPrompt forwards a manual text prompt to the AI engine and records the turn.
func (h *Hub) SubmitManualPrompt(prompt protocol.ManualPromptPayload) error {
	sessionID := prompt.SessionID
	if sessionID == "" {
		sessionID = "default"
	}
	turnID := "manual-" + time.Now().UTC().Format("20060102150405.000")
	h.reg.RecordTurn(protocol.TurnRecord{
		TurnID:    turnID,
		SessionID: sessionID,
		Role:      "user",
		Text:      prompt.Text,
		Source:    "dashboard",
	})
	h.reg.SetPipelineState(protocol.StageThinking, turnID, "Processing manual prompt", nil)
	env, err := protocol.NewEnvelope(protocol.EventManualPrompt, "dashboard", sessionID, turnID, prompt)
	if err != nil {
		return err
	}
	raw, err := json.Marshal(env)
	if err != nil {
		return err
	}
	h.forwardToAI(raw)
	h.notifyHardwareStage(protocol.StageThinking, turnID)
	h.broadcastDashboards(raw)
	h.BroadcastSnapshot()
	return nil
}

// TriggerBargeIn cancels active generation and flushes speaker output immediately.
func (h *Hub) TriggerBargeIn(source, sessionID, turnID string) {
	h.reg.SetPipelineState(protocol.StageIdle, turnID, "Interrupted ("+source+")", nil)
	if env, err := protocol.NewEnvelope(protocol.EventBargeIn, source, sessionID, turnID, map[string]any{"reason": "barge_in"}); err == nil {
		if raw, mErr := json.Marshal(env); mErr == nil {
			h.forwardToAI(raw)
			h.broadcastDashboards(raw)
		}
	}
	if flushEnv, err := protocol.NewEnvelope(protocol.EventAudioFlush, "gateway", sessionID, turnID, map[string]any{}); err == nil {
		if target := h.activeAudioEdge(); target != nil {
			target.sendEnvelope(flushEnv)
		}
	}
	h.notifyHardwareStage(protocol.StageIdle, turnID)
	h.BroadcastSnapshot()
}

// SendDeviceCommand sends a direct control command to a connected device.
func (h *Hub) SendDeviceCommand(cmd protocol.DeviceCommandPayload) error {
	env, err := protocol.NewEnvelope(protocol.EventDeviceCommand, "gateway", "", "", cmd)
	if err != nil {
		return err
	}
	h.sendToDevice(cmd.DeviceID, env)
	return nil
}

// SetAssistantWake forwards a manual wake/sleep command to the AI engine.
func (h *Hub) SetAssistantWake(awake bool) error {
	env, err := protocol.NewEnvelope(protocol.EventAssistantWakeSet, "dashboard", "default", "", map[string]any{"awake": awake})
	if err != nil {
		return err
	}
	raw, err := json.Marshal(env)
	if err != nil {
		return err
	}
	h.forwardToAI(raw)
	stage := protocol.StageSleeping
	detail := `Sleeping — say "Hi Udo" to wake`
	if awake {
		stage = protocol.StageIdle
		detail = `Awake — listening (say "Bye Udo" to sleep)`
	}
	h.reg.SetPipelineState(stage, "", detail, nil)
	h.notifyHardwareStage(stage, "")
	h.BroadcastSnapshot()
	return nil
}

// BroadcastSnapshot sends the complete system state snapshot to every dashboard client.
func (h *Hub) BroadcastSnapshot() {
	snap := h.reg.Snapshot(h.ActiveClientCount())
	env, err := protocol.NewEnvelope(protocol.EventStateSnapshot, "gateway", "", "", snap)
	if err != nil {
		return
	}
	raw, err := json.Marshal(env)
	if err != nil {
		return
	}
	h.broadcastDashboards(raw)
}

func (h *Hub) sendSnapshotTo(c *Client) {
	snap := h.reg.Snapshot(h.ActiveClientCount())
	env, err := protocol.NewEnvelope(protocol.EventStateSnapshot, "gateway", "", "", snap)
	if err != nil {
		return
	}
	c.sendEnvelope(env)
}

func (h *Hub) notifyHardwareStage(stage, turnID string) {
	env, err := protocol.NewEnvelope(protocol.EventPipelineState, "gateway", "", turnID, protocol.PipelineStatePayload{Stage: stage})
	if err != nil {
		return
	}
	h.mu.RLock()
	defer h.mu.RUnlock()
	for _, edge := range h.edges {
		if edge.Kind == "esp32" {
			edge.sendEnvelope(env)
		}
	}
}

func (h *Hub) sendToDevice(deviceID string, env protocol.Envelope) {
	h.mu.RLock()
	edge := h.edges[deviceID]
	ai := h.ai
	h.mu.RUnlock()
	if edge != nil {
		edge.sendEnvelope(env)
		return
	}
	if deviceID == "ai-engine" && ai != nil {
		ai.sendEnvelope(env)
	}
}

func (h *Hub) forwardToAI(raw []byte) {
	h.mu.RLock()
	ai := h.ai
	h.mu.RUnlock()
	if ai != nil {
		ai.enqueue(websocket.TextMessage, raw)
	}
}

func (h *Hub) broadcastAllEdges(raw []byte) {
	h.mu.RLock()
	defer h.mu.RUnlock()
	for _, edge := range h.edges {
		edge.enqueue(websocket.TextMessage, raw)
	}
}

func (h *Hub) broadcastDashboards(raw []byte) {
	h.mu.RLock()
	defer h.mu.RUnlock()
	for dash := range h.dashboards {
		dash.enqueue(websocket.TextMessage, raw)
	}
}
