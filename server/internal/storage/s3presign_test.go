package storage

import (
	"context"
	"io"
	"net/http"
	"net/http/httptest"
	"net/url"
	"strings"
	"sync"
	"testing"
	"time"
)

func TestSigV4PresignDeterminismAndQueryFormat(t *testing.T) {
	p, err := NewS3Presigner(S3Config{
		Endpoint:        "https://r2.example.com",
		PublicEndpoint:  "https://downloads.example.com",
		Region:          "auto",
		Bucket:          "smitharness-builds",
		AccessKeyID:     "AKIAEXAMPLE123",
		SecretAccessKey: "secret-key-xyz-987",
	})
	if err != nil {
		t.Fatal(err)
	}
	fixed := time.Date(2026, 12, 30, 12, 0, 0, 0, time.UTC)
	p.nowFn = func() time.Time { return fixed }

	put1, err := p.PresignPutObject("proj_1/run_1/game-win64.zip", 15*time.Minute)
	if err != nil {
		t.Fatal(err)
	}
	put2, err := p.PresignPutObject("proj_1/run_1/game-win64.zip", 15*time.Minute)
	if err != nil {
		t.Fatal(err)
	}
	if put1 != put2 {
		t.Fatalf("expected deterministic SigV4 signature, got:\n%s\nvs\n%s", put1, put2)
	}
	u, err := url.Parse(put1)
	if err != nil {
		t.Fatal(err)
	}
	if u.Host != "r2.example.com" || u.Path != "/smitharness-builds/proj_1/run_1/game-win64.zip" {
		t.Fatalf("unexpected put URL host/path: %s", put1)
	}
	if u.Query().Get("X-Amz-Algorithm") != "AWS4-HMAC-SHA256" || len(u.Query().Get("X-Amz-Signature")) != 64 {
		t.Fatalf("invalid SigV4 query parameters: %s", put1)
	}

	getURL, err := p.PresignGetObject("proj_1/run_1/game-win64.zip", "game-win64.zip", false, 15*time.Minute)
	if err != nil {
		t.Fatal(err)
	}
	if !strings.HasPrefix(getURL, "https://downloads.example.com/smitharness-builds/") {
		t.Fatalf("expected public endpoint for GET URL, got %s", getURL)
	}
	if !strings.Contains(getURL, "response-content-disposition=") {
		t.Fatalf("expected content-disposition parameter in GET URL: %s", getURL)
	}
}

