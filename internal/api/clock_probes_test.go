package api

import (
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync/atomic"
	"testing"

	"aonohako/internal/config"
	"aonohako/internal/model"
)

func sampleClockBatch(t *testing.T) []byte {
	t.Helper()
	probes := make(map[string][]int)
	for _, lang := range []string{"jvm", "beam", "pypy", "js"} {
		for _, name := range []string{"rank", "walk"} {
			for _, size := range []string{"short", "medium", "long"} {
				probes[lang+"-"+name+"-"+size] = []int{1000, 2000, 3000}
			}
		}
	}
	raw, err := json.Marshal(map[string]any{"reference_sha256": clockReference, "probes": probes})
	if err != nil {
		t.Fatal(err)
	}
	return raw
}

func TestClockProbesBoundToOneWorkerAndRegisteredBatch(t *testing.T) {
	cfg := configForTest(t)
	cfg.InboundAuth = config.InboundAuthConfig{Mode: config.InboundAuthBearer, BearerToken: "token"}
	s := NewWithServices(cfg, nil, nil)
	request := func(h http.Handler, id, auth, body string) *httptest.ResponseRecorder {
		req := httptest.NewRequest("POST", "/internal/clock-probes", strings.NewReader(body))
		req.Header.Set("Authorization", "Bearer "+auth)
		if id != "" {
			req.Header.Set(model.WorkerInstanceHeader, id)
		}
		resp := httptest.NewRecorder()
		h.ServeHTTP(resp, req)
		return resp
	}
	if status := request(s.Handler(), s.workerInstance, "token", `{"slot":0}`).Code; status != 404 {
		t.Fatal(status)
	}
	cfg.ClockProbeDir = t.TempDir()
	s = NewWithServices(cfg, nil, nil)
	h := s.Handler()
	var calls atomic.Int32
	expected := sampleClockBatch(t)
	s.clockProbe.measure = func(_ context.Context, dir string, slot int) ([]byte, error) {
		calls.Add(1)
		if dir != cfg.ClockProbeDir {
			t.Fatalf("different directory %s", dir)
		}
		return expected, nil
	}
	for _, tc := range []struct {
		id, auth, body string
		code           int
	}{
		{s.workerInstance, "bad", `{"slot":0}`, 401},
		{"", "token", `{"slot":0}`, 428},
		{strings.Repeat("0", 32), "token", `{"slot":0}`, 412},
		{s.workerInstance, "token", `{}`, 400},
		{s.workerInstance, "token", `{"slot":5}`, 400},
		{s.workerInstance, "token", `{"slot":-1}`, 400},
		{s.workerInstance, "token", `{"slot":false}`, 400},
		{s.workerInstance, "token", `{"slot":0,"path":"/other"}`, 400},
		{s.workerInstance, "token", `{"slot":0} {}`, 400},
		{s.workerInstance, "token", strings.Repeat(" ", 129), 413},
	} {
		if got := request(h, tc.id, tc.auth, tc.body).Code; got != tc.code {
			t.Fatalf("%q: got %d want %d", tc.body, got, tc.code)
		}
	}
	if calls.Load() != 0 {
		t.Fatal("failed checks dispatched probes")
	}
	for _, slot := range []string{"0", "0", "4", "4"} {
		res := request(h, s.workerInstance, "token", `{"slot":`+slot+`}`)
		if res.Code != 200 || res.Header().Get(model.WorkerInstanceHeader) != s.workerInstance || res.Body.String() != string(expected) {
			t.Fatalf("unexpected clock response %d %s", res.Code, res.Body.String())
		}
	}
	if calls.Load() != 2 {
		t.Fatalf("cache dispatched %d calibrations", calls.Load())
	}
}

func TestClockProbesWaitForNativeRunAndCoalesceConcurrentEnrollment(t *testing.T) {
	cfg := configForTest(t)
	cfg.InboundAuth = config.InboundAuthConfig{Mode: config.InboundAuthBearer, BearerToken: "token"}
	cfg.ClockProbeDir = t.TempDir()
	s := NewWithServices(cfg, nil, nil)
	h := s.Handler()
	standardRun, err := s.queue.Acquire()
	if err != nil {
		t.Fatal(err)
	}
	if err = standardRun.Wait(context.Background()); err != nil {
		t.Fatal(err)
	}
	defer standardRun.Release()
	batch := sampleClockBatch(t)
	var calls atomic.Int32
	s.clockProbe.measure = func(context.Context, string, int) ([]byte, error) { calls.Add(1); return batch, nil }
	req := httptest.NewRequest("POST", "/internal/clock-probes", strings.NewReader(`{"slot":0}`))
	req.Header.Set("Authorization", "Bearer token")
	req.Header.Set(model.WorkerInstanceHeader, s.workerInstance)
	ctx, cancel := context.WithCancel(context.Background())
	cancel()
	w := httptest.NewRecorder()
	h.ServeHTTP(w, req.WithContext(ctx))
	if calls.Load() != 0 || w.Code == 200 {
		t.Fatalf("canceled enrollment ran while task was active")
	}
	standardRun.Release()
	done := make(chan int, 6)
	for range 6 {
		go func() {
			req := httptest.NewRequest("POST", "/internal/clock-probes", strings.NewReader(`{"slot":0}`))
			req.Header.Set("Authorization", "Bearer token")
			req.Header.Set(model.WorkerInstanceHeader, s.workerInstance)
			w := httptest.NewRecorder()
			h.ServeHTTP(w, req)
			done <- w.Code
		}()
	}
	for range 6 {
		if code := <-done; code != 200 {
			t.Errorf("status %d", code)
		}
	}
	if calls.Load() != 1 {
		t.Fatalf("ran %d duplicate enrollments", calls.Load())
	}
}

func TestClockBatchRejectsCorruption(t *testing.T) {
	good := string(sampleClockBatch(t))
	for _, bad := range []string{"{}", strings.Replace(good, "walk-short", "walk-other", 1), strings.Replace(good, "1000", "0", 1), strings.Replace(good, "2000,3000", "2000", 1), strings.Replace(good, clockReference, "other", 1)} {
		if err := validateClockBatch([]byte(bad)); err == nil {
			t.Fatal("accepted invalid fixed reference batch")
		}
	}
}

func TestStandardWorkerOmitsLegacyClockProbes(t *testing.T) {
	cfg := configForTest(t)
	cfg.InboundAuth = config.InboundAuthConfig{Mode: config.InboundAuthBearer, BearerToken: "token"}
	cfg.ClockProbeDir = t.TempDir()
	cfg.Execution.RuntimeTuning.NativeCPUProfile = config.NativeCPUProfileStandardV1
	s := NewWithServices(cfg, nil, nil)
	s.clockProbe.measure = func(context.Context, string, int) ([]byte, error) {
		t.Fatal("standardized runtime dispatched a legacy calibration")
		return nil, nil
	}
	for _, method := range []string{http.MethodGet, http.MethodPost} {
		r := httptest.NewRequest(method, "/internal/clock-probes", strings.NewReader(`{"slot":0}`))
		r.Header.Set("Authorization", "Bearer token")
		r.Header.Set(model.WorkerInstanceHeader, s.workerInstance)
		w := httptest.NewRecorder()
		s.Handler().ServeHTTP(w, r)
		if w.Code != http.StatusNotFound || !strings.Contains(w.Body.String(), "unsupported_capability") {
			t.Fatalf("standardized %s legacy probe: %d %s", method, w.Code, w.Body)
		}
	}
}
