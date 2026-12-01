package api

import (
	"bytes"
	"context"
	"encoding/hex"
	"io"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync/atomic"
	"testing"

	"aonohako/internal/config"
	"aonohako/internal/execute"
	"aonohako/internal/model"
	"aonohako/internal/platform"
)

func TestExecutionStaysOnEnrolledWorker(t *testing.T) {
	cfg := configForTest(t)
	cfg.InboundAuth = config.InboundAuthConfig{Mode: config.InboundAuthBearer, BearerToken: "worker-token"}
	var calls atomic.Int32
	runner := executeRunnerStub{run: func(context.Context, *model.RunRequest, execute.Hooks) model.RunResponse {
		calls.Add(1)
		return model.RunResponse{Status: model.RunStatusAccepted}
	}}

	request := func(server *httptest.Server, method, path, id string) (*http.Response, string) {
		t.Helper()
		var body io.Reader
		if method == http.MethodPost {
			body = bytes.NewReader(executePayload(t))
		}
		req, err := http.NewRequest(method, server.URL+path, body)
		if err != nil {
			t.Fatal(err)
		}
		req.Header.Set("Authorization", "Bearer worker-token")
		req.Header.Set("Content-Type", "application/json")
		if id != "" {
			req.Header.Set(model.WorkerInstanceHeader, id)
		}
		resp, err := server.Client().Do(req)
		if err != nil {
			t.Fatal(err)
		}
		defer resp.Body.Close()
		data, err := io.ReadAll(resp.Body)
		if err != nil {
			t.Fatal(err)
		}
		return resp, string(data)
	}

	original := httptest.NewServer(NewWithServices(cfg, nil, runner).Handler())
	defer original.Close()
	replacement := httptest.NewServer(NewWithServices(cfg, nil, runner).Handler())
	defer replacement.Close()
	discover := func(server *httptest.Server) string {
		t.Helper()
		resp, body := request(server, http.MethodGet, model.WorkerInstancePath, "")
		id := resp.Header.Get(model.WorkerInstanceHeader)
		b, err := hex.DecodeString(id)
		if resp.StatusCode != http.StatusNoContent || body != "" || resp.Header.Get("Cache-Control") != "no-store" ||
			err != nil || len(b) != 16 || id != strings.ToLower(id) {
			t.Fatalf("discovery status %d, headers %v, body %q", resp.StatusCode, resp.Header, body)
		}
		return id
	}
	first, second := discover(original), discover(replacement)
	if discover(original) != first || first == second {
		t.Fatal("different server instances must have distinct, stable identities")
	}
	for _, check := range []struct {
		server *httptest.Server
		id     string
		wantID string
		code   int
		calls  int32
	}{
		{original, "", "", http.StatusOK, 1},
		{original, first, first, http.StatusOK, 2},
		{replacement, first, second, http.StatusPreconditionFailed, 2},
		{replacement, second, second, http.StatusOK, 3},
	} {
		resp, body := request(check.server, http.MethodPost, "/execute", check.id)
		if resp.StatusCode != check.code || resp.Header.Get(model.WorkerInstanceHeader) != check.wantID || calls.Load() != check.calls {
			t.Fatalf("status %d headers %v calls %d", resp.StatusCode, resp.Header, calls.Load())
		}
		if check.code == http.StatusOK && !strings.Contains(body, "event: result") ||
			check.code == http.StatusPreconditionFailed && !strings.Contains(body, "worker_instance_changed") {
			t.Fatalf("unexpected response %q", body)
		}
	}
}

func TestWorkerInstancePreconditions(t *testing.T) {
	cfg := configForTest(t)
	cfg.InboundAuth = config.InboundAuthConfig{Mode: config.InboundAuthBearer, BearerToken: "worker-token"}
	api := NewWithServices(cfg, nil, nil).Handler()
	otherID := strings.Repeat("a", 32)
	for _, tc := range []struct {
		name   string
		token  string
		values []string
		code   int
	}{
		{"missing authorization", "", []string{otherID}, http.StatusUnauthorized},
		{"empty", "worker-token", []string{""}, http.StatusBadRequest},
		{"noncanonical", "worker-token", []string{strings.ToUpper(otherID)}, http.StatusBadRequest},
		{"repeated", "worker-token", []string{otherID, otherID}, http.StatusBadRequest},
		{"comma joined", "worker-token", []string{otherID + "," + otherID}, http.StatusBadRequest},
		{"replacement", "worker-token", []string{otherID}, http.StatusPreconditionFailed},
	} {
		t.Run(tc.name, func(t *testing.T) {
			body := &readCountingBody{}
			req := httptest.NewRequest(http.MethodPost, "/execute", body)
			req.Header.Set("Authorization", "Bearer "+tc.token)
			req.Header[model.WorkerInstanceHeader] = tc.values
			w := httptest.NewRecorder()
			api.ServeHTTP(w, req)
			if w.Code != tc.code || body.reads != 0 {
				t.Fatalf("status %d with %d body reads; want %d before execute admission", w.Code, body.reads, tc.code)
			}
			if tc.code != http.StatusPreconditionFailed && w.Header().Get(model.WorkerInstanceHeader) != "" {
				t.Fatal("invalid request returned a worker instance")
			}
		})
	}

	for _, transport := range []platform.ExecutionTransport{platform.ExecutionTransportEmbedded, platform.ExecutionTransportRemote} {
		for _, authenticated := range []bool{true, false} {
			c := cfg
			c.Execution.Platform.ExecutionTransport = transport
			if !authenticated {
				c.InboundAuth.Mode = config.InboundAuthNone
			}
			s := NewWithServices(c, nil, nil).Handler()
			req := httptest.NewRequest(http.MethodGet, model.WorkerInstancePath, nil)
			w := httptest.NewRecorder()
			s.ServeHTTP(w, req)
			if transport == platform.ExecutionTransportEmbedded && authenticated {
				if w.Code != http.StatusUnauthorized || w.Header().Get(model.WorkerInstanceHeader) != "" {
					t.Fatalf("unauthenticated discovery status %d headers %v", w.Code, w.Header())
				}
				continue
			}
			if w.Code != http.StatusNotFound || w.Header().Get(model.WorkerInstanceHeader) != "" {
				t.Fatalf("unsupported discovery status %d headers %v", w.Code, w.Header())
			}
			req = httptest.NewRequest(http.MethodPost, "/execute", nil)
			req.Header.Set("Authorization", "Bearer worker-token")
			req.Header.Set(model.WorkerInstanceHeader, otherID)
			w = httptest.NewRecorder()
			s.ServeHTTP(w, req)
			if w.Code != http.StatusBadRequest || w.Header().Get(model.WorkerInstanceHeader) != "" {
				t.Fatalf("unsupported execute status %d headers %v", w.Code, w.Header())
			}
		}
	}
}
