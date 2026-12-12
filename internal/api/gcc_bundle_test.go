package api

import (
	"context"
	"encoding/json"
	"io"
	"net/http"
	"net/http/httptest"
	"os"
	"slices"
	"strings"
	"sync/atomic"
	"testing"

	"aonohako/internal/compile"
	"aonohako/internal/execute"
	"aonohako/internal/model"
	"aonohako/internal/platform"
)

const gccBundleTestManifest = "b241298ff39c2d8b9fa572062b5f4c21863f6ff7bbd2b6b61809c2e2748cc5f3"

func gccBundleCompilePayload(t *testing.T, lang string, manifest any, features, sourceURL string) []byte {
	t.Helper()
	source := map[string]any{"name": "Main.cpp", "data_b64": "aW50IG1haW4oKSB7IHJldHVybiAwOyB9Cg=="}
	if sourceURL != "" {
		delete(source, "data_b64")
		source["data_url"] = sourceURL
	}
	payload := map[string]any{"lang": lang, "sources": []any{source}, "gcc_bundle_manifest_sha256": manifest}
	if features != "" {
		payload["disallowed_cpu_features"] = json.RawMessage(features)
	}
	body, err := json.Marshal(payload)
	if err != nil {
		t.Fatalf("marshal GCC bundle request: %v", err)
	}
	return body
}

func TestCompileForwardsGCCBundleManifest(t *testing.T) {
	for _, lang := range []string{"C11", "CPP17", "c++"} {
		t.Run(lang, func(t *testing.T) {
			var calls atomic.Int64
			s := NewWithServices(configForTest(t), compileRunnerStub{run: func(_ context.Context, req *model.CompileRequest) model.CompileResponse {
				calls.Add(1)
				if req.GCCBundleManifestSHA256 != gccBundleTestManifest {
					t.Errorf("runner manifest = %q, want %q", req.GCCBundleManifestSHA256, gccBundleTestManifest)
				}
				return model.CompileResponse{Status: model.CompileStatusOK}
			}}, execute.New())
			server := httptest.NewServer(s.Handler())
			defer server.Close()

			status, body := postGoModulePolicyRequest(t, server.URL, gccBundleCompilePayload(t, lang, gccBundleTestManifest, "", ""))
			if status != http.StatusOK || calls.Load() != 1 || !strings.Contains(body, "event: result") {
				t.Fatalf("status = %d, runner calls = %d, body = %s", status, calls.Load(), body)
			}
		})
	}
}

func TestCompileRejectsGCCBundleManifestBeforeFetchOrAdmission(t *testing.T) {
	var fetches atomic.Int64
	assetServer := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		fetches.Add(1)
		_, _ = io.WriteString(w, "int main() { return 0; }\n")
	}))
	defer assetServer.Close()
	setPayloadURLHTTPClientForTest(t, assetServer.URL)

	for _, tc := range []struct {
		name, lang, features, code string
		manifest                   any
	}{
		{name: "short", lang: "CPP17", manifest: "b241298f", code: "invalid_gcc_bundle_manifest_sha256"},
		{name: "uppercase", lang: "CPP17", manifest: strings.ToUpper(gccBundleTestManifest), code: "invalid_gcc_bundle_manifest_sha256"},
		{name: "prefixed", lang: "CPP17", manifest: "sha256:" + gccBundleTestManifest, code: "invalid_gcc_bundle_manifest_sha256"},
		{name: "other language", lang: "PYTHON3", manifest: gccBundleTestManifest, code: "invalid_gcc_bundle_manifest_sha256"},
		{name: "assembly language", lang: "ASM", manifest: gccBundleTestManifest, code: "invalid_gcc_bundle_manifest_sha256"},
		{name: "with CPU restrictions", lang: "CPP17", manifest: gccBundleTestManifest, features: `["avx"]`, code: "invalid_gcc_bundle_manifest_sha256"},
		{name: "non-string", lang: "CPP17", manifest: 16, code: "invalid_json_type"},
	} {
		t.Run(tc.name, func(t *testing.T) {
			var calls atomic.Int64
			s := NewWithServices(configForTest(t), compileRunnerStub{run: func(_ context.Context, _ *model.CompileRequest) model.CompileResponse {
				calls.Add(1)
				return model.CompileResponse{Status: model.CompileStatusOK}
			}}, execute.New())
			server := httptest.NewServer(s.Handler())
			defer server.Close()

			status, body := postGoModulePolicyRequest(t, server.URL, gccBundleCompilePayload(t, tc.lang, tc.manifest, tc.features, "http://payload.example/Main.cpp"))
			var envelope map[string]string
			if err := json.Unmarshal([]byte(body), &envelope); err != nil {
				t.Fatalf("decode error response: %v; body = %s", err, body)
			}
			if status != http.StatusBadRequest || envelope["error"] != tc.code {
				t.Fatalf("status = %d, body = %s; want HTTP 400 %s", status, body, tc.code)
			}
			if calls.Load() != 0 || fetches.Load() != 0 {
				t.Fatalf("invalid request reached runner or source fetch: runner = %d, fetches = %d", calls.Load(), fetches.Load())
			}
			if active, pending := s.queue.Snapshot(); active != 0 || pending != 0 || s.streams.Load() != 0 {
				t.Fatalf("admission leaked: active = %d, pending = %d, streams = %d", active, pending, s.streams.Load())
			}
		})
	}
}

