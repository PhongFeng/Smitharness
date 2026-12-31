package storage

import (
	"bytes"
	"context"
	"crypto/hmac"
	"crypto/sha256"
	"encoding/hex"
	"encoding/xml"
	"errors"
	"fmt"
	"io"
	"net/http"
	"net/url"
	"sort"
	"strconv"
	"strings"
	"time"
)

const (
	DefaultPartSizeBytes = 64 << 20        // 64 MiB per multipart chunk
	MaxExternalBytes     = 10 << 30        // 10 GiB max single deliverable
	MaxMultipartParts    = 10000           // S3/R2 hard limit
	EmptyPayloadSHA256   = "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
)

// S3Config configures any S3-compatible object store (Cloudflare R2, MinIO, AWS S3)
// without pulling in heavy cloud SDKs on the 1.6 GiB control-plane VPS.
type S3Config struct {
	Endpoint        string
	PublicEndpoint  string
	Region          string
	Bucket          string
	AccessKeyID     string
	SecretAccessKey string
}

func (c S3Config) Enabled() bool {
	return strings.TrimSpace(c.Endpoint) != "" &&
		strings.TrimSpace(c.Bucket) != "" &&
		strings.TrimSpace(c.AccessKeyID) != "" &&
		strings.TrimSpace(c.SecretAccessKey) != ""
}

// CompletedPart identifies an uploaded multipart chunk for CompleteMultipartUpload.
type CompletedPart struct {
	PartNumber int    `json:"part_number"`
	ETag       string `json:"etag"`
}

// S3Presigner performs pure-stdlib AWS SigV4 presigning and multipart orchestration.
type S3Presigner struct {
	cfg            S3Config
	client         *http.Client
	completeClient *http.Client
	nowFn          func() time.Time
}

func NewS3Presigner(cfg S3Config) (*S3Presigner, error) {
	if !cfg.Enabled() {
		return nil, errors.New("incomplete S3 configuration")
	}
	if strings.TrimSpace(cfg.Region) == "" {
		cfg.Region = "auto"
	}
	cfg.Endpoint = strings.TrimRight(strings.TrimSpace(cfg.Endpoint), "/")
	cfg.PublicEndpoint = strings.TrimRight(strings.TrimSpace(cfg.PublicEndpoint), "/")
	if cfg.PublicEndpoint == "" {
		cfg.PublicEndpoint = cfg.Endpoint
	}
	return &S3Presigner{
		cfg:            cfg,
		client:         &http.Client{Timeout: 30 * time.Second},
		completeClient: &http.Client{Timeout: 3 * time.Minute},
		nowFn:          func() time.Time { return time.Now().UTC() },
	}, nil
}

func (p *S3Presigner) Bucket() string {
	return p.cfg.Bucket
}

// PresignPutObject creates a query-signed PUT URL for single-request direct upload.
func (p *S3Presigner) PresignPutObject(objectKey string, ttl time.Duration) (string, error) {
	return p.presignURL(http.MethodPut, p.cfg.Endpoint, objectKey, nil, ttl)
}

// PresignUploadPart creates a query-signed PUT URL for one multipart chunk.
func (p *S3Presigner) PresignUploadPart(objectKey, uploadID string, partNumber int, ttl time.Duration) (string, error) {
	if partNumber < 1 || partNumber > MaxMultipartParts {
		return "", fmt.Errorf("invalid part number %d", partNumber)
	}
	q := url.Values{}
	q.Set("partNumber", strconv.Itoa(partNumber))
	q.Set("uploadId", uploadID)
	return p.presignURL(http.MethodPut, p.cfg.Endpoint, objectKey, q, ttl)
}

// PresignGetObject creates a query-signed GET URL for direct download from object storage.
func (p *S3Presigner) PresignGetObject(objectKey, filename string, inline bool, ttl time.Duration) (string, error) {
	q := url.Values{}
	if filename != "" {
		disp := "attachment"
		if inline {
			disp = "inline"
		}
		q.Set("response-content-disposition", fmt.Sprintf(`%s; filename="%s"`, disp, sanitizeFilename(filename)))
	}
	return p.presignURL(http.MethodGet, p.cfg.PublicEndpoint, objectKey, q, ttl)
}

