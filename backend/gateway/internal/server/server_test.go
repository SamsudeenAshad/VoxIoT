package server

import (
	"bytes"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
	"time"

	"github.com/gorilla/websocket"

	"github.com/SamsudeenAshad/VoxIoT/backend/gateway/internal/config"
	"github.com/SamsudeenAshad/VoxIoT/backend/gateway/internal/hub"
	"github.com/SamsudeenAshad/VoxIoT/backend/gateway/internal/protocol"
	"github.com/SamsudeenAshad/VoxIoT/backend/gateway/internal/registry"
)

func newTestServer(t *testing.T) (*httptest.Server, *registry.Registry) {
	t.Helper()
	cfg := config.Config{
		DefaultAudioRoute:  protocol.AudioRouteLaptopBridge,
		CORSAllowedOrigins: []string{"*"},
		HeartbeatTimeout:   10 * time.Second,
	}
	reg := registry.New(cfg.DefaultAudioRoute)
	h := hub.New(reg)
	srv := New(cfg, reg, h)
	ts := httptest.NewServer(srv.Handler())
	t.Cleanup(ts.Close)
	return ts, reg
}

func wsURL(httpURL, path string) string {
	return "ws" + strings.TrimPrefix(httpURL, "http") + path
}

func TestHealthAndRESTControls(t *testing.T) {
	ts, _ := newTestServer(t)

	resp, err := http.Get(ts.URL + "/health")
	if err != nil {
		t.Fatalf("GET /health failed: %v", err)
	}
	defer resp.Body.Close()
	if resp.StatusCode != http.StatusOK {
		t.Fatalf("expected 200, got %d", resp.StatusCode)
	}

	// Switch audio route to esp32_i2s
	body := bytes.NewBufferString(`{"mode":"esp32_i2s"}`)
	resp2, err := http.Post(ts.URL+"/api/audio/route", "application/json", body)
	if err != nil {
		t.Fatalf("POST /api/audio/route failed: %v", err)
	}
	defer resp2.Body.Close()
	if resp2.StatusCode != http.StatusOK {
		t.Fatalf("expected 200, got %d", resp2.StatusCode)
	}

	// Toggle module off
	resp3, err := http.Post(ts.URL+"/api/devices/laptop-bridge/modules/laptop_mic/toggle", "application/json", bytes.NewBufferString(`{"enabled":false}`))
	if err != nil {
		t.Fatalf("POST toggle failed: %v", err)
	}
	defer resp3.Body.Close()
	if resp3.StatusCode != http.StatusOK {
		t.Fatalf("expected 200, got %d", resp3.StatusCode)
	}
}

