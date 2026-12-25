package registry

import (
	"testing"
	"time"

	"github.com/SamsudeenAshad/VoxIoT/backend/gateway/internal/protocol"
)

func TestRegistryDefaultTopologyAndToggle(t *testing.T) {
	reg := New(protocol.AudioRouteLaptopBridge)

	devices := reg.ListDevices()
	if len(devices) != 3 {
		t.Fatalf("expected 3 seeded devices, got %d", len(devices))
	}

	// Bring laptop-bridge online and verify module enable/disable semantics
	reg.UpsertDevice(protocol.DeviceHelloPayload{
		DeviceID: "laptop-bridge",
		Kind:     "laptop_bridge",
	})
	if !reg.IsModuleEnabled("laptop-bridge", "microphone") {
		t.Fatalf("expected laptop microphone to be enabled by default")
	}

	updated, err := reg.ToggleModule("laptop-bridge", "laptop_mic", false)
	if err != nil {
		t.Fatalf("ToggleModule failed: %v", err)
	}
	if reg.IsModuleEnabled("laptop-bridge", "microphone") {
		t.Fatalf("expected laptop microphone to be disabled after toggle")
	}
	foundDisabled := false
	for _, m := range updated.Modules {
		if m.ID == "laptop_mic" && m.Status == "disabled" {
			foundDisabled = true
		}
	}
	if !foundDisabled {
		t.Fatalf("expected laptop_mic status to be 'disabled'")
	}

	// Heartbeat should preserve user-disabled module state
	_, err = reg.Heartbeat(protocol.DeviceHeartbeatPayload{
		DeviceID: "laptop-bridge",
		Modules: []protocol.ModuleInfo{
			{ID: "laptop_mic", Name: "Laptop Microphone", Kind: "microphone", Attached: true, Enabled: true},
		},
	})
	if err != nil {
		t.Fatalf("Heartbeat failed: %v", err)
	}
	if reg.IsModuleEnabled("laptop-bridge", "microphone") {
		t.Fatalf("heartbeat unexpectedly re-enabled user-disabled module")
	}
}

func TestRegistryAudioRouteAndStaleSweep(t *testing.T) {
	reg := New("invalid_mode")
	if reg.AudioRoute() != protocol.AudioRouteLaptopBridge {
		t.Fatalf("expected fallback audio route laptop_bridge, got %s", reg.AudioRoute())
	}
	if err := reg.SetAudioRoute(protocol.AudioRouteHybridESP32Spk); err != nil {
		t.Fatalf("expected hybrid_esp32_spk route to succeed: %v", err)
	}
	if err := reg.SetAudioRoute(protocol.AudioRouteESP32I2S); err != nil {
		t.Fatalf("expected esp32_i2s route to succeed: %v", err)
	}
	if err := reg.SetAudioRoute("bluetooth_fake"); err == nil {
		t.Fatalf("expected error for invalid audio route")
	}

	reg.UpsertDevice(protocol.DeviceHelloPayload{DeviceID: "esp32-main", Kind: "esp32"})
	time.Sleep(15 * time.Millisecond)
	expired := reg.SweepStale(5 * time.Millisecond)
	if len(expired) != 1 || expired[0] != "esp32-main" {
		t.Fatalf("expected esp32-main to expire, got %v", expired)
	}
}