// CreateMultipartUpload initiates an S3/R2 multipart upload and returns the upload ID.
func (p *S3Presigner) CreateMultipartUpload(ctx context.Context, objectKey, contentType string) (string, error) {
	q := url.Values{}
	q.Set("uploads", "")
	req, err := p.newSignedRequest(ctx, http.MethodPost, objectKey, q, nil, contentType)
	if err != nil {
		return "", err
	}
	resp, err := p.client.Do(req)
	if err != nil {
		return "", fmt.Errorf("s3 create multipart upload: %w", err)
	}
	defer resp.Body.Close()
	body, _ := io.ReadAll(io.LimitReader(resp.Body, 1<<20))
	if resp.StatusCode < 200 || resp.StatusCode >= 300 {
		return "", fmt.Errorf("s3 create multipart upload failed (%d): %s", resp.StatusCode, strings.TrimSpace(string(body)))
	}
	var parsed struct {
		UploadId string `xml:"UploadId"`
	}
	if err := xml.Unmarshal(body, &parsed); err != nil || strings.TrimSpace(parsed.UploadId) == "" {
		return "", fmt.Errorf("s3 create multipart response missing UploadId: %s", strings.TrimSpace(string(body)))
	}
	return strings.TrimSpace(parsed.UploadId), nil
}

// CompleteMultipartUpload finalizes a multipart upload from ordered part ETags.
func (p *S3Presigner) CompleteMultipartUpload(ctx context.Context, objectKey, uploadID string, parts []CompletedPart) error {
	if len(parts) == 0 {
		return errors.New("at least one completed part is required")
	}
	sorted := append([]CompletedPart(nil), parts...)
	sort.Slice(sorted, func(i, j int) bool { return sorted[i].PartNumber < sorted[j].PartNumber })

	type xmlPart struct {
		PartNumber int    `xml:"PartNumber"`
		ETag       string `xml:"ETag"`
	}
	type xmlPayload struct {
		XMLName xml.Name  `xml:"CompleteMultipartUpload"`
		Parts   []xmlPart `xml:"Part"`
	}
	xp := xmlPayload{Parts: make([]xmlPart, 0, len(sorted))}
	seenParts := make(map[int]struct{}, len(sorted))
	for _, pt := range sorted {
		if pt.PartNumber < 1 || pt.PartNumber > MaxMultipartParts {
			return fmt.Errorf("invalid part number %d", pt.PartNumber)
		}
		if _, dup := seenParts[pt.PartNumber]; dup {
			return fmt.Errorf("duplicate part number %d", pt.PartNumber)
		}
		seenParts[pt.PartNumber] = struct{}{}
		rawETag := strings.Trim(strings.TrimSpace(pt.ETag), `"`)
		if rawETag == "" {
			return fmt.Errorf("empty etag for part %d", pt.PartNumber)
		}
		xp.Parts = append(xp.Parts, xmlPart{PartNumber: pt.PartNumber, ETag: `"` + rawETag + `"`})
	}
	payloadBytes, err := xml.Marshal(xp)
	if err != nil {
		return err
	}

	q := url.Values{}
	q.Set("uploadId", uploadID)
	req, err := p.newSignedRequest(ctx, http.MethodPost, objectKey, q, payloadBytes, "application/xml")
	if err != nil {
		return err
	}
	resp, err := p.completeClient.Do(req)
	if err != nil {
		return fmt.Errorf("s3 complete multipart upload: %w", err)
	}
	defer resp.Body.Close()
	body, _ := io.ReadAll(io.LimitReader(resp.Body, 1<<20))
	if resp.StatusCode < 200 || resp.StatusCode >= 300 {
		return fmt.Errorf("s3 complete multipart upload failed (%d): %s", resp.StatusCode, strings.TrimSpace(string(body)))
	}
	// Per S3 spec, CompleteMultipartUpload may return HTTP 200 with an XML <Error> body.
	var s3Err struct {
		XMLName xml.Name `xml:"Error"`
		Code    string   `xml:"Code"`
		Message string   `xml:"Message"`
	}
	if err := xml.Unmarshal(body, &s3Err); err == nil && s3Err.XMLName.Local == "Error" {
		return fmt.Errorf("s3 complete multipart upload error (%s): %s", s3Err.Code, s3Err.Message)
	}
	return nil
}