func TestFullDuplexWebSocketAudioAndBargeIn(t *testing.T) {
	ts, _ := newTestServer(t)
	dialer := websocket.DefaultDialer

	// Connect Dashboard, AI Engine, Laptop Bridge, and ESP32
	dashConn, _, err := dialer.Dial(wsURL(ts.URL, "/ws/dashboard"), nil)
	if err != nil {
		t.Fatalf("dashboard dial failed: %v", err)
	}
	defer dashConn.Close()

	// Expect initial state.snapshot on dashboard
	_ = dashConn.SetReadDeadline(time.Now().Add(2 * time.Second))
	_, snapBytes, err := dashConn.ReadMessage()
	if err != nil {
		t.Fatalf("expected initial snapshot: %v", err)
	}
	var snapEnv protocol.Envelope
	if err := json.Unmarshal(snapBytes, &snapEnv); err != nil || snapEnv.Type != protocol.EventStateSnapshot {
		t.Fatalf("expected state.snapshot envelope, got %s", string(snapBytes))
	}

	aiConn, _, err := dialer.Dial(wsURL(ts.URL, "/ws/ai"), nil)
	if err != nil {
		t.Fatalf("ai dial failed: %v", err)
	}
	defer aiConn.Close()

	edgeConn, _, err := dialer.Dial(wsURL(ts.URL, "/ws/edge?device_id=laptop-bridge&kind=laptop_bridge"), nil)
	if err != nil {
		t.Fatalf("edge dial failed: %v", err)
	}
	defer edgeConn.Close()

	espConn, _, err := dialer.Dial(wsURL(ts.URL, "/ws/edge?device_id=esp32-main&kind=esp32"), nil)
	if err != nil {
		t.Fatalf("esp32 dial failed: %v", err)
	}
	defer espConn.Close()

	// Allow connection registrations to settle
	time.Sleep(50 * time.Millisecond)

	// 1. Edge sends binary PCM -> AI Engine must receive exact PCM bytes
	pcmIn := []byte{0x01, 0x02, 0x03, 0x04, 0x05, 0x06}
	if err := edgeConn.WriteMessage(websocket.BinaryMessage, pcmIn); err != nil {
		t.Fatalf("edge write pcm failed: %v", err)
	}
	_ = aiConn.SetReadDeadline(time.Now().Add(2 * time.Second))
	mt, gotPCM, err := aiConn.ReadMessage()
	if err != nil || mt != websocket.BinaryMessage || !bytes.Equal(gotPCM, pcmIn) {
		t.Fatalf("ai did not receive expected pcm: mt=%d got=%v err=%v", mt, gotPCM, err)
	}

	// 2. AI sends binary TTS PCM -> active edge (laptop-bridge) must receive it
	pcmOut := []byte{0xAA, 0xBB, 0xCC, 0xDD}
	if err := aiConn.WriteMessage(websocket.BinaryMessage, pcmOut); err != nil {
		t.Fatalf("ai write pcm failed: %v", err)
	}
	_ = edgeConn.SetReadDeadline(time.Now().Add(2 * time.Second))
	mt2, gotOut, err := edgeConn.ReadMessage()
	if err != nil || mt2 != websocket.BinaryMessage || !bytes.Equal(gotOut, pcmOut) {
		t.Fatalf("edge did not receive expected TTS pcm: mt=%d got=%v err=%v", mt2, gotOut, err)
	}

	// 3. AI sends pipeline.state = speaking -> ESP32 must receive LED stage notification
	stateEnv, _ := protocol.NewEnvelope(protocol.EventPipelineState, "ai-engine", "default", "t1", protocol.PipelineStatePayload{Stage: protocol.StageSpeaking})
	stateBytes, _ := json.Marshal(stateEnv)
	if err := aiConn.WriteMessage(websocket.TextMessage, stateBytes); err != nil {
		t.Fatalf("ai write pipeline.state failed: %v", err)
	}
	_ = espConn.SetReadDeadline(time.Now().Add(2 * time.Second))
	_, espMsg, err := espConn.ReadMessage()
	if err != nil {
		t.Fatalf("esp32 did not receive pipeline.state: %v", err)
	}
	var espEnv protocol.Envelope
	if err := json.Unmarshal(espMsg, &espEnv); err != nil || espEnv.Type != protocol.EventPipelineState {
		t.Fatalf("expected pipeline.state on esp32, got %s", string(espMsg))
	}

	// 4. Barge-in from edge must send audio.flush back to edge
	bargeEnv, _ := protocol.NewEnvelope(protocol.EventBargeIn, "laptop-bridge", "default", "t1", map[string]any{})
	bargeBytes, _ := json.Marshal(bargeEnv)
	if err := edgeConn.WriteMessage(websocket.TextMessage, bargeBytes); err != nil {
		t.Fatalf("edge write barge_in failed: %v", err)
	}
	_ = edgeConn.SetReadDeadline(time.Now().Add(2 * time.Second))
	_, flushMsg, err := edgeConn.ReadMessage()
	if err != nil {
		t.Fatalf("edge did not receive audio.flush: %v", err)
	}
	var flushEnv protocol.Envelope
	if err := json.Unmarshal(flushMsg, &flushEnv); err != nil || flushEnv.Type != protocol.EventAudioFlush {
		t.Fatalf("expected audio.flush on edge, got %s", string(flushMsg))
	}
}
