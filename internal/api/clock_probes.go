package api

import (
	"context"
	_ "embed"
	"encoding/json"
	"fmt"
	"io"
	"log/slog"
	"net/http"
	"os"
	"os/exec"
	"strconv"
	"time"

	"aonohako/internal/config"
)

//go:embed clock_boot_probes.py
var clockProbeDriver string

const clockReference = "bb1f1c74595e6b6509e12a0cc60043090740112d6b5b070a22a619dd013fe038"

const standardClockReference = "59509e48287d0eefed16f42d13f1fd24bac33166625876ae6d19d60cb369071b"

type clockProbeCache struct {
	gate       chan struct{}
	results    [5][]byte
	measure    func(context.Context, string, int, string) ([]byte, error)
	retryAfter time.Time
}

func (s *Server) clockProbeHandler() http.Handler {
	handler := s.withWorkLifecycle(s.requireAuth(http.HandlerFunc(s.clockProbes)))
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Cache-Control", "no-store")
		if !s.canAttestWorker() || s.cfg.MaxActiveRuns != 1 {
			writeJSONError(w, http.StatusNotFound, "unsupported_capability")
			return
		}
		if r.Method != http.MethodPost {
			writeJSONErrorMessage(w, http.StatusMethodNotAllowed, "method_not_allowed", "POST only")
			return
		}
		const maxBody = 128
		if r.ContentLength > maxBody {
			writeJSONError(w, http.StatusRequestEntityTooLarge, "request_body_too_large")
			return
		}
		r.Body = http.MaxBytesReader(w, r.Body, maxBody)
		handler.ServeHTTP(w, r)
	})
}

func (s *Server) clockProbes(w http.ResponseWriter, r *http.Request) {
	if !s.checkWorkerInstance(w, r, true) {
		return
	}
	var request struct {
		Slot           *int   `json:"slot"`
		RuntimeProfile string `json:"runtime_profile"`
	}
	dec := json.NewDecoder(r.Body)
	dec.DisallowUnknownFields()
	if err := dec.Decode(&request); err != nil {
		writeRequestBodyError(w, err)
		return
	}
	if err := dec.Decode(new(json.RawMessage)); err != io.EOF {
		writeRequestBodyError(w, errUnexpectedTrailingJSON)
		return
	}
	if request.Slot == nil || *request.Slot < 0 || *request.Slot >= len(s.clockProbe.results) {
		writeJSONError(w, http.StatusBadRequest, "invalid_clock_slot")
		return
	}
	profile := string(s.cfg.Execution.NativeCPUProfile())
	if request.RuntimeProfile != profile {
		writeJSONError(w, http.StatusConflict, "clock_profile_mismatch")
		return
	}
	ctx, cancel := context.WithTimeout(r.Context(), 2*time.Minute)
	defer cancel()
	cache := &s.clockProbe
	select {
	case cache.gate <- struct{}{}:
		defer func() { <-cache.gate }()
	case <-ctx.Done():
		writeJSONError(w, http.StatusServiceUnavailable, "clock_probe_unavailable")
		return
	}
	slot := *request.Slot
	if cache.results[slot] == nil {
		if time.Now().Before(cache.retryAfter) {
			writeJSONError(w, http.StatusServiceUnavailable, "clock_probe_unavailable")
			return
		}
		permit, err := s.queue.Acquire()
		if err != nil {
			writeJSONError(w, http.StatusTooManyRequests, "queue_full")
			return
		}
		defer permit.Release()
		if permit.Wait(ctx) != nil || !s.work.start(ctx) {
			writeJSONError(w, http.StatusServiceUnavailable, "clock_probe_unavailable")
			return
		}
		output, err := cache.measure(ctx, s.cfg.ClockProbeDir, slot, profile)
		if err == nil {
			err = validateClockBatch(output, profile)
		}
		if err != nil {
			if ctx.Err() == nil {
				cache.retryAfter = time.Now().Add(10 * time.Second)
				slog.Warn("fixed worker probes unavailable", "error", err)
			}
			writeJSONError(w, http.StatusServiceUnavailable, "clock_probe_unavailable")
			return
		}
		cache.results[slot] = output
	}
	w.Header().Set("Content-Type", "application/json")
	_, _ = w.Write(cache.results[slot])
}

func runClockProbes(ctx context.Context, directory string, slot int, profile string) ([]byte, error) {
	// The driver and command line are service-owned. The only caller choice is
	// one of the five registered ordering seeds. The frozen child runner reaps
	// the active VM process group if interrupted during wait4.
	cmd := exec.CommandContext(ctx, "/usr/bin/python3", "-I", "-B", "-c", clockProbeDriver, directory, strconv.Itoa(slot), profile)
	cmd.Env = []string{"PATH=/usr/bin:/bin", "LANG=C.UTF-8"}
	if profile == config.NativeCPUProfileStandardV1 {
		cmd.Env = append(cmd.Env, "PYPY_GC_NURSERY=4M")
	}
	cmd.Cancel = func() error { return cmd.Process.Signal(os.Interrupt) }
	cmd.WaitDelay = 3 * time.Second
	output, err := cmd.Output()
	if ee, ok := err.(*exec.ExitError); ok {
		return nil, fmt.Errorf("registered probe collector: %w: %.1200s", err, ee.Stderr)
	}
	return output, err
}

func validateClockBatch(data []byte, profile string) error {
	var value struct {
		Reference   string             `json:"reference_sha256"`
		Profile     string             `json:"runtime_profile"`
		THPDisabled *int               `json:"thp_disabled"`
		Nursery     *int               `json:"pypy_nursery_bytes"`
		Probes      map[string][]int64 `json:"probes"`
	}
	if err := json.Unmarshal(data, &value); err != nil {
		return err
	}
	reference := clockReference
	switch profile {
	case "":
		if value.THPDisabled != nil || value.Nursery != nil {
			return fmt.Errorf("unexpected process settings on ordinary probes")
		}
	case config.NativeCPUProfileStandardV1:
		reference = standardClockReference
		if value.THPDisabled == nil || *value.THPDisabled != 1 || value.Nursery == nil || *value.Nursery != 4<<20 {
			return fmt.Errorf("standardized process settings missing from probes")
		}
	default:
		return fmt.Errorf("unknown clock profile")
	}
	if value.Profile != profile || value.Reference != reference || len(value.Probes) != 24 {
		return fmt.Errorf("unexpected probe reference or count")
	}
	for _, language := range []string{"jvm", "beam", "pypy", "js"} {
		for _, problem := range []string{"rank", "walk"} {
			for _, size := range []string{"short", "medium", "long"} {
				name := language + "-" + problem + "-" + size
				samples := value.Probes[name]
				if len(samples) != 3 || samples[0] <= 0 || samples[1] <= 0 || samples[2] <= 0 {
					return fmt.Errorf("missing CPU measurements for %s", name)
				}
			}
		}
	}
	return nil
}
