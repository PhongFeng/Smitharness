package play

import (
	"archive/zip"
	"fmt"
	"io"
	"mime"
	"net/http"
	"path"
	"path/filepath"
	"strconv"
	"strings"
)

// ServeZipFile streams an entry from a Web build ZIP archive with strict path and opaque-origin CSP sandboxing.
func ServeZipFile(w http.ResponseWriter, r *http.Request, zipPath, requestedPath string) {
	clean := strings.TrimPrefix(path.Clean("/"+requestedPath), "/")
	if clean == "" || clean == "." {
		clean = "index.html"
	}
	if strings.Contains(clean, "..") {
		http.Error(w, "invalid path", http.StatusBadRequest)
		return
	}

	zr, err := zip.OpenReader(zipPath)
	if err != nil {
		http.Error(w, "build archive unavailable", http.StatusNotFound)
		return
	}
	defer zr.Close()

	var target *zip.File
	for _, f := range zr.File {
		name := strings.TrimPrefix(path.Clean("/"+strings.ReplaceAll(f.Name, "\\", "/")), "/")
		if name == clean && !f.FileInfo().IsDir() {
			target = f
			break
		}
	}
	if target == nil {
		http.NotFound(w, r)
		return
	}

	ct := contentTypeFor(clean)
	w.Header().Set("Content-Type", ct)
	w.Header().Set("Content-Length", strconv.FormatUint(target.UncompressedSize64, 10))
	w.Header().Set("ETag", fmt.Sprintf(`"%08x-%x"`, target.CRC32, target.UncompressedSize64))
	w.Header().Set("X-Content-Type-Options", "nosniff")
	w.Header().Set("Referrer-Policy", "no-referrer")
	w.Header().Set("Cache-Control", "private, max-age=300")
	// Capability-URL scoped CORS lets the opaque-origin sandboxed HTML fetch its own JS/WASM/GLB/audio assets.
	w.Header().Set("Access-Control-Allow-Origin", "*")
	w.Header().Set("Cross-Origin-Resource-Policy", "cross-origin")
	// Enforce an opaque sandbox origin (no allow-same-origin) so untrusted WebGL builds can never read
	// console localStorage operator tokens or issue credentialed API requests even when hosted on the same domain.
	w.Header().Set("Content-Security-Policy",
		"sandbox allow-scripts allow-pointer-lock allow-downloads; "+
			"default-src * blob: data:; "+
			"script-src * 'unsafe-inline' 'unsafe-eval' 'wasm-unsafe-eval' blob:; "+
			"style-src * 'unsafe-inline'; "+
			"img-src * blob: data:; "+
			"media-src * blob: data:; "+
			"connect-src * blob: data:; "+
			"worker-src * blob:; "+
			"object-src 'none'; base-uri 'self'")

	if r.Method == http.MethodHead {
		w.WriteHeader(http.StatusOK)
		return
	}

	rc, err := target.Open()
	if err != nil {
		http.Error(w, "failed to read archive entry", http.StatusInternalServerError)
		return
	}
	defer rc.Close()

	w.WriteHeader(http.StatusOK)
	_, _ = io.Copy(w, rc)
}

func contentTypeFor(name string) string {
	switch strings.ToLower(filepath.Ext(name)) {
	case ".html":
		return "text/html; charset=utf-8"
	case ".js", ".mjs":
		return "text/javascript; charset=utf-8"
	case ".wasm":
		return "application/wasm"
	case ".pck":
		return "application/octet-stream"
	case ".css":
		return "text/css; charset=utf-8"
	case ".svg":
		return "image/svg+xml"
	case ".png":
		return "image/png"
	case ".webp":
		return "image/webp"
	case ".ogg":
		return "audio/ogg"
	case ".wav":
		return "audio/wav"
	case ".glb":
		return "model/gltf-binary"
	case ".gltf":
		return "model/gltf+json"
	case ".ktx2":
		return "image/ktx2"
	case ".wgsl":
		return "text/wgsl; charset=utf-8"
	case ".mp3":
		return "audio/mpeg"
	case ".woff2":
		return "font/woff2"
	case ".json":
		return "application/json; charset=utf-8"
	default:
		if mt := mime.TypeByExtension(filepath.Ext(name)); mt != "" {
			return mt
		}
		return "application/octet-stream"
	}
}
