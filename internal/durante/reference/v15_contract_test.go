package reference

import (
	"encoding/json"
	"os"
	"reflect"
	"strings"
	"testing"

	"aonohako/internal/durante"
)

func v15Samples(t testing.TB) map[string]json.RawMessage {
	t.Helper()
	data, err := os.ReadFile("../testdata/device_v15.json")
	if err != nil {
		t.Fatal(err)
	}
	var samples map[string]json.RawMessage
	if err := json.Unmarshal(data, &samples); err != nil {
		t.Fatal(err)
	}
	return samples
}

func TestSimulateV15ReportContract(t *testing.T) {
	samples := v15Samples(t)
	const cpp = "median/192000/1/0/two_multisets"
	for _, name := range []string{cpp, "jumps/90000/0/1/deque"} {
		if _, err := SimulateV15(samples[name], 0); err != nil {
			t.Fatalf("ordinary report %s: %v", name, err)
		}
	}
	raw := samples[cpp]
	reject := func(t *testing.T, report []byte) {
		t.Helper()
		got, err := SimulateV15(report, 100)
		if err == nil || !reflect.DeepEqual(got, V15Estimate{}) {
			t.Fatalf("expected rejection with no estimate, got %+v, %v", got, err)
		}
	}
	t.Run("duplicate field", func(t *testing.T) {
		// The last value would win in a permissive decoder.
		reject(t, append([]byte(`{"instructions":0,`), raw[1:]...))
	})
	t.Run("wrapped response", func(t *testing.T) {
		reject(t, []byte(`{"work_measurement":`+string(raw)+`}`))
	})

	// Each change starts from the original report. A nil value removes a
	// field, including measured zeroes that must be present on the wire.
	type changes map[string]any
	for name, edits := range map[string]changes{
		"unrecognized client":  {"installation.client_sha256": strings.Repeat("a", 64)},
		"different launcher":   {"installation.launcher_sha256": strings.Repeat("b", 64)},
		"changed installation": {"installation.unchanged_before_after": false},
		"wrong authority":      {"authority": "trusted"},
		"promoted verdict":     {"measurement_contract.trusted_verdict_eligible": true},
		"verified integrity":   {"integrity_verified": true},
		"missing integrity":    {"integrity_verified": nil},
		"attested libc":        {"target_libc_attested": true},
		"case alias":           {"FAMILY": "cpp"},
		"nested alias":         {"locality.Serial_Far": 737},
		"mixed response":       {"work_measurement_observation": map[string]any{}},
		"mixed execution":      {"status": "Accepted"},
		"nondefault dispatch":  {"dispatch_profile": durante.DispatchGLIBC241},
		"nondefault CPUID":     {"cpuid_profile": durante.CPUIDProfileX8664V1},
		"runtime options":      {"runtime_determinism": durante.RuntimeDeterminismV1},
		"wrong family":         {"family": "jvm"},
		"missing signals":      {"signals_observed": nil},
		"interrupted":          {"quality": "signals_observed", "signals_observed": 1},
		"missing image":        {"processes": 2},
		"partial":              {"complete": false},
		"missing REP locality": {"rep_locality": nil},
		"null count":           {"activity.overlapped_divides": json.RawMessage("null")},
		"old activity": {
			"activity.version": 1, "activity.periodic_changes": nil, "activity.bounded_hops": nil,
			"activity.write_evictions": nil, "activity.load_delay_x4": nil, "activity.overlapped_divides": nil,
		},
		"blocks exceed instructions": {"instructions": 56277},
		"pairs exceed blocks":        {"locality.parallel_pairs": 56278},
		"hops exceed far pairs":      {"activity.bounded_hops": 738},
		"REP partition mismatch":     {"rep_bytes": 1983},
		"REP exceeds instructions":   {"rep_entries": 230486383, "rep_breakdown.stos_entries": 230486383},
		"MOVS bytes without entries": {"rep_bytes": 1985, "rep_breakdown.movs_bytes": 1},
		"stream exceeds wide":        {"rep_locality.stos_stream_bytes": 1},
		"wide exceeds total":         {"rep_locality.stos_wide_bytes": 1985},
		"small first span marked":    {"rep_locality.stos_wide_bytes": 1984},
		"too few unmarked spans":     {"rep_bytes": 6<<20 + 1, "rep_breakdown.stos_bytes": 6<<20 + 1},
		"crossing needs a separate entry": {
			"rep_entries": 1, "rep_breakdown.stos_entries": 1, "rep_locality.stos_wide_bytes": 1,
		},
		"impossible MOVS coverage": {
			"rep_entries": 7, "rep_breakdown.movs_entries": 1,
			"rep_bytes": 1985, "rep_breakdown.movs_bytes": 1, "rep_locality.movs_wide_bytes": 1,
		},
		"wide fits but stream cannot start": {
			"rep_bytes": 2 << 20, "rep_breakdown.stos_bytes": 2 << 20,
			"rep_locality.stos_wide_bytes": 2 << 20, "rep_locality.stos_stream_bytes": 2 << 20,
		},
	} {
		t.Run(name, func(t *testing.T) {
			var report map[string]any
			if err := json.Unmarshal(raw, &report); err != nil {
				t.Fatal(err)
			}
			for path, value := range edits {
				obj, key := report, path
				if group, field, nested := strings.Cut(path, "."); nested {
					obj, key = report[group].(map[string]any), field
				}
				if value == nil {
					delete(obj, key)
				} else {
					obj[key] = value
				}
			}
			changed, err := json.Marshal(report)
			if err != nil {
				t.Fatal(err)
			}
			reject(t, changed)
		})
	}
}

