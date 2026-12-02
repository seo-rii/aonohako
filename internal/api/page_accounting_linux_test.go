package api

import (
	"encoding/base64"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"os"
	"os/exec"
	"strings"
	"testing"

	"aonohako/internal/config"
	"aonohako/internal/model"
)

func TestWorkerPageAccountingHTTP(t *testing.T) {
	if os.Geteuid() != 0 {
		if os.Getenv("AONOHAKO_ENFORCE_SANDBOX_TESTS") != "" {
			t.Fatal("embedded sandbox integration requires root")
		}
		t.Skip("embedded sandbox integration requires root")
	}
	if _, err := exec.LookPath("python3"); err != nil {
		t.Skip("Python fixture requires python3")
	}
	// Worker startup sets a process-wide THP policy. Give each worker a fresh
	// test process so the standard profile cannot affect the ordinary worker.
	const childEnv = "AONOHAKO_TEST_PAGE_ACCOUNTING_WORKER"
	profile := os.Getenv(childEnv)
	if profile == "" {
		for _, profile := range []string{"default", config.NativeCPUProfileStandardV1} {
			t.Run(profile, func(t *testing.T) {
				cmd := exec.Command(os.Args[0], "-test.run=^TestWorkerPageAccountingHTTP$", "-test.v")
				cmd.Env = append(os.Environ(), childEnv+"="+profile)
				out, err := cmd.CombinedOutput()
				t.Logf("%s", out)
				if err != nil {
					t.Fatal(err)
				}
			})
		}
		return
	}

	cfg := configForTest(t)
	if profile == config.NativeCPUProfileStandardV1 {
		cfg.Execution.RuntimeTuning.NativeCPUProfile = profile
	}
	server, err := New(cfg)
	if err != nil {
		t.Fatal(err)
	}
	ts := httptest.NewServer(server.Handler())
	defer ts.Close()

	// Keep the mapping resident across many watchdog ticks. The same program
	// touches every page, irrespective of its backing.
	const program = `import mmap, sys, time
size = 32 << 20
if sys.stdin.readline().strip() == "anonymous":
    pages = mmap.mmap(-1, size, flags=mmap.MAP_PRIVATE | mmap.MAP_ANONYMOUS)
else:
    backing = open("mapping", "w+b")
    backing.truncate(size)
    pages = mmap.mmap(backing.fileno(), size, flags=mmap.MAP_SHARED)
for i in range(0, size, mmap.PAGESIZE):
    pages[i] = 42
time.sleep(0.15)
print(pages[size - mmap.PAGESIZE])
`
	run := func(req model.RunRequest) map[string]any {
		t.Helper()
		payload, err := json.Marshal(req)
		if err != nil {
			t.Fatal(err)
		}
		status, body := postPythonPolicyRequest(t, ts.URL, payload)
		events := readSSEEvents(strings.NewReader(body), t)
		if status != http.StatusOK || len(events) == 0 {
			t.Fatalf("/execute returned %d: %s", status, body)
		}
		result := events[len(events)-1]
		if result.Name != "result" || result.JSON["status"] != model.RunStatusAccepted {
			t.Fatalf("target failed: %s", body)
		}
		counters, ok := result.JSON["cpu_accounting"].(map[string]any)
		if !ok {
			t.Fatalf("missing cpu_accounting: %v", result.JSON)
		}
		return counters
	}
	limits := model.Limits{TimeMs: 3000, WallTimeMs: 10000, MemoryMB: 128, WorkspaceBytes: 64 << 20}
	anonPeak := make(map[string]float64)
	for _, backing := range []string{"anonymous", "file"} {
		counters := run(model.RunRequest{
			Lang: "python", Binaries: []model.Binary{{Name: "Main.py", DataB64: base64.StdEncoding.EncodeToString([]byte(program))}},
			Stdin: backing + "\n", ExpectedStdout: "42\n", Limits: limits,
		})
		for _, key := range []string{"sampled_anon_rss_peak_kb", "wait_minor_faults", "minor_faults_baseline", "wait_target_minor_faults"} {
			_, present := counters[key]
			if present != (profile == config.NativeCPUProfileStandardV1) {
				t.Fatalf("%s %s counter %s: %v", profile, backing, key, counters)
			}
		}
		if profile == config.NativeCPUProfileStandardV1 {
			anonPeak[backing] = counters["sampled_anon_rss_peak_kb"].(float64)
			raw := counters["wait_minor_faults"].(float64)
			baseline := counters["minor_faults_baseline"].(float64)
			target := counters["wait_target_minor_faults"].(float64)
			if target != raw-baseline || baseline <= 0 || target <= 0 {
				t.Fatalf("%s fault counts: %v", backing, counters)
			}
			t.Logf("%s peak anonymous RSS %.0f KiB, raw faults %.0f, baseline %.0f, target %.0f", backing, anonPeak[backing], raw, baseline, target)
		}
	}
	if profile == config.NativeCPUProfileStandardV1 && anonPeak["anonymous"]-anonPeak["file"] < 24*1024 {
		t.Fatalf("32 MiB of touched anonymous and file-backed pages should differ in anonymous RSS: %v", anonPeak)
	}
	if profile == config.NativeCPUProfileStandardV1 {
		fast := run(model.RunRequest{
			Lang: "binary", Binaries: []model.Binary{{Name: "fast.sh", Mode: "exec", DataB64: base64.StdEncoding.EncodeToString([]byte("#!/bin/sh\nexit 0\n"))}},
			Limits: limits,
		})
		// wait4 still observes a target which exits between watchdog ticks.
		raw, rawOK := fast["wait_minor_faults"].(float64)
		baseline, baselineOK := fast["minor_faults_baseline"].(float64)
		target, targetOK := fast["wait_target_minor_faults"].(float64)
		if !rawOK || !baselineOK || !targetOK || target != raw-baseline {
			t.Fatalf("short run fault counts: %v", fast)
		}
		t.Logf("short run anonymous RSS %v KiB (nil if unsampled), target faults %.0f", fast["sampled_anon_rss_peak_kb"], target)
	}
}
