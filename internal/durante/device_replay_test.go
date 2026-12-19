package durante

import (
	"bytes"
	"compress/gzip"
	"encoding/json"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"reflect"
	"testing"
)

// Use the first ordinary measurement from each named case in Durante's
// experiments/locality/device-replay.json.gz. Keep measured zeroes on the wire.
func TestDeviceReports(t *testing.T) {
	data, err := os.ReadFile("testdata/device_v15.json")
	if err != nil {
		t.Fatal(err)
	}
	var samples map[string]json.RawMessage
	if err := json.Unmarshal(data, &samples); err != nil {
		t.Fatal(err)
	}
	for _, tc := range []struct {
		name, family   string
		hops, periodic uint64
	}{
		{"median/192000/1/0/two_multisets", "cpp", 628, 0},
		{"jumps/90000/0/1/deque", "native", 0, 139},
	} {
		t.Run(tc.name, func(t *testing.T) {
			r := checkDeviceReport(t, tc.name, samples[tc.name])
			if r.Family != tc.family || *r.Activity.BoundedHops != tc.hops || *r.Activity.PeriodicChanges != tc.periodic {
				t.Fatal("unexpected family or activity counters")
			}
		})
	}
}

func checkDeviceReport(t *testing.T, name string, data json.RawMessage) Report {
	t.Helper()
	var r Report
	if err := json.Unmarshal(data, &r); err != nil {
		t.Fatalf("%s: %v", name, err)
	}
	if r.EngineProfile != engineProfileV15 || !r.ValidShadowInstallationIdentity() ||
		r.Authority != Authority || !r.ValidDiagnosticContract() || r.DispatchProfile != DispatchDefault ||
		r.Metric != Metric || r.Scope != Scope || !r.Complete || !r.ValidSampleCounters() ||
		r.Activity == nil || r.Activity.Version != 2 || r.REPLocality == nil || !r.ValidREPTelemetry() ||
		r.REPTelemetryStatus != REPMovsStosOnly || r.REPBreakdown == nil {
		t.Fatalf("%s: expected complete ordinary v15 diagnostics", name)
	}

	// The external CPU estimate does not change the unweighted live budget.
	progress := WorkClockProgress{Instructions: *r.Instructions, MOVSBytes: r.REPBreakdown.MOVSBytes, STOSBytes: r.REPBreakdown.STOSBytes}
	plan := WorkClockRequest{Version: 1, Budget: *r.Instructions + *r.REPBytes}
	if !progress.Matches(&r) || plan.Exceeds(progress) {
		t.Fatalf("%s: inconsistent work at the exact budget", name)
	}
	plan.Budget--
	if !plan.Exceeds(progress) {
		t.Fatalf("%s: missed work over the budget", name)
	}

	wire, err := json.Marshal(&r)
	if err != nil {
		t.Fatal(err)
	}
	decode := func(b []byte) any {
		d := json.NewDecoder(bytes.NewReader(b))
		d.UseNumber()
		var value any
		if err := d.Decode(&value); err != nil {
			t.Fatal(err)
		}
		return value
	}
	if !reflect.DeepEqual(decode(data), decode(wire)) {
		t.Fatalf("%s: report changed on the wire", name)
	}
	return r
}

func readDeviceArchive(t *testing.T, dir, name string) []byte {
	t.Helper()
	f, err := os.Open(filepath.Join(dir, name))
	if err != nil {
		t.Fatal(err)
	}
	defer f.Close()
	z, err := gzip.NewReader(f)
	if err != nil {
		t.Fatal(err)
	}
	defer z.Close()
	data, err := io.ReadAll(io.LimitReader(z, (16<<20)+1))
	if err != nil {
		t.Fatal(err)
	}
	if len(data) > 16<<20 {
		t.Fatal("device archive exceeds 16 MiB")
	}
	return data
}

