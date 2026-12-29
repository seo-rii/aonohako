package durante

import (
	"bytes"
	"compress/gzip"
	"crypto/sha256"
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
			r := checkDeviceReport(t, tc.name, engineProfileV15, samples[tc.name])
			if r.Family != tc.family || *r.Activity.BoundedHops != tc.hops || *r.Activity.PeriodicChanges != tc.periodic {
				t.Fatal("unexpected family or activity counters")
			}
		})
	}
}

func checkDeviceReport(t *testing.T, name, profile string, data json.RawMessage) Report {
	t.Helper()
	var r Report
	if err := json.Unmarshal(data, &r); err != nil {
		t.Fatalf("%s: %v", name, err)
	}
	if r.EngineProfile != profile || !r.ValidShadowInstallationIdentity() ||
		r.Authority != Authority || !r.ValidDiagnosticContract() || r.DispatchProfile != DispatchDefault ||
		r.Metric != Metric || r.Scope != Scope || !r.Complete || !r.ValidSampleCounters() ||
		r.Activity == nil || r.Activity.Version != 2 || r.REPLocality == nil || !r.ValidREPTelemetry() ||
		r.REPTelemetryStatus != REPMovsStosOnly || r.REPBreakdown == nil {
		t.Fatalf("%s: expected complete ordinary %s diagnostics, got profile %q", name, profile, r.EngineProfile)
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
func checkInstalledArchive(t *testing.T, data []byte, profile string, cpu, cases int, streams map[string]bool) []string {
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
	if err := json.Unmarshal(data, &capture); err != nil {
		t.Fatal(err)
	}
	if capture.Meta.CPU == nil || *capture.Meta.CPU != cpu || len(capture.Rows) != cases*2 {
		t.Fatalf("expected %d receipts on CPU %d", cases*2, cpu)
	}
	requests := make(map[string]bool)
	order := make([]string, cases)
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
			order[i] = row.Request
		} else if capture.Rows[(i-cases)^1].Request != row.Request {
			t.Fatalf("unexpected second pass input on row %d", i)
		}
		checkDeviceReport(t, fmt.Sprintf("receipt %d", i), profile, row.Result.Work)
	}
	return order
}

// Both servers ran the reuse inputs with the same installed client.
// The remaining schedules ran only on the target-ready server.
func TestDeviceTargetReady(t *testing.T) {
	dir := os.Getenv("AONOHAKO_TEST_DURANTE_DEVICE_DIR")
	if dir == "" {
		t.Skip("set AONOHAKO_TEST_DURANTE_DEVICE_DIR to Durante's experiments/locality directory")
	}
	const originalServer = "e93b228c2c2bbec42c89474f95bb3cb0d4ad080cea0c10dc6c255322a86c529f"
	const readyServer = "3ac86fcc2f56422f81d31e40d4ac45f9e287da22a39df605d0fd3755329953f5"
	streams := make(map[string]bool)
	check := func(prefix, server, digest string, cpu int) []string {
		t.Helper()
		name := fmt.Sprintf("%s-cpu%d.json.gz", prefix, cpu)
		data := readDeviceArchive(t, dir, name)
		var header struct {
			Meta struct{ SHA256 struct{ Server string } }
		}
		if fmt.Sprintf("%x", sha256.Sum256(data)) != digest ||
			json.Unmarshal(data, &header) != nil || header.Meta.SHA256.Server != server {
			t.Fatalf("unexpected archive or server for %s", name)
		}
		return checkInstalledArchive(t, data, engineProfileV15R1, cpu, 64, streams)
	}
	originalDigests := [2]string{
		"64bb9ccc7f576c5a0c929e72031da4fca1bcce1410b190632d05467bdb277ff8",
		"0df46d2a598aeeb3ce7aa7590c097678ac6ba12d0d11b074abc617868c5e5943",
	}
	schedules := []struct {
		name    string
		digests [2]string // CPU 0, CPU 2
	}{
		{"reuse", [2]string{
			"5c3b3fd25554299e456856467a9ae443014d673bf3ce88737cfca849eb0bf751",
			"c3d3437ea70e858ca32236f40bf350da00df1067444da482f452b4c3e409a964",
		}},
		{"links-grid", [2]string{
			"52c3d848d9e843db332c006b12f41e468e5d8fd684c1d1a304ed324629465e69",
			"1d3e51705a0b25d216ec3c95df1a7c8c362d82d3c6397d421f7b6751aa55a939",
		}},
		{"routing-sum", [2]string{
			"73ae0fe6abd034f993130088f84f7844ddc0ba5823c3e559fd0b7872d5d94e6f",
			"59143b63ef4fdaacf7ad1c0cb4411d4fe666c92e06245a326f0bbe724acbfa27",
		}},
		{"owner-span", [2]string{
			"d8261a5e7cb664c1f9d01fdac2dbf5b3ec87dadce62697947991b5c07cb7e5de",
			"1dbf8e16079602e260dd90ddbe78f42bd1fd0d3d4aa9c9f9daf047e3d4d3999d",
		}},
		{"ids-steps", [2]string{
			"c601c648c53b65342f621941a6c8f637d74ac8f047db920e1b5a717b32c3352d",
			"68dadb73afe30e5195dc93256f6a5d56a8b211f3c0fea19506826d26c575e5bb",
		}},
		{"join-pairs", [2]string{
			"d930ee39bfaead605785a58f91bae49839fc157a5b1932d53be0424e6899c2fa",
			"f4c374f8cb0c125d15d4af05d8ba31e9db0cb3cb6c8cbe358eb8336984b2a2ac",
		}},
		{"price-flow", [2]string{
			"797afc64dcf94501a728c18b225a7c27e7aeffb1c8c5dbe63a4fa20d0ef4297a",
			"b6760f25ac15bcab52f2099771ba5d32b311da940afddf65cf9393fcf4eaedaf",
		}},
		{"depot-zone", [2]string{
			"413855ed3012443a490f1a76e9c0e6382ec33b5ecdeee0e19c7acfc3d54653a7",
			"39e5bf8630787746b697c5c7d569b8197834b278704ae7ca1d23135efc70fac5",
		}},
		{"badge-aisle", [2]string{
			"bc5d0ae6ae85ae47f776fce103a984669a7bce1306b2a715f3c3c2d200081a3c",
			"d07ddd7887c6064397f8fd821120ef49b85e71ec7afb679e97ebe381840f2365",
		}},
		{"stamp-queue", [2]string{
			"c18a12a1b326b5b78596977cf35d82db6b7246fe1c673252e3f9206726029590",
			"e93c7bcb51857da0707e4188726baadae1373ed504f1196261a1179564a970a4",
		}},
	}
	first := make(map[string][]string)
	for position, cpu := range []int{0, 2} {
		original := check("v15r1-reuse", originalServer, originalDigests[position], cpu)
		seen := make(map[string]string)
		for _, schedule := range schedules {
			name := schedule.name
			order := check("ready-"+name, readyServer, schedule.digests[position], cpu)
			if name == "reuse" && !reflect.DeepEqual(original, order) {
				t.Fatalf("changed reuse request order on CPU %d", cpu)
			}
			for i, request := range order {
				if other, ok := seen[request]; ok {
					t.Fatalf("%s input %d on CPU %d overlaps %s", name, i, cpu, other)
				}
				seen[request] = name
				if prior := first[name]; prior != nil && prior[i^1] != request {
					t.Fatalf("expected opposite %s order on CPU %d at input %d", name, cpu, i)
				}
			}
			first[name] = order
		}
	}
	// One original schedule and ten on the target-ready server.
	// Pin coverage separately from the list of recordings above.
	if len(streams) != 256+2_560 {
		t.Fatalf("expected 2,816 distinct worker responses, got %d", len(streams))
	}
}

