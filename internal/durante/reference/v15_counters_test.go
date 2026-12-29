package reference

import (
	"bufio"
	"bytes"
	"encoding/json"
	"fmt"
	"io"
	"os"
	"strings"
	"testing"

	"aonohako/internal/durante"
)

// Test only the price arithmetic on untrusted experimental captures.
// Raw counters carry no worker installation or measurement contract.
// The profile selects the v15 counter invariants.
func checkV15Counters(in io.Reader) (int, error) {
	model, err := frozenV15()
	if err != nil {
		return 0, err
	}
	ceilMS := func(ns uint64) uint64 {
		ms := ns / 1_000_000
		if ns%1_000_000 != 0 {
			ms++
		}
		return ms
	}
	seen := make(map[string]bool)
	scanner := bufio.NewScanner(in)
	for scanner.Scan() {
		// Peek at the case to select the exact field set. The strict
		// decoder below still checks every field, including case.
		raw := scanner.Bytes()
		var header struct {
			Case string `json:"case"`
		}
		if !durante.ValidJSONText(raw) || json.Unmarshal(raw, &header) != nil {
			return len(seen), fmt.Errorf("invalid counter row %d", len(seen)+1)
		}
		name := header.Case
		prefix, _, hasPath := strings.Cut(name, "/")
		checkWorker := false
		switch prefix {
		case "dispatch", "rows", "entry", "origins", "cadence", "index-walk", "record-walk", "table-loop",
			"warm-rows", "row-total", "tree-rows", "loop-rows", "final-rows", "row-holdout", "row-xor-count",
			"row-changes", "row-keyslots", "row-updates", "row-operands", "row-compute", "row-saved", "row-tested",
			"row-tested-pairs", "row-gather", "row-indexed", "row-indexed-baseline", "row-checked", "row-reload",
			"row-ready-clients", "row-terminal", "row-uniform", "row-stride":
			checkWorker = hasPath
		}
		var want, wantWorker, unsupported uint64
		b := durante.REPBreakdown{Version: 1}
		r := durante.Report{
			EngineProfile: "dynamorio-11.3-durante-v15-vm32m", Complete: true,
			REPEnabled: true, REPTelemetryStatus: durante.REPMovsStosOnly,
			REPBreakdown: &b, UnsupportedREPEntries: &unsupported,
		}
		fields := map[string]any{
			"case": &name, "expected_ns": &want, "instructions": &r.Instructions,
			"locality": &r.Locality, "activity": &r.Activity, "rep_locality": &r.REPLocality,
			"movs_bytes": &b.MOVSBytes, "stos_bytes": &b.STOSBytes,
			"movs_entries": &b.MOVSEntries, "stos_entries": &b.STOSEntries,
		}
		if checkWorker {
			fields["expected_worker_ns"] = &wantWorker
		}
		if manifestFields(raw, fields) != nil || strings.TrimSpace(name) == "" || seen[name] ||
			want == 0 || checkWorker && wantWorker == 0 {
			return len(seen), fmt.Errorf("invalid or repeated counter row %d", len(seen)+1)
		}
		// ValidREPTelemetry checks both sums for overflow.
		size, entries := b.MOVSBytes+b.STOSBytes, b.MOVSEntries+b.STOSEntries
		r.REPBytes, r.REPEntries = &size, &entries
		ms, workerMS := ceilMS(want), ceilMS(wantWorker)
		limits := []uint64{ms, ms - 1}
		if checkWorker && workerMS != ms {
			limits = append(limits, workerMS, workerMS-1)
		}
		for _, limit := range limits {
			if limit == 0 {
				continue // Zero disables deadline simulation.
			}
			got, err := model.estimate(&r, limit)
			if err != nil {
				return len(seen), fmt.Errorf("%s: %w", name, err)
			}
			if got.InstallationMatched || got.Authority != durante.Authority || got.TrustedVerdictEligible {
				return len(seen), fmt.Errorf("%s: counters alone are unverified diagnostics", name)
			}
			if got.EstimatedCPUNS != want || got.EstimatedCPUMSCeil != ms ||
				got.SimulatedOverLimit == nil || *got.SimulatedOverLimit != (limit < ms) {
				return len(seen), fmt.Errorf("%s at %d ms: expected %d ns (%d ms), got %d ns (%d ms) or wrong threshold",
					name, limit, want, ms, got.EstimatedCPUNS, got.EstimatedCPUMSCeil)
			}
			p := got.WorkerProjection
			if checkWorker && (p.EstimatedCPUNS != wantWorker || p.EstimatedCPUMSCeil != workerMS ||
				p.SimulatedOverLimit == nil || *p.SimulatedOverLimit != (limit < workerMS)) {
				return len(seen), fmt.Errorf("%s at %d ms: expected worker %d ns (%d ms), got %d ns (%d ms) or wrong threshold",
					name, limit, wantWorker, workerMS, p.EstimatedCPUNS, p.EstimatedCPUMSCeil)
			}
		}
		seen[name] = true
	}
	if err := scanner.Err(); err != nil {
		return len(seen), err
	}
	if len(seen) == 0 {
		return 0, fmt.Errorf("empty counter stream")
	}
	return len(seen), nil
}

