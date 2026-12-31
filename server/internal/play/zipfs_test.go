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
		"index.html":        "<!doctype html><canvas id='canvas'></canvas>",
		"game.wasm":         "\x00asm\x01\x00\x00\x00",
		"game.js":           "console.log('engine');",
		"assets/hero.glb":   "glTF",
		"shaders/main.wgsl": "@vertex fn main() {}",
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
	csp := rec.Header().Get("Content-Security-Policy")
	if !strings.Contains(csp, "wasm-unsafe-eval") || !strings.Contains(csp, "sandbox allow-scripts allow-pointer-lock") || strings.Contains(csp, "allow-same-origin") {
		t.Fatalf("expected opaque-origin wasm CSP sandbox, got: %s", csp)
	}
	if rec.Header().Get("Access-Control-Allow-Origin") != "*" {
		t.Fatalf("expected ACAO * for opaque-origin asset fetches, got: %s", rec.Header().Get("Access-Control-Allow-Origin"))
	}
	if rec.Header().Get("Content-Length") == "" {
		t.Fatalf("expected Content-Length header")
	}

	// HEAD request returns headers without body
	headRec := httptest.NewRecorder()
	ServeZipFile(headRec, httptest.NewRequest(http.MethodHead, "/play/tok/game.wasm", nil), zipPath, "game.wasm")
	if headRec.Code != http.StatusOK || headRec.Body.Len() != 0 || headRec.Header().Get("Content-Type") != "application/wasm" {
		t.Fatalf("HEAD failed: code=%d len=%d ct=%s", headRec.Code, headRec.Body.Len(), headRec.Header().Get("Content-Type"))
	}

	// WASM MIME type
	rec = httptest.NewRecorder()
	ServeZipFile(rec, httptest.NewRequest(http.MethodGet, "/play/tok/game.wasm", nil), zipPath, "game.wasm")
	if rec.Code != http.StatusOK || rec.Header().Get("Content-Type") != "application/wasm" {
		t.Fatalf("wasm serving failed: code=%d ct=%s", rec.Code, rec.Header().Get("Content-Type"))
	}

	// GLB & WGSL MIME types (Smitharness Engine Web assets)
	rec = httptest.NewRecorder()
	ServeZipFile(rec, httptest.NewRequest(http.MethodGet, "/play/tok/assets/hero.glb", nil), zipPath, "assets/hero.glb")
	if rec.Code != http.StatusOK || rec.Header().Get("Content-Type") != "model/gltf-binary" {
		t.Fatalf("glb serving failed: code=%d ct=%s", rec.Code, rec.Header().Get("Content-Type"))
	}
	rec = httptest.NewRecorder()
	ServeZipFile(rec, httptest.NewRequest(http.MethodGet, "/play/tok/shaders/main.wgsl", nil), zipPath, "shaders/main.wgsl")
	if rec.Code != http.StatusOK || !strings.Contains(rec.Header().Get("Content-Type"), "text/wgsl") {
		t.Fatalf("wgsl serving failed: code=%d ct=%s", rec.Code, rec.Header().Get("Content-Type"))
	}

	// Traversal blocked
	rec = httptest.NewRecorder()
	ServeZipFile(rec, httptest.NewRequest(http.MethodGet, "/play/tok/../../etc/passwd", nil), zipPath, "../../etc/passwd")
	if rec.Code != http.StatusNotFound && rec.Code != http.StatusBadRequest {
		t.Fatalf("expected traversal rejection, got %d", rec.Code)
	}
}
