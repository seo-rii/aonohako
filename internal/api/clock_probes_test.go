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
	s.clockProbe.measure = func(_ context.Context, dir string, slot int, profile string) ([]byte, error) {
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
	s.clockProbe.measure = func(context.Context, string, int, string) ([]byte, error) { calls.Add(1); return batch, nil }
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
		if err := validateClockBatch([]byte(bad), ""); err == nil {
			t.Fatal("accepted invalid fixed reference batch")
		}
	}
}

func TestClockProbesRequireTheConfiguredRuntimeProfileIncludingCachedResponses(t *testing.T) {
	legacy := sampleClockBatch(t)
	var standard map[string]any
	if err := json.Unmarshal(legacy, &standard); err != nil {
		t.Fatal(err)
	}
	standard["reference_sha256"] = standardClockReference
	standard["runtime_profile"] = config.NativeCPUProfileStandardV1
	standard["thp_disabled"] = 1
	standard["pypy_nursery_bytes"] = 4 << 20
	encoded, err := json.Marshal(standard)
	if err != nil {
		t.Fatal(err)
	}
	for _, setting := range []string{"", config.NativeCPUProfileStandardV1} {
		t.Run("worker/"+setting, func(t *testing.T) {
			cfg := configForTest(t)
			cfg.ClockProbeDir = t.TempDir()
			cfg.InboundAuth = config.InboundAuthConfig{Mode: config.InboundAuthBearer, BearerToken: "token"}
			cfg.Execution.RuntimeTuning.NativeCPUProfile = setting
			server := NewWithServices(cfg, nil, nil)
			handler := server.Handler()
			calls := 0
			server.clockProbe.measure = func(_ context.Context, _ string, _ int, profile string) ([]byte, error) {
				calls++
				if profile != setting {
					t.Fatalf("collector used %q, wanted %q", profile, setting)
				}
				if profile == "" {
					return legacy, nil
				}
				return encoded, nil
			}
			for _, requested := range []string{"", config.NativeCPUProfileStandardV1, "", config.NativeCPUProfileStandardV1, "unknown"} {
				req := httptest.NewRequest("POST", "/internal/clock-probes", strings.NewReader(`{"slot":1,"runtime_profile":"`+requested+`"}`))
				req.Header.Set("Authorization", "Bearer token")
				req.Header.Set(model.WorkerInstanceHeader, server.workerInstance)
				res := httptest.NewRecorder()
				handler.ServeHTTP(res, req)
				if requested != setting {
					if res.Code != 409 {
						t.Fatalf("request %q returned %d for worker %q", requested, res.Code, setting)
					}
				} else if res.Code != 200 || res.Header().Get(model.WorkerInstanceHeader) != server.workerInstance {
					t.Fatalf("correct profile returned %d %s", res.Code, res.Body.String())
				}
			}
			if calls != 1 {
				t.Fatalf("measured %d batches, expected one", calls)
			}
		})
	}
	if validateClockBatch(encoded, "") == nil || validateClockBatch(legacy, config.NativeCPUProfileStandardV1) == nil {
		t.Fatal("accepted the other profile's measurements")
	}
	for _, change := range []struct {
		key   string
		value any
	}{
		{"pypy_nursery_bytes", 256 << 20}, {"thp_disabled", false}, {"thp_disabled", 0},
		{"reference_sha256", clockReference}, {"runtime_profile", ""}, {"runtime_profile", "other"},
	} {
		different := make(map[string]any, len(standard))
		for k, v := range standard {
			different[k] = v
		}
		different[change.key] = change.value
		raw, err := json.Marshal(different)
		if err != nil || validateClockBatch(raw, config.NativeCPUProfileStandardV1) == nil {
			t.Fatalf("accepted invalid field %v", change)
		}
	}
}

func TestStandardWorkerOmitsLegacyClockProbes(t *testing.T) {
	cfg := configForTest(t)
	cfg.InboundAuth = config.InboundAuthConfig{Mode: config.InboundAuthBearer, BearerToken: "token"}
	cfg.ClockProbeDir = t.TempDir()
	cfg.Execution.RuntimeTuning.NativeCPUProfile = config.NativeCPUProfileStandardV1
	s := NewWithServices(cfg, nil, nil)
	s.clockProbe.measure = func(context.Context, string, int, string) ([]byte, error) {
		t.Fatal("standardized runtime dispatched a legacy calibration")
		return nil, nil
	}
	for _, method := range []string{http.MethodGet, http.MethodPost} {
		r := httptest.NewRequest(method, "/internal/clock-probes", strings.NewReader(`{"slot":0}`))
		r.Header.Set("Authorization", "Bearer token")
		r.Header.Set(model.WorkerInstanceHeader, s.workerInstance)
		w := httptest.NewRecorder()
		s.Handler().ServeHTTP(w, r)
		expected := http.StatusConflict
		if method == http.MethodGet {
			expected = http.StatusMethodNotAllowed
		}
		if w.Code != expected {
			t.Fatalf("standardized %s legacy probe: %d %s", method, w.Code, w.Body)
		}
	}
}
