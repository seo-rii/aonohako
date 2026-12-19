//go:build durante_v15 || durante_v15r1

package durante

import (
	"bufio"
	"bytes"
	"encoding/json"
	"os"
	"path/filepath"
	"reflect"
	"testing"
)

// Feed the same raw files that passed Durante's Rust/Python differential test
// to the production Go collector. Re-encoding the input as JSON would silently
// repair several mutations (invalid UTF-8, duplicate keys, missing newlines).
func TestCollectorDifferentialReplay(t *testing.T) {
	path := os.Getenv("AONOHAKO_TEST_DURANTE_CASES")
	if path == "" {
		t.Skip("set AONOHAKO_TEST_DURANTE_CASES to a successful --export-passed file")
	}
	file, err := os.Open(path)
	if err != nil {
		t.Fatal(err)
	}
	defer file.Close()
	manifest, err := os.ReadFile("../../third_party/durante-" + protocolVendorVersion() + "/UPSTREAM.json")
	if err != nil {
		t.Fatal(err)
	}
	var pin struct{ Files map[string]string }
	if err := json.Unmarshal(manifest, &pin); err != nil {
		t.Fatal(err)
	}
	lines := bufio.NewScanner(file)
	// The producer bounds input to 16 MiB before base64 and output to 1 MiB.
	lines.Buffer(make([]byte, 64<<10), 24<<20)
	var header struct {
		Schema, Cases int
		Seed          int64
		Vectors       string `json:"vectors_sha256"`
	}
	if !lines.Scan() || json.Unmarshal(lines.Bytes(), &header) != nil ||
		header.Schema != 1 || header.Cases < 1 || header.Cases > 10000 ||
		header.Vectors == "" || header.Vectors != pin.Files["tests/protocol_vectors.json"] {
		t.Fatalf("invalid campaign or mismatched protocol vectors (%v)", lines.Err())
	}
	dir := t.TempDir()
	accepted := 0
	for index := 0; index < header.Cases; index++ {
		if !lines.Scan() {
			t.Fatalf("missing case %d (%v)", index, lines.Err())
		}
		var c struct {
			Index               *int    `json:"case_index"`
			RootPID             *uint32 `json:"root_pid"`
			Seed                int64
			Baseline, Operation string
			Files               map[string][]byte
			Report              json.RawMessage
		}
		if err := json.Unmarshal(lines.Bytes(), &c); err != nil || c.Index == nil || *c.Index != index ||
			c.Seed != header.Seed || c.RootPID == nil || len(c.Files) == 0 || len(c.Files) > 257 {
			t.Fatalf("invalid campaign case %d (%v)", index, err)
		}
		for name, data := range c.Files {
			if len(name) > len("process-4294967295.jsonl") || !reportName.MatchString(name) {
				t.Fatalf("invalid filename in case %d", index)
			}
			if err := os.WriteFile(filepath.Join(dir, name), data, 0600); err != nil {
				t.Fatal(err)
			}
		}
		report := CollectDirectory(dir, int(*c.RootPID))
		for name := range c.Files {
			if err := os.Remove(filepath.Join(dir, name)); err != nil {
				t.Fatal(err)
			}
		}
		want := differentialFields(t, c.Report)
		if report.Complete != want["valid"] {
			t.Fatalf("case %d (%s, %s) expected valid=%v, got complete=%t (%s)",
				index, c.Baseline, c.Operation, want["valid"], report.Complete, report.Reason)
		}
		if !report.Complete {
			if report.Reason == "" || report.Instructions != nil || report.REPBytes != nil ||
				report.REPEntries != nil || report.UnsupportedREPEntries != nil || report.REPBreakdown != nil ||
				report.LatencyBound != nil || report.MemoryOperandBytes != nil || report.Locality != nil ||
				report.Activity != nil || report.REPLocality != nil || report.MeterProtection != nil ||
				report.SignalsObserved != 0 || report.Images != 0 || report.Processes != 0 {
				t.Fatalf("invalid case %d leaked totals or has no reason", index)
			}
			continue
		}
		accepted++
		raw, err := json.Marshal(report)
		if err != nil {
			t.Fatal(err)
		}
		got := differentialFields(t, raw)
		got["process_count"], got["image_count"] = got["processes"], got["images"]
		for _, key := range []string{
			"metric", "schema", "scope", "authority", "integrity_verified", "rep_bytes_enabled",
			"complete", "quality", "instructions", "rep_bytes", "rep_entries", "unsupported_rep_entries",
			"rep_breakdown", "latency_bound", "memory_operand_bytes", "locality", "activity", "rep_locality", "meter_protection",
			"process_count", "image_count", "signals_observed", "rep_telemetry_status",
			"disallowed_cpu_features", "cpuid_profile", "measurement_contract",
		} {
			if !reflect.DeepEqual(got[key], want[key]) {
				t.Fatalf("case %d (%s, %s) mismatch in %s, got %v, want %v",
					index, c.Baseline, c.Operation, key, got[key], want[key])
			}
		}
	}
	if lines.Scan() || lines.Err() != nil {
		t.Fatalf("unexpected trailing data or read error (%v)", lines.Err())
	}
	t.Logf("seed %d, accepted %d, rejected %d", header.Seed, accepted, header.Cases-accepted)
}

func differentialFields(t *testing.T, raw []byte) map[string]any {
	t.Helper()
	decoder := json.NewDecoder(bytes.NewReader(raw))
	decoder.UseNumber() // Preserve each uint64, even above 2^53.
	var fields map[string]any
	if err := decoder.Decode(&fields); err != nil {
		t.Fatal(err)
	}
	return fields
}