// Replay all captured receipts with the actual worker decoder when both
// repositories are available. No compilation or execution of guest code.
func TestDeviceArchives(t *testing.T) {
	dir := os.Getenv("AONOHAKO_TEST_DURANTE_DEVICE_DIR")
	if dir == "" {
		t.Skip("set AONOHAKO_TEST_DURANTE_DEVICE_DIR to Durante's experiments/locality directory")
	}
	// Name every required panel so a missing archive cannot reduce coverage.
	installed := func(prefix, profile string, size int) {
		t.Helper()
		for _, cpu := range []int{0, 2} {
			name := fmt.Sprintf("%s-cpu%d.json.gz", prefix, cpu)
			t.Run(name, func(t *testing.T) {
				checkInstalledArchive(t, readDeviceArchive(t, dir, name), profile, cpu, size, make(map[string]bool))
			})
		}
	}
	type panel struct {
		name string
		size int
	}
	for _, set := range []panel{
		{"original", 156},
		{"trial", 248},
		{"extension", 144},
		{"holdout", 240},
		{"arithmetic", 96},
		{"access", 112},
		{"transfers", 48},
		{"arrays", 40},
		{"records", 24},
		{"routes", 48},
		{"queries", 48},
		{"lineage", 24},
		{"strings", 48},
		{"searches", 48},
		{"workloads", 48},
		{"scans", 48},
		{"structures", 48},
		{"grids", 48},
		{"challenges", 96},
		{"arrangements", 48},
	} {
		prefix := "installed"
		if set.name != "original" {
			prefix += "-" + set.name
		}
		installed(prefix, engineProfileV15, set.size)
		installed("v15r1-"+set.name, engineProfileV15R1, set.size)
	}
	for _, set := range []panel{
		{"unseen", 72},
		{"prospective", 72},
		{"branches", 24},
		{"xornearest", 24},
		{"changes", 72},
		{"keyslots", 40},
		{"updates", 64},
		{"operands", 64},
		{"compute", 64},
		{"reuse", 64},
	} {
		installed("v15r1-"+set.name, engineProfileV15R1, set.size)
	}
	for _, set := range []panel{
		{"device", 256},
		{"device-long", 64},
		{"device-clang", 64},
		{"device-window", 32},
		{"device-memory", 64},
	} {
		for _, order := range []string{"replay", "reverse"} {
			name := set.name + "-" + order + ".json.gz"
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
							checkDeviceReport(t, fmt.Sprintf("row %d trial %d", i, j), engineProfileV15, raw)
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
