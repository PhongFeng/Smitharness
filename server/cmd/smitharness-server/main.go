package main

import (
	"context"
	"errors"
	"log"
	"net/http"
	"os"
	"os/signal"
	"strings"
	"syscall"
	"time"

	"github.com/PhongFeng/Smitharness/server/internal/httpapi"
	"github.com/PhongFeng/Smitharness/server/internal/store"
)

func main() {
	listen := envOr("SMITHARNESS_LISTEN", "127.0.0.1:8765")
	dbURL := strings.TrimSpace(os.Getenv("SMITHARNESS_DATABASE_URL"))
	opToken := strings.TrimSpace(os.Getenv("SMITHARNESS_OPERATOR_TOKEN"))
	artDir := envOr("SMITHARNESS_ARTIFACTS", "/var/lib/smitharness/artifacts")
	playOrigin := envOr("SMITHARNESS_PLAY_ORIGIN", "https://smitharness.agentrib.com")

	if dbURL == "" {
		log.Fatal("SMITHARNESS_DATABASE_URL is required")
	}
	if len(opToken) < 24 {
		log.Fatal("SMITHARNESS_OPERATOR_TOKEN must be at least 24 characters")
	}
	if err := os.MkdirAll(artDir, 0o700); err != nil {
		log.Fatalf("create artifact dir: %v", err)
	}

	ctx, stop := signal.NotifyContext(context.Background(), syscall.SIGINT, syscall.SIGTERM)
	defer stop()

	st, err := store.Open(ctx, dbURL)
	if err != nil {
		log.Fatalf("open store: %v", err)
	}
	defer st.Close()

	// Background lease reaper every 30s
	go func() {
		ticker := time.NewTicker(30 * time.Second)
		defer ticker.Stop()
		for {
			select {
			case <-ctx.Done():
				return
			case <-ticker.C:
				_ = st.ReapExpiredLeases(ctx)
			}
		}
	}()

	api := httpapi.New(st, httpapi.Config{
		OperatorToken: opToken,
		ArtifactDir:   artDir,
		PlayOrigin:    playOrigin,
	})

	srv := &http.Server{
		Addr:              listen,
		Handler:           api,
		ReadHeaderTimeout: 15 * time.Second,
	}

	go func() {
		<-ctx.Done()
		shutCtx, cancel := context.WithTimeout(context.Background(), 10*time.Second)
		defer cancel()
		_ = srv.Shutdown(shutCtx)
	}()

	log.Printf("smitharness-server v2 listening on %s", listen)
	if err := srv.ListenAndServe(); err != nil && !errors.Is(err, http.ErrServerClosed) {
		log.Fatalf("server error: %v", err)
	}
}

func envOr(k, fallback string) string {
	if v := strings.TrimSpace(os.Getenv(k)); v != "" {
		return v
	}
	return fallback
}