func TestMultipartLifecycleAgainstMockS3(t *testing.T) {
	var mu sync.Mutex
	uploadedParts := make(map[string]string)
	completed := false
	aborted := false

	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		mu.Lock()
		defer mu.Unlock()
		if r.Method == http.MethodPost && r.URL.Query().Has("uploads") {
			if !strings.HasPrefix(r.Header.Get("Authorization"), "AWS4-HMAC-SHA256 ") {
				http.Error(w, "missing sigv4", http.StatusForbidden)
				return
			}
			w.WriteHeader(http.StatusOK)
			_, _ = io.WriteString(w, `<InitiateMultipartUploadResult><UploadId>up_test_123</UploadId></InitiateMultipartUploadResult>`)
			return
		}
		if r.Method == http.MethodPut && r.URL.Query().Get("uploadId") == "up_test_123" {
			if r.URL.Query().Get("X-Amz-Signature") == "" {
				http.Error(w, "missing presign", http.StatusForbidden)
				return
			}
			data, _ := io.ReadAll(r.Body)
			uploadedParts[r.URL.Query().Get("partNumber")] = string(data)
			w.Header().Set("ETag", `"etag-`+r.URL.Query().Get("partNumber")+`"`)
			w.WriteHeader(http.StatusOK)
			return
		}
		if r.Method == http.MethodPost && r.URL.Query().Get("uploadId") == "up_test_123" {
			body, _ := io.ReadAll(r.Body)
			if !strings.Contains(string(body), "<CompleteMultipartUpload>") {
				http.Error(w, "invalid xml", http.StatusBadRequest)
				return
			}
			completed = true
			w.WriteHeader(http.StatusOK)
			_, _ = io.WriteString(w, `<CompleteMultipartUploadResult/>`)
			return
		}
		if r.Method == http.MethodDelete && r.URL.Query().Get("uploadId") == "up_abort_456" {
			aborted = true
			w.WriteHeader(http.StatusNoContent)
			return
		}
		http.NotFound(w, r)
	}))
	defer srv.Close()

	p, err := NewS3Presigner(S3Config{
		Endpoint:        srv.URL,
		Region:          "auto",
		Bucket:          "builds",
		AccessKeyID:     "key",
		SecretAccessKey: "secret",
	})
	if err != nil {
		t.Fatal(err)
	}

	ctx := context.Background()
	key := "proj_ue/run_1/unreal-win64.zip"
	upID, err := p.CreateMultipartUpload(ctx, key, "application/zip")
	if err != nil || upID != "up_test_123" {
		t.Fatalf("CreateMultipartUpload failed: id=%q err=%v", upID, err)
	}

	partURL, err := p.PresignUploadPart(key, upID, 1, 10*time.Minute)
	if err != nil {
		t.Fatal(err)
	}
	req, _ := http.NewRequest(http.MethodPut, partURL, strings.NewReader("chunk-bytes-1"))
	resp, err := http.DefaultClient.Do(req)
	if err != nil || resp.StatusCode != http.StatusOK {
		t.Fatalf("presigned part PUT failed: resp=%v err=%v", resp, err)
	}
	etag := resp.Header.Get("ETag")
	_ = resp.Body.Close()

	if err := p.CompleteMultipartUpload(ctx, key, upID, []CompletedPart{{PartNumber: 1, ETag: etag}}); err != nil {
		t.Fatalf("CompleteMultipartUpload failed: %v", err)
	}
	if err := p.AbortMultipartUpload(ctx, key, "up_abort_456"); err != nil {
		t.Fatalf("AbortMultipartUpload failed: %v", err)
	}

	mu.Lock()
	defer mu.Unlock()
	if !completed || !aborted || uploadedParts["1"] != "chunk-bytes-1" {
		t.Fatalf("unexpected mock s3 state: completed=%v aborted=%v parts=%v", completed, aborted, uploadedParts)
	}
}

func TestCompleteMultipartDetectsHTTP200XMLErrorAndInvalidParts(t *testing.T) {
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.WriteHeader(http.StatusOK)
		_, _ = io.WriteString(w, `<?xml version="1.0" encoding="UTF-8"?><Error><Code>InternalError</Code><Message>assembly failed</Message></Error>`)
	}))
	defer srv.Close()

	p, err := NewS3Presigner(S3Config{
		Endpoint:        srv.URL,
		Region:          "auto",
		Bucket:          "builds",
		AccessKeyID:     "key",
		SecretAccessKey: "secret",
	})
	if err != nil {
		t.Fatal(err)
	}
	ctx := context.Background()
	if err := p.CompleteMultipartUpload(ctx, "k", "u1", []CompletedPart{{PartNumber: 1, ETag: `"a"`}, {PartNumber: 1, ETag: `"b"`}}); err == nil {
		t.Fatalf("expected duplicate part error")
	}
	if err := p.CompleteMultipartUpload(ctx, "k", "u1", []CompletedPart{{PartNumber: 1, ETag: `""`}}); err == nil {
		t.Fatalf("expected empty etag error")
	}
	if err := p.CompleteMultipartUpload(ctx, "k", "u1", []CompletedPart{{PartNumber: 1, ETag: `"abc"`}}); err == nil || !strings.Contains(err.Error(), "InternalError") {
		t.Fatalf("expected XML <Error> detection on HTTP 200, got: %v", err)
	}
}