// Both CPU schedules repeat every registered input in the opposite
// method order. Check every ordinary receipt, including the second pass.
func checkInstalledArchive(t *testing.T, dir, name string, cpu, cases int) {
	t.Helper()
	var capture struct {
		Meta struct{ CPU *int }
		Rows []struct {
			Request string `json:"request_sha256"`
			Stream  string `json:"sse_sha256"`
			Result  struct {
				Work json.RawMessage `json:"work_measurement"`
			}
		}
	}
	if err := json.Unmarshal(readDeviceArchive(t, dir, name), &capture); err != nil {
		t.Fatal(err)
	}
	if capture.Meta.CPU == nil || *capture.Meta.CPU != cpu || len(capture.Rows) != cases*2 {
		t.Fatalf("unexpected CPU or receipt count for %s", name)
	}
	streams := make(map[string]bool)
	requests := make(map[string]bool)
	for i, row := range capture.Rows {
		if row.Stream == "" || streams[row.Stream] {
			t.Fatalf("missing or duplicate stream on row %d", i)
		}
		streams[row.Stream] = true
		if i < cases {
			if row.Request == "" || requests[row.Request] {
				t.Fatalf("missing or duplicate first pass input on row %d", i)
			}
			requests[row.Request] = true
		} else if capture.Rows[(i-cases)^1].Request != row.Request {
			t.Fatalf("unexpected second pass input on row %d", i)
		}
		checkDeviceReport(t, fmt.Sprintf("receipt %d", i), row.Result.Work)
	}
}

// Replay all captured receipts with the actual worker decoder when both
// repositories are available. No compilation or execution of guest code.
func TestDeviceArchives(t *testing.T) {
	dir := os.Getenv("AONOHAKO_TEST_DURANTE_DEVICE_DIR")
	if dir == "" {
		t.Skip("set AONOHAKO_TEST_DURANTE_DEVICE_DIR to Durante's experiments/locality directory")
	}
	for _, set := range []struct {
		prefix string
		size   int
	}{
		{"installed", 156},
		{"installed-trial", 248},
		{"installed-extension", 144},
		{"installed-holdout", 240},
		{"installed-arithmetic", 96},
		{"installed-access", 112},
		{"installed-transfers", 48},
		{"installed-arrays", 40},
		{"installed-records", 24},
		{"installed-routes", 48},
		{"installed-queries", 48},
		{"installed-lineage", 24},
		{"installed-strings", 48},
		{"installed-searches", 48},
		{"installed-workloads", 48},
		{"installed-scans", 48},
		{"installed-structures", 48},
		{"installed-grids", 48},
		{"installed-challenges", 96},
		{"installed-arrangements", 48},
	} {
		for _, cpu := range []int{0, 2} {
			name := fmt.Sprintf("%s-cpu%d.json.gz", set.prefix, cpu)
			t.Run(name, func(t *testing.T) {
				checkInstalledArchive(t, dir, name, cpu, set.size)
			})
		}
	}
	for _, set := range []struct {
		prefix string
		size   int
	}{{"device", 256}, {"device-long", 64}, {"device-clang", 64}, {"device-window", 32}, {"device-memory", 64}} {
		for _, order := range []string{"replay", "reverse"} {
			name := set.prefix + "-" + order + ".json.gz"
			t.Run(name, func(t *testing.T) {
				data := readDeviceArchive(t, dir, name)
				var capture struct {
					Rows []struct {
						Trials []struct {
							Arm     string
							Receipt struct {
								Result struct {
									Work json.RawMessage `json:"work_measurement"`
								}
							}
						}
					}
				}
				if err := json.Unmarshal(data, &capture); err != nil {
					t.Fatal(err)
				}
				if len(capture.Rows) != set.size {
					t.Fatalf("got %d rows, want %d", len(capture.Rows), set.size)
				}
				for i, row := range capture.Rows {
					n := 0
					for j, trial := range row.Trials {
						raw := trial.Receipt.Result.Work
						if trial.Arm == "metered" {
							checkDeviceReport(t, fmt.Sprintf("row %d trial %d", i, j), raw)
							n++
						} else if raw != nil {
							t.Fatalf("unexpected native counters on row %d trial %d", i, j)
						}
					}
					if n != 3 {
						t.Fatalf("row %d has %d measurements", i, n)
					}
				}
			})
		}
	}
}