func TestV15DecoderStream(t *testing.T) {
	samples := v15Samples(t)
	a, b := samples["median/192000/1/0/two_multisets"], samples["jumps/90000/0/1/deque"]
	check := func(stream *V15Decoder, raw []byte) uint64 {
		t.Helper()
		want, err := SimulateV15(raw, 32)
		if err != nil {
			t.Fatal(err)
		}
		if got, err := stream.Simulate(raw, 32); err != nil || !reflect.DeepEqual(got, want) {
			t.Fatalf("stream differs from fresh decoder: %+v, %v", got, err)
		}
		return want.EstimatedCPUNS
	}
	// A valid change of the same length must update the price.
	changed := []byte(strings.Replace(string(b), `"stos_stream_bytes": 2992`, `"stos_stream_bytes": 1992`, 1))
	var d V15Decoder
	check(&d, a)
	check(&d, b)
	if check(&d, b) == check(&d, changed) {
		t.Fatal("changing the stream bytes did not change the estimate")
	}
	check(&d, b)
	check(&d, a)
	for old, replacement := range map[string]string{
		`"signals_observed": 0`:             `"signals_observed": null   `,
		`"target_libc_attested": false`:     `"target_libc_attested": null`,
		`"unchanged_before_after": true`:    `"unchanged_before_after": false`,
		`"trusted_verdict_eligible": false`: `"trusted_verdict_eligible": true`,
		`"installation": {`:                 `"installation": {"unchanged_before_after": true,`,
		`"measurement_contract": {`:         `"measurement_contract": {"version": 1,`,
		`"instructions": 230486382`:         `"instructions": 0`,
		`"locality": {`:                     `"locality": {"version": 1,`,
		`"rep_breakdown": {`:                `"rep_breakdown": {"version": 1,`,
		`"rep_locality": {`:                 `"rep_locality": {"version": 1,`,
		`"parallel_pairs": 0,`:              "",
		`"movs_entries": 0,`:                "",
		`"stos_stream_bytes": 0,`:           "",
		`"parallel_far": 0`:                 `"parallel_far": null`,
		`"movs_bytes": 0`:                   `"movs_bytes": null`,
		`"movs_stream_bytes": 0`:            `"movs_stream_bytes": null`,
		// Change either side of a cross-field check, keeping the other intact.
		`"serial_far": 737`:    `"serial_far": 627`,
		`"bounded_hops": 628`:  `"bounded_hops": 738`,
		`"stos_bytes": 1984`:   `"stos_bytes": 1983`,
		`"rep_bytes": 1984`:    `"rep_bytes": 1983`,
		`"rep_entries": 6`:     `"rep_entries": 5`,
		`"movs_wide_bytes": 0`: `"movs_wide_bytes": 1`,
	} {
		bad := []byte(strings.Replace(string(a), old, replacement, 1))
		// A copied decoder and the original must each reject the changed
		// object, even when its length matches a previously valid object.
		copied := d
		for _, stream := range []*V15Decoder{new(V15Decoder), &copied, &d, &d} {
			if got, err := stream.Simulate(bad, 32); err == nil || !reflect.DeepEqual(got, V15Estimate{}) {
				t.Fatalf("accepted change to %s", old)
			}
		}
		check(&copied, a)
		check(&copied, b)
		check(&d, a)
	}
}
