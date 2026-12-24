package play

import (
	"archive/zip"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestServeZipFile(t *testing.T) {
	dir := t.TempDir()
	zipPath := filepath.Join(dir, "web-build.zip")
	f, err := os.Create(zipPath)
	if err != nil {
		t.Fatal(err)
	}
	zw := zip.NewWriter(f)
	entries := map[string]string{
		"index.html": "<!doctype html><canvas id='canvas'></canvas>",
		"game.wasm":  "\x00asm\x01\x00\x00\x00",
		"game.js":    "console.log('godot');",
	}
	for name, content := range entries {
		w, err := zw.Create(name)
		if err != nil {
			t.Fatal(err)
		}
		if _, err := w.Write([]byte(content)); err != nil {
			t.Fatal(err)
		}
	}
	if err := zw.Close(); err != nil {
		t.Fatal(err)
	}
	_ = f.Close()

	// Root defaults to index.html with CSP sandbox
	rec := httptest.NewRecorder()
	ServeZipFile(rec, httptest.NewRequest(http.MethodGet, "/play/tok/", nil), zipPath, "")
	if rec.Code != http.StatusOK {
		t.Fatalf("expected 200, got %d", rec.Code)
	}
	if !strings.Contains(rec.Header().Get("Content-Type"), "text/html") {
		t.Fatalf("unexpected content type: %s", rec.Header().Get("Content-Type"))
	}
	if !strings.Contains(rec.Header().Get("Content-Security-Policy"), "wasm-unsafe-eval") {
		t.Fatalf("expected wasm CSP, got: %s", rec.Header().Get("Content-Security-Policy"))
	}

	// WASM MIME type
	rec = httptest.NewRecorder()
	ServeZipFile(rec, httptest.NewRequest(http.MethodGet, "/play/tok/game.wasm", nil), zipPath, "game.wasm")
	if rec.Code != http.StatusOK || rec.Header().Get("Content-Type") != "application/wasm" {
		t.Fatalf("wasm serving failed: code=%d ct=%s", rec.Code, rec.Header().Get("Content-Type"))
	}

	// Traversal blocked
	rec = httptest.NewRecorder()
	ServeZipFile(rec, httptest.NewRequest(http.MethodGet, "/play/tok/../../etc/passwd", nil), zipPath, "../../etc/passwd")
	if rec.Code != http.StatusNotFound && rec.Code != http.StatusBadRequest {
		t.Fatalf("expected traversal rejection, got %d", rec.Code)
	}
}