// AbortMultipartUpload cancels an unfinished multipart upload so no orphan chunks remain billed.
func (p *S3Presigner) AbortMultipartUpload(ctx context.Context, objectKey, uploadID string) error {
	q := url.Values{}
	q.Set("uploadId", uploadID)
	req, err := p.newSignedRequest(ctx, http.MethodDelete, objectKey, q, nil, "")
	if err != nil {
		return err
	}
	resp, err := p.client.Do(req)
	if err != nil {
		return fmt.Errorf("s3 abort multipart upload: %w", err)
	}
	defer resp.Body.Close()
	if resp.StatusCode < 200 || resp.StatusCode >= 300 {
		body, _ := io.ReadAll(io.LimitReader(resp.Body, 64<<10))
		return fmt.Errorf("s3 abort multipart failed (%d): %s", resp.StatusCode, strings.TrimSpace(string(body)))
	}
	_, _ = io.Copy(io.Discard, io.LimitReader(resp.Body, 4<<10))
	return nil
}

func (p *S3Presigner) presignURL(method, baseEndpoint, objectKey string, extraQuery url.Values, ttl time.Duration) (string, error) {
	if ttl <= 0 {
		ttl = 15 * time.Minute
	}
	if ttl < time.Second {
		ttl = time.Second
	}
	if ttl > 7*24*time.Hour {
		ttl = 7 * 24 * time.Hour
	}
	u, err := url.Parse(baseEndpoint)
	if err != nil {
		return "", fmt.Errorf("parse s3 endpoint: %w", err)
	}
	host := strings.ToLower(u.Host)
	canonURI := buildCanonicalURI(u.Path, p.cfg.Bucket, objectKey)
	now := p.nowFn().UTC()
	amzDate := now.Format("20060102T150405Z")
	dateStamp := now.Format("20060102")
	scope := fmt.Sprintf("%s/%s/s3/aws4_request", dateStamp, p.cfg.Region)

	q := url.Values{}
	for k, vals := range extraQuery {
		for _, v := range vals {
			q.Add(k, v)
		}
	}
	q.Set("X-Amz-Algorithm", "AWS4-HMAC-SHA256")
	q.Set("X-Amz-Credential", p.cfg.AccessKeyID+"/"+scope)
	q.Set("X-Amz-Date", amzDate)
	q.Set("X-Amz-Expires", strconv.Itoa(int(ttl.Seconds())))
	q.Set("X-Amz-SignedHeaders", "host")

	canonQuery := canonicalQueryString(q)
	canonHeaders := fmt.Sprintf("host:%s\n", host)
	canonReq := strings.Join([]string{
		method,
		canonURI,
		canonQuery,
		canonHeaders,
		"host",
		"UNSIGNED-PAYLOAD",
	}, "\n")

	sig := p.signString(dateStamp, amzDate, scope, canonReq)
	return fmt.Sprintf("%s://%s%s?%s&X-Amz-Signature=%s", u.Scheme, host, canonURI, canonQuery, sig), nil
}

func (p *S3Presigner) newSignedRequest(
	ctx context.Context,
	method, objectKey string,
	query url.Values,
	payload []byte,
	contentType string,
) (*http.Request, error) {
	u, err := url.Parse(p.cfg.Endpoint)
	if err != nil {
		return nil, fmt.Errorf("parse s3 endpoint: %w", err)
	}
	host := strings.ToLower(u.Host)
	canonURI := buildCanonicalURI(u.Path, p.cfg.Bucket, objectKey)
	canonQuery := canonicalQueryString(query)
	fullURL := fmt.Sprintf("%s://%s%s", u.Scheme, host, canonURI)
	if canonQuery != "" {
		fullURL += "?" + canonQuery
	}

	var bodyReader io.Reader
	payloadHash := EmptyPayloadSHA256
	if len(payload) > 0 {
		bodyReader = bytes.NewReader(payload)
		sum := sha256.Sum256(payload)
		payloadHash = hex.EncodeToString(sum[:])
	}

	req, err := http.NewRequestWithContext(ctx, method, fullURL, bodyReader)
	if err != nil {
		return nil, err
	}
	now := p.nowFn().UTC()
	amzDate := now.Format("20060102T150405Z")
	dateStamp := now.Format("20060102")
	scope := fmt.Sprintf("%s/%s/s3/aws4_request", dateStamp, p.cfg.Region)

	req.Header.Set("Host", host)
	req.Header.Set("X-Amz-Date", amzDate)
	req.Header.Set("X-Amz-Content-Sha256", payloadHash)
	if contentType != "" {
		req.Header.Set("Content-Type", contentType)
	}

	signedHeaders := "host;x-amz-content-sha256;x-amz-date"
	canonHeaders := fmt.Sprintf("host:%s\nx-amz-content-sha256:%s\nx-amz-date:%s\n", host, payloadHash, amzDate)
	canonReq := strings.Join([]string{
		method,
		canonURI,
		canonQuery,
		canonHeaders,
		signedHeaders,
		payloadHash,
	}, "\n")

	sig := p.signString(dateStamp, amzDate, scope, canonReq)
	authHeader := fmt.Sprintf(
		"AWS4-HMAC-SHA256 Credential=%s/%s, SignedHeaders=%s, Signature=%s",
		p.cfg.AccessKeyID, scope, signedHeaders, sig,
	)
	req.Header.Set("Authorization", authHeader)
	return req, nil
}