func TestV15CounterStream(t *testing.T) {
	const name = "jumps/90000/0/1/deque"
	var r durante.Report
	if err := json.Unmarshal(v15Samples(t)[name], &r); err != nil {
		t.Fatal(err)
	}
	b := r.REPBreakdown
	raw, err := json.Marshal(map[string]any{
		"case": name, "expected_ns": 4_544_680, "instructions": r.Instructions,
		"locality": r.Locality, "activity": r.Activity, "rep_locality": r.REPLocality,
		"movs_bytes": b.MOVSBytes, "stos_bytes": b.STOSBytes,
		"movs_entries": b.MOVSEntries, "stos_entries": b.STOSEntries,
	})
	if err != nil {
		t.Fatal(err)
	}
	if count, err := checkV15Counters(bytes.NewReader(raw)); err != nil || count != 1 {
		t.Fatalf("replayed %d counters: %v", count, err)
	}
	line := string(raw)
	const worker = `{"expected_worker_ns":6087497,`
	// Historical arithmetic feedback only carries the original estimate.
	legacy := strings.Replace(line, name, "feedback/"+name, 1)
	mixed := []string{line, legacy}
	invalid := []string{
		"", line + "\n" + line, line + " {}", `{"case":"other",` + line[1:],
		`{"installation":{},` + line[1:], strings.Replace(line, "4544680", "4544681", 1),
		strings.Replace(line, "4544680", "null", 1), worker + line[1:], worker + legacy[1:],
	}
	// The two clocks round up to 5 and 7 ms, exercising both sides of both deadlines.
	for _, prefix := range []string{
		"dispatch", "rows", "entry", "origins", "cadence", "index-walk", "record-walk", "table-loop",
		"warm-rows", "row-total", "tree-rows", "loop-rows", "final-rows", "row-holdout", "row-xor-count",
		"row-changes", "row-keyslots", "row-updates", "row-operands", "row-compute", "row-saved", "row-tested",
		"row-tested-pairs", "row-gather", "row-indexed", "row-indexed-baseline", "row-checked", "row-reload",
		"row-ready-clients", "row-terminal", "row-uniform", "row-stride",
	} {
		missing := strings.Replace(line, name, prefix+"/unseen/"+name, 1)
		projected := worker + missing[1:]
		mixed = append(mixed, projected)
		invalid = append(invalid, missing, worker+projected[1:],
			strings.Replace(projected, "4544680", "4544681", 1),
			strings.Replace(projected, "6087497", "6087498", 1),
			strings.Replace(projected, "6087497", "null", 1),
			strings.Replace(projected, "6087497", "0", 1),
			strings.Replace(projected, "expected_worker_ns", "EXPECTED_WORKER_NS", 1),
			strings.Replace(projected, prefix+"/unseen/"+name, prefix, 1),
			strings.Replace(projected, prefix+"/", prefix+"-old/", 1),
			strings.Replace(projected, prefix+"/", "other/"+prefix+"/", 1))
	}
	if count, err := checkV15Counters(strings.NewReader(strings.Join(mixed, "\n"))); err != nil || count != len(mixed) {
		t.Fatalf("replayed %d mixed counters: %v", count, err)
	}
	for i, bad := range invalid {
		if _, err := checkV15Counters(strings.NewReader(bad)); err == nil {
			t.Fatalf("accepted invalid or mispriced counter stream %d", i)
		}
	}
}

func TestV15CounterArchives(t *testing.T) {
	path := os.Getenv("AONOHAKO_TEST_DURANTE_COUNTERS")
	if path == "" {
		t.Skip("set AONOHAKO_TEST_DURANTE_COUNTERS to a Durante counter JSONL file")
	}
	f, err := os.Open(path)
	if err != nil {
		t.Fatal(err)
	}
	defer f.Close()
	n, err := checkV15Counters(f)
	if err != nil {
		t.Fatal(err)
	}
	t.Logf("verified %d counter rows", n)
}