func TestCapabilitiesAdvertiseInstalledGCCBundleTwin(t *testing.T) {
	installed := compile.GCCBundleToolchain{
		ManifestSHA256:  gccBundleTestManifest,
		CompilerVersion: "16.2.0",
		BinutilsVersion: "2.42",
		SysrootSHA256:   "c17b1b2743a0fc1f8703a4d55464a2c92fce0e2c8b0ee311273c1e99cbefcf51",
	}
	for _, tc := range []struct {
		name      string
		transport platform.ExecutionTransport
		load      func() (compile.GCCBundleToolchain, error)
		want      bool
	}{
		{name: "installed", transport: platform.ExecutionTransportEmbedded, load: func() (compile.GCCBundleToolchain, error) { return installed, nil }, want: true},
		{name: "not installed", transport: platform.ExecutionTransportEmbedded, load: func() (compile.GCCBundleToolchain, error) { return compile.GCCBundleToolchain{}, os.ErrNotExist }},
		// A control plane's own filesystem says nothing about its workers.
		{name: "remote control plane", transport: platform.ExecutionTransportRemote, load: func() (compile.GCCBundleToolchain, error) { return installed, nil }},
	} {
		t.Run(tc.name, func(t *testing.T) {
			previous := loadGCCBundleToolchain
			loadGCCBundleToolchain = tc.load
			t.Cleanup(func() { loadGCCBundleToolchain = previous })
			server := newServerForTest(t)
			server.cfg.Execution.Platform.ExecutionTransport = tc.transport
			recorder := httptest.NewRecorder()
			server.capabilities(recorder, httptest.NewRequest(http.MethodGet, "/capabilities", nil))
			var contract struct {
				Capabilities []string `json:"capabilities"`
				GCCBundle    *struct {
					ManifestSHA256  string `json:"manifest_sha256"`
					CompilerVersion string `json:"compiler_version"`
					BinutilsVersion string `json:"binutils_version"`
					SysrootSHA256   string `json:"sysroot_sha256"`
				} `json:"gcc_bundle"`
			}
			if err := json.Unmarshal(recorder.Body.Bytes(), &contract); err != nil {
				t.Fatal(err)
			}
			advertised := slices.Contains(contract.Capabilities, compile.GCCBundleCapability)
			if advertised != tc.want || (contract.GCCBundle != nil) != tc.want {
				t.Fatalf("advertised = %v, want %v: %s", advertised, tc.want, recorder.Body.String())
			}
			if tc.want && (contract.GCCBundle.ManifestSHA256 != installed.ManifestSHA256 ||
				contract.GCCBundle.CompilerVersion != installed.CompilerVersion ||
				contract.GCCBundle.BinutilsVersion != installed.BinutilsVersion ||
				contract.GCCBundle.SysrootSHA256 != installed.SysrootSHA256) {
				t.Fatalf("gcc_bundle = %+v, want the installed record", *contract.GCCBundle)
			}
		})
	}
}