func (p *S3Presigner) signString(dateStamp, amzDate, scope, canonicalRequest string) string {
	hash := sha256.Sum256([]byte(canonicalRequest))
	stringToSign := strings.Join([]string{
		"AWS4-HMAC-SHA256",
		amzDate,
		scope,
		hex.EncodeToString(hash[:]),
	}, "\n")
	kDate := hmacSHA256([]byte("AWS4"+p.cfg.SecretAccessKey), dateStamp)
	kRegion := hmacSHA256(kDate, p.cfg.Region)
	kService := hmacSHA256(kRegion, "s3")
	kSigning := hmacSHA256(kService, "aws4_request")
	return hex.EncodeToString(hmacSHA256(kSigning, stringToSign))
}

func hmacSHA256(key []byte, data string) []byte {
	mac := hmac.New(sha256.New, key)
	_, _ = mac.Write([]byte(data))
	return mac.Sum(nil)
}

func buildCanonicalURI(basePath, bucket, objectKey string) string {
	parts := make([]string, 0, 8)
	for _, seg := range strings.Split(strings.Trim(basePath, "/"), "/") {
		if seg != "" {
			parts = append(parts, awsPercentEncode(seg))
		}
	}
	parts = append(parts, awsPercentEncode(strings.Trim(bucket, "/")))
	for _, seg := range strings.Split(strings.TrimLeft(objectKey, "/"), "/") {
		if seg != "" {
			parts = append(parts, awsPercentEncode(seg))
		}
	}
	return "/" + strings.Join(parts, "/")
}

func canonicalQueryString(q url.Values) string {
	if len(q) == 0 {
		return ""
	}
	type pair struct {
		k string
		v string
	}
	pairs := make([]pair, 0, len(q))
	for k, vals := range q {
		ek := awsPercentEncode(k)
		if len(vals) == 0 {
			pairs = append(pairs, pair{k: ek, v: ""})
			continue
		}
		for _, v := range vals {
			pairs = append(pairs, pair{k: ek, v: awsPercentEncode(v)})
		}
	}
	sort.Slice(pairs, func(i, j int) bool {
		if pairs[i].k == pairs[j].k {
			return pairs[i].v < pairs[j].v
		}
		return pairs[i].k < pairs[j].k
	})
	parts := make([]string, 0, len(pairs))
	for _, pr := range pairs {
		parts = append(parts, pr.k+"="+pr.v)
	}
	return strings.Join(parts, "&")
}

func awsPercentEncode(s string) string {
	var b strings.Builder
	for i := 0; i < len(s); i++ {
		c := s[i]
		if (c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z') || (c >= '0' && c <= '9') || c == '-' || c == '_' || c == '.' || c == '~' {
			b.WriteByte(c)
		} else {
			fmt.Fprintf(&b, "%%%02X", c)
		}
	}
	return b.String()
}

func sanitizeFilename(name string) string {
	name = strings.ReplaceAll(name, `"`, "")
	name = strings.ReplaceAll(name, `\`, "")
	name = strings.ReplaceAll(name, ";", "")
	name = strings.ReplaceAll(name, "\r", "")
	name = strings.ReplaceAll(name, "\n", "")
	return strings.TrimSpace(name)
}
