package httpapi

import (
	"net/http"
	"net/http/httptest"
	"path/filepath"
	"strconv"
	"testing"
	"time"
)

func TestOperatorAuthGuard(t *testing.T) {
	srv := New(nil, Config{OperatorToken: "secret-operator-token-1234567890"})

	// Unauthenticated request rejected
	req := httptest.NewRequest(http.MethodGet, "/api/v1/auth/check", nil)
	rec := httptest.NewRecorder()
	srv.ServeHTTP(rec, req)
	if rec.Code != http.StatusUnauthorized {
		t.Fatalf("expected 401 without token, got %d", rec.Code)
	}

	// Wrong token rejected
	req = httptest.NewRequest(http.MethodGet, "/api/v1/auth/check", nil)
	req.Header.Set("Authorization", "Bearer wrong")
	rec = httptest.NewRecorder()
	srv.ServeHTTP(rec, req)
	if rec.Code != http.StatusUnauthorized {
		t.Fatalf("expected 401 with wrong token, got %d", rec.Code)
	}

	// Valid bearer token accepted
	req = httptest.NewRequest(http.MethodGet, "/api/v1/auth/check", nil)
	req.Header.Set("Authorization", "Bearer secret-operator-token-1234567890")
	rec = httptest.NewRecorder()
	srv.ServeHTTP(rec, req)
	if rec.Code != http.StatusOK {
		t.Fatalf("expected 200 with valid token, got %d", rec.Code)
	}

	// No public operational overview endpoint exposed
	req = httptest.NewRequest(http.MethodGet, "/api/v1/public/overview", nil)
	rec = httptest.NewRecorder()
	srv.ServeHTTP(rec, req)
	if rec.Code != http.StatusNotFound {
		t.Fatalf("expected 404 for removed public overview, got %d", rec.Code)
	}
}

func TestSecurityHelpers(t *testing.T) {
	base := t.TempDir()
	if _, err := safePathWithin(base, filepath.Join(base, "proj_1", "file.zip")); err != nil {
		t.Fatalf("expected valid child path, got %v", err)
	}
	if _, err := safePathWithin(base, filepath.Join(base, "..", "etc", "passwd")); err == nil {
		t.Fatalf("expected traversal rejection")
	}

	if isSafeInlineMediaType("text/html") || isSafeInlineMediaType("image/svg+xml") {
		t.Fatalf("html and svg must never be served inline")
	}
	if !isSafeInlineMediaType("image/png") || !isSafeInlineMediaType("video/mp4") {
		t.Fatalf("png and mp4 should allow safe inline preview")
	}

	if isSafeExternalURL("javascript:alert(1)") || isSafeExternalURL("http://evil.example/a.zip") {
		t.Fatalf("unsafe external URLs must be rejected")
	}
	if !isSafeExternalURL("https://downloads.example.com/game.zip") {
		t.Fatalf("https external URL should be allowed")
	}

	srv := New(nil, Config{OperatorToken: "secret-operator-token-1234567890"})
	exp := time.Now().UTC().Add(5 * time.Minute).Unix()
	sig := srv.signArtifactToken("art_123", exp, true)
	if !srv.validArtifactSignature("art_123", strconv.FormatInt(exp, 10), sig, true) {
		t.Fatalf("expected valid artifact signature")
	}
	if srv.validArtifactSignature("art_other", strconv.FormatInt(exp, 10), sig, true) {
		t.Fatalf("signature must be scoped to exact artifact id")
	}
	if srv.validArtifactSignature("art_123", strconv.FormatInt(time.Now().UTC().Add(-time.Minute).Unix(), 10), sig, true) {
		t.Fatalf("expired artifact signature must fail")
	}
}
