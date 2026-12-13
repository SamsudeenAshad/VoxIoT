package main

import (
	"context"
	"fmt"
	"log"
	"net/http"
	"os"
	"os/signal"
	"syscall"
	"time"

	"github.com/SamsudeenAshad/VoxIoT/backend/gateway/internal/config"
	"github.com/SamsudeenAshad/VoxIoT/backend/gateway/internal/hub"
	"github.com/SamsudeenAshad/VoxIoT/backend/gateway/internal/registry"
	"github.com/SamsudeenAshad/VoxIoT/backend/gateway/internal/server"
)

func main() {
	cfg := config.Load()
	reg := registry.New(cfg.DefaultAudioRoute)
	h := hub.New(reg)
	srv := server.New(cfg, reg, h)

	addr := fmt.Sprintf("%s:%d", cfg.Host, cfg.Port)
	httpSrv := &http.Server{
		Addr:              addr,
		Handler:           srv.Handler(),
		ReadHeaderTimeout: 10 * time.Second,
	}

	stopSweep := make(chan struct{})
	go func() {
		ticker := time.NewTicker(5 * time.Second)
		defer ticker.Stop()
		for {
			select {
			case <-ticker.C:
				if expired := reg.SweepStale(cfg.HeartbeatTimeout); len(expired) > 0 {
					log.Printf("[gateway] marked stale devices offline: %v", expired)
					h.BroadcastSnapshot()
				}
			case <-stopSweep:
				return
			}
		}
	}()

	go func() {
		log.Printf("[gateway] VoxIoT Edge Gateway listening on %s (route=%s)", addr, cfg.DefaultAudioRoute)
		if err := httpSrv.ListenAndServe(); err != nil && err != http.ErrServerClosed {
			log.Fatalf("[gateway] server error: %v", err)
		}
	}()

	sigCh := make(chan os.Signal, 1)
	signal.Notify(sigCh, syscall.SIGINT, syscall.SIGTERM)
	<-sigCh

	log.Printf("[gateway] shutting down...")
	close(stopSweep)
	ctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
	defer cancel()
	_ = httpSrv.Shutdown(ctx)
}
