package durante

import (
	"bytes"
	"context"
	"encoding/json"
	"math"
	"os"
	"path/filepath"
	"reflect"
	"strings"
	"testing"
)

func TestLocalityReport(t *testing.T) {
	legacy := collectREPRows(t, basicTree())
	wire, err := json.Marshal(legacy)
	if err != nil || !legacy.Complete || !legacy.ValidSampleCounters() || strings.Contains(string(wire), "locality") {
		t.Fatalf("legacy report acquired locality: %s, %v", wire, err)
	}
	const zero = `{"version":1,"serial_pairs":0,"serial_far":0,"parallel_pairs":0,"parallel_far":0}`
	const profile = `"engine_profile":"` + engineProfileV15 + `",`
	const raw = `{` + profile + `"complete":true,"signals_observed":0,"quality":"uninterrupted","instructions":10,"locality":` + zero + `}`
	var report Report
	if err := json.Unmarshal([]byte(raw), &report); err != nil || !report.ValidSampleCounters() ||
		report.Locality == nil || *report.Locality != (Locality{Version: 1}) {
		t.Fatalf("measured zero: %+v, %v", report, err)
	}
	wire, err = json.Marshal(report)
	var roundTrip Report
	if err != nil || json.Unmarshal(wire, &roundTrip) != nil || roundTrip.Locality == nil || *roundTrip.Locality != *report.Locality {
		t.Fatalf("measured zero lost on the wire: %s, %v", wire, err)
	}
	stopped := report.WithoutTotals("stopped")
	if stopped.Locality != nil || !stopped.ValidUnavailableResult() {
		t.Fatal("stopped report retained locality")
	}
	stopped.Locality = report.Locality
	if stopped.ValidUnavailableResult() {
		t.Fatal("unavailable report accepted locality totals")
	}
	for _, tc := range []struct{ from, to string }{
		{profile, ""},
		{engineProfileV15, engineProfileV14},
		{`"engine_profile"`, `"ENGINE_PROFILE"`},
		{`"complete":true`, `"complete":false`},
		{`"complete":true`, `"complete":false,"COMPLETE":true`},
		{`"signals_observed":0,`, ""},
		{`"signals_observed":0`, `"signals_observed":null`},
		{`"signals_observed":0`, `"signals_observed":1,"SIGNALS_OBSERVED":0`},
		{`"signals_observed":0`, `"signals_observed":1`},
		{`"quality":"uninterrupted",`, ""},
		{`"quality":"uninterrupted"`, `"quality":null`},
		{`"quality":"uninterrupted"`, `"quality":"signals_observed","QUALITY":"uninterrupted"`},
		{`"quality":"uninterrupted"`, `"quality":"signals_observed"`},
		{`"instructions":10,`, ""},
		{`"instructions":10`, `"instructions":0`},
		{`"instructions"`, `"INSTRUCTIONS"`},
		{`"locality"`, `"LOCALITY"`},
		{`"locality"`, `"latency_bound":{"version":1,"cycles_x16":40},"locality"`},
		{zero, "null"},
		{`"version":1`, `"version":2`},
		{`"serial_pairs":0,`, ""},
		{`"serial_pairs":0`, `"serial_pairs":0,"serial_pairs":1`},
		{`"serial_far":0`, `"serial_far":1`},
		{`"parallel_far":0`, `"parallel_far":1`},
		{`"parallel_far":0`, `"parallel_far":null`},
		{`"parallel_far":0`, `"parallel_far":0,"extra":0`},
		{`"parallel_pairs":0`, `"parallel_pairs":18446744073709551616`},
		{`"parallel_pairs":0`, `"parallel_pairs":-1`},
		{`"parallel_pairs"`, `"PARALLEL_PAIRS"`},
	} {
		input := strings.Replace(raw, tc.from, tc.to, 1)
		if err := json.Unmarshal([]byte(input), &report); err == nil {
			t.Errorf("accepted invalid locality report %s", input)
		}
	}
}

func TestLocalityHasNoTimeWeight(t *testing.T) {
	r := timeReportFixture(100000, 0)
	p := timePolicyFixture()
	before, err := p.Estimate(p.RuntimeID, r)
	if err != nil {
		t.Fatal(err)
	}
	r.Locality = &Locality{Version: 1, SerialPairs: 10, SerialFar: 10, ParallelPairs: 12, ParallelFar: 1}
	if EngineProfile != engineProfileV15 && EngineProfile != engineProfileV15R1 {
		if _, err := p.Estimate(p.RuntimeID, r); err == nil {
			t.Fatal("older worker accepted locality")
		}
		return
	}
	if after, err := p.Estimate(p.RuntimeID, r); err != nil || before != after {
		t.Fatalf("locality changed an estimate: %+v, %+v, %v", before, after, err)
	}
	r.Activity = &Activity{Version: 1, Blocks: 7, BranchPairs: 6, Changes: 5, ExcessX4: 889}
	if after, err := p.Estimate(p.RuntimeID, r); err != nil || before != after {
		t.Fatalf("activity changed an estimate: %+v, %+v, %v", before, after, err)
	}
	r.Activity.ExcessX4++
	if e := r.TimeConversionEligibility(TimeMethod); e.Eligible || len(e.ReasonCodes) != 1 ||
		e.ReasonCodes[0] != TimeReportContractMismatch {
		t.Fatalf("accepted malformed in-memory activity: %+v", e)
	}
	r.Activity = nil
	r.Locality.SerialFar++
	if e := r.TimeConversionEligibility(TimeMethod); e.Eligible || len(e.ReasonCodes) != 1 ||
		e.ReasonCodes[0] != TimeReportContractMismatch {
		t.Fatalf("accepted malformed in-memory counters: %+v", e)
	}
}

func TestSessionLocalityRequiresV15(t *testing.T) {
	root := t.TempDir()
	cfg, err := ParseConfig("cpp", runtimeInstallationFixture(t, root), runtimeClientFixture(t, root), DispatchDefault)
	if err != nil {
		t.Fatal(err)
	}
	session, err := Prepare(context.Background(), root, cfg, "CPP20", os.Geteuid(), os.Getegid())
	if err != nil {
		t.Fatal(err)
	}
	s := start(10, "10-1", "initial", 0, "")
	e := withLocality(end(s, 2, 10), 0, 0, 0, 0)
	s.LocalityVersion = repCount(1)
	var stream strings.Builder
	encoder := json.NewEncoder(&stream)
	for _, row := range []event{s, e} {
		if err := encoder.Encode(row); err != nil {
			t.Fatal(err)
		}
	}
	if err := os.WriteFile(filepath.Join(session.dir, "process-10.jsonl"), []byte(stream.String()), 0600); err != nil {
		t.Fatal(err)
	}
	report := session.Collect(10)
	if EngineProfile == engineProfileV15 || EngineProfile == engineProfileV15R1 {
		if !report.Complete || report.Locality == nil || !report.ValidSampleCounters() || !report.ValidInstallationIdentity() {
			t.Fatalf("v15 lost its locality observation: %+v", report)
		}
	} else if !report.ValidUnavailableResult() {
		t.Fatalf("old worker attributed locality to %s: %+v", EngineProfile, report)
	}
}

func TestProtectedStreamCannotBePublishedAsOrdinary(t *testing.T) {
	tree := basicTree()
	tree[10][0].MeterProtectionVersion = repCount(1)
	if r := collectREPRows(t, tree); !r.ValidUnavailableResult() {
		t.Fatalf("mixed protection: %+v", r)
	}
	tree[20][0].MeterProtectionVersion = repCount(1)
	r := collectREPRows(t, tree)
	if !r.Complete || r.MeterProtection == nil || r.MeterProtection.Version != 1 ||
		r.IntegrityVerified == nil || *r.IntegrityVerified || r.TimeConversionEligibility(TimeMethod).Eligible {
		t.Fatalf("incorrect protection receipt: %+v", r)
	}
	wire, err := json.Marshal(r)
	if err != nil || !bytes.Contains(wire, []byte(`"meter_protection":{"version":1}`)) {
		t.Fatalf("missing meter receipt: %s, %v", wire, err)
	}
	for _, key := range []string{"meter_protection", "Meter_Protection", "meter_protection_requested",
		"meter_protection_version", "Meter_Protection_Version", "vector", "Vector"} {
		if err := json.Unmarshal(bytes.Replace(wire, []byte("meter_protection"), []byte(key), 1), &Report{}); err == nil {
			t.Fatalf("remote worker accepted %s", key)
		}
	}
	root := t.TempDir()
	cfg, err := ParseConfig("cpp", runtimeInstallationFixture(t, root), runtimeClientFixture(t, root), DispatchDefault)
	if err != nil {
		t.Fatal(err)
	}
	session, err := Prepare(context.Background(), root, cfg, "CPP20", os.Geteuid(), os.Getegid())
	if err != nil {
		t.Fatal(err)
	}
	var stream bytes.Buffer
	for _, row := range []event{tree[10][0], end(start(10, "10-1", "initial", 0, ""), 2, 10)} {
		if err := json.NewEncoder(&stream).Encode(row); err != nil {
			t.Fatal(err)
		}
	}
	if err := os.WriteFile(filepath.Join(session.dir, "process-10.jsonl"), stream.Bytes(), 0600); err != nil {
		t.Fatal(err)
	}
	if report := session.Collect(10); !report.ValidUnavailableResult() || !strings.Contains(report.Reason, "meter protection") {
		t.Fatalf("local worker accepted an unrequested mode: %+v", report)
	}
}

func TestLocalityEventFields(t *testing.T) {
	s := start(10, "10-1", "initial", 0, "")
	e := end(s, 2, 10)
	for _, tc := range []struct {
		row   event
		field string
	}{
		{s, `"locality_version":2`},
		{s, `"locality_version":null`},
		{s, `"locality_version":1,"latency_bound_version":1`},
		{s, `"locality_version":1,"meter_protection_version":1`},
		{s, `"locality_version":1,"meter_protection_version":null`},
		{s, `"meter_protection_version":2`},
		{s, `"meter_protection_version":true`},
		{e, `"meter_protection_version":1`},
		{e, `"vector":"abc"`},
		{s, `"locality_serial_pairs":0`},
		{e, `"locality_version":1`},
		{e, `"locality_serial_far":null`},
		{e, `"locality_parallel_pairs":-1`},
		{e, `"locality_parallel_pairs":18446744073709551616`},
		{e, `"locality_serial_pairs":1.0`},
		{e, `"locality_serial_pairs":0,"locality_serial_pairs":1`},
		{basicTree()[10][1], `"locality_parallel_far":0`},
		{s, `"activity_version":1`},
		{s, `"activity_version":2`},
		{s, `"locality_version":1,"activity_version":0`},
		{s, `"locality_version":1,"activity_version":3`},
		{s, `"locality_version":1,"activity_version":null`},
		{s, `"locality_version":1,"activity_version":1,"activity_blocks":0`},
		{s, `"locality_version":1,"activity_version":2,"activity_periodic_changes":0`},
		{s, `"locality_version":1,"activity_version":2,"activity_write_evictions":0`},
		{s, `"locality_version":1,"activity_version":2,"activity_load_delay_x4":0`},
		{s, `"locality_version":1,"activity_version":2,"activity_overlapped_divides":0`},
		{s, `"locality_version":1,"activity_version":2,"activity_bounded_hops":0`},
		{s, `"activity_pressure_x128":0`},
		{e, `"activity_version":1`},
		{e, `"activity_version":2`},
		{e, `"activity_periodic_changes":null`},
		{activityTree()[20][1], `"activity_periodic_changes":null`},
		{e, `"activity_periodic_changes":false`},
		{e, `"activity_periodic_changes":1.0`},
		{e, `"activity_periodic_changes":-0`},
		{e, `"activity_periodic_changes":18446744073709551616`},
		{e, `"activity_periodic_changes":0,"activity_periodic_changes":1`},
		{basicTree()[10][1], `"activity_periodic_changes":0`},
		{e, `"activity_write_evictions":null`},
		{activityTree()[20][1], `"activity_write_evictions":null`},
		{e, `"activity_write_evictions":false`},
		{e, `"activity_write_evictions":1.0`},
		{e, `"activity_write_evictions":-0`},
		{e, `"activity_write_evictions":18446744073709551616`},
		{e, `"activity_write_evictions":0,"activity_write_evictions":1`},
		{basicTree()[10][1], `"activity_write_evictions":0`},
		{e, `"activity_load_delay_x4":null`},
		{activityTree()[20][1], `"activity_load_delay_x4":null`},
		{e, `"activity_load_delay_x4":false`},
		{e, `"activity_load_delay_x4":1.0`},
		{e, `"activity_load_delay_x4":-0`},
		{e, `"activity_load_delay_x4":18446744073709551616`},
		{e, `"activity_load_delay_x4":0,"activity_load_delay_x4":1`},
		{basicTree()[10][1], `"activity_load_delay_x4":0`},
		{e, `"activity_overlapped_divides":null`},
		{activityTree()[20][1], `"activity_overlapped_divides":null`},
		{e, `"activity_overlapped_divides":false`},
		{e, `"activity_overlapped_divides":1.0`},
		{e, `"activity_overlapped_divides":-0`},
		{e, `"activity_overlapped_divides":18446744073709551616`},
		{e, `"activity_overlapped_divides":0,"activity_overlapped_divides":1`},
		{basicTree()[10][1], `"activity_overlapped_divides":0`},
		{e, `"activity_bounded_hops":null`},
		{activityTree()[20][1], `"activity_bounded_hops":null`},
		{e, `"activity_bounded_hops":false`},
		{e, `"activity_bounded_hops":1.0`},
		{e, `"activity_bounded_hops":-0`},
		{e, `"activity_bounded_hops":18446744073709551616`},
		{e, `"activity_bounded_hops":0,"activity_bounded_hops":1`},
		{basicTree()[10][1], `"activity_bounded_hops":0`},
		{e, `"activity_addresses":null`},
		{e, `"activity_changes":-1`},
		{e, `"activity_excess_x4":18446744073709551616`},
		{e, `"activity_pressure_x128":null`},
		{e, `"activity_pressure_x128":18446744073709551616`},
		{e, `"activity_divides":1.0`},
		{e, `"activity_indirect":1,"activity_indirect":2`},
		{basicTree()[10][1], `"activity_regions":0`},
	} {
		raw, err := json.Marshal(tc.row)
		if err != nil {
			t.Fatal(err)
		}
		if _, err := decodeEvent([]byte(strings.TrimSuffix(string(raw), "}") + "," + tc.field + "}")); err == nil {
			t.Errorf("accepted %s on %s", tc.field, tc.row.Event)
		}
	}
	raw, err := json.Marshal(e)
	if err != nil {
		t.Fatal(err)
	}
	aliased := strings.TrimSuffix(string(raw), "}") + `,"locality_serial_far":1,"LOCALITY_SERIAL_FAR":2,"LOCALITY_PARALLEL_FAR":3}`
	row, err := decodeEvent([]byte(aliased))
	if err != nil || row.LocalitySerialFar == nil || *row.LocalitySerialFar != 1 || row.LocalityParallelFar != nil {
		t.Fatalf("aliased fields changed locality: %+v, %v", row, err)
	}
	aliased = strings.TrimSuffix(string(raw), "}") + `,"activity_blocks":1,"ACTIVITY_BLOCKS":2,"ACTIVITY_REGIONS":3,` +
		`"ACTIVITY_PRESSURE_X128":4,"ACTIVITY_PERIODIC_CHANGES":5,"ACTIVITY_WRITE_EVICTIONS":6,` +
		`"ACTIVITY_LOAD_DELAY_X4":7,"ACTIVITY_OVERLAPPED_DIVIDES":8,"ACTIVITY_BOUNDED_HOPS":9}`
	row, err = decodeEvent([]byte(aliased))
	if err != nil || row.ActivityBlocks == nil || *row.ActivityBlocks != 1 || row.ActivityRegions != nil ||
		row.ActivityPressureX128 != nil || row.ActivityPeriodicChanges != nil || row.ActivityWriteEvictions != nil ||
		row.ActivityLoadDelayX4 != nil || row.ActivityOverlappedDivides != nil || row.ActivityBoundedHops != nil {
		t.Fatalf("aliased fields changed activity: %+v, %v", row, err)
	}
}

func withLocality(row event, serial, serialFar, parallel, parallelFar uint64) event {
	row.LocalitySerialPairs, row.LocalitySerialFar = &serial, &serialFar
	row.LocalityParallelPairs, row.LocalityParallelFar = &parallel, &parallelFar
	return row
}

func localityTree() map[int][]event {
	rows := detailedREPTree()
	for _, stream := range rows {
		for i := range stream {
			if stream[i].Event == "start" {
				stream[i].LocalityVersion = repCount(1)
			}
		}
	}
	rows[10][2] = withLocality(rows[10][2], 7, 3, 6, 1)
	rows[20][1] = withLocality(rows[20][1], 1, 1, 0, 0)
	rows[20][3] = withLocality(rows[20][3], 3, 1, 4, 1)
	return rows
}

func TestLocalityForkExec(t *testing.T) {
	r := collectREPRows(t, localityTree())
	r.EngineProfile = engineProfileV15
	want := Locality{Version: 1, SerialPairs: 11, SerialFar: 5, ParallelPairs: 10, ParallelFar: 2}
	if !r.Complete || !r.ValidSampleCounters() || r.Processes != 2 || r.Images != 3 || r.Locality == nil || *r.Locality != want {
		t.Fatalf("incorrect fork/exec totals: %+v, locality=%+v", r, r.Locality)
	}
	for name, edit := range map[string]func(map[int][]event){
		"mixed root":                      func(m map[int][]event) { m[10][0].LocalityVersion = nil },
		"mixed fork":                      func(m map[int][]event) { m[20][0].LocalityVersion = nil },
		"mixed exec":                      func(m map[int][]event) { m[20][2].LocalityVersion = nil },
		"missing serial pairs":            func(m map[int][]event) { m[20][1].LocalitySerialPairs = nil },
		"missing serial far":              func(m map[int][]event) { m[10][2].LocalitySerialFar = nil },
		"missing zero parallel pairs":     func(m map[int][]event) { m[20][1].LocalityParallelPairs = nil },
		"missing zero parallel far":       func(m map[int][]event) { m[20][1].LocalityParallelFar = nil },
		"bad serial before aggregation":   func(m map[int][]event) { m[20][1].LocalitySerialFar = repCount(2) },
		"bad parallel before aggregation": func(m map[int][]event) { m[20][1].LocalityParallelFar = repCount(1) },
		"serial overflow":                 func(m map[int][]event) { m[20][3].LocalitySerialPairs = repCount(math.MaxUint64) },
		"parallel overflow":               func(m map[int][]event) { m[20][3].LocalityParallelPairs = repCount(math.MaxUint64) },
		"unadvertised": func(m map[int][]event) {
			m[10][0].LocalityVersion, m[20][0].LocalityVersion, m[20][2].LocalityVersion = nil, nil, nil
		},
	} {
		t.Run(name, func(t *testing.T) {
			rows := localityTree()
			edit(rows)
			r := collectREPRows(t, rows)
			if !r.ValidUnavailableResult() || r.Locality != nil {
				t.Fatalf("invalid tree retained totals: %+v", r)
			}
		})
	}
}

func TestLocalityFailedExecDiscardsCheckpoint(t *testing.T) {
	s := start(10, "10-1", "initial", 0, "")
	checkpoint := end(s, 2, 50)
	checkpoint.Event, checkpoint.ExitSeen = "exec_attempt", false
	failed := next(s, 3, "exec_failed")
	failed.Syscall, failed.Result = 59, -2
	final := withLocality(end(s, 4, 100), math.MaxUint64, math.MaxUint64, 2, 1)
	s.LocalityVersion = repCount(1)
	for _, attempt := range []event{checkpoint, withLocality(checkpoint, 1, 0, 1, 1), withLocality(checkpoint, 0, 1, 0, 1)} {
		r := collectREPRows(t, map[int][]event{10: {s, attempt, failed, final}})
		if !r.Complete || r.Images != 1 || r.Locality == nil || r.Locality.SerialPairs != math.MaxUint64 ||
			r.Locality.SerialFar != math.MaxUint64 || r.Locality.ParallelPairs != 2 || r.Locality.ParallelFar != 1 {
			t.Fatalf("failed checkpoint affected locality: %+v", r)
		}
	}
}

func withActivity(row event, a Activity) event {
	row.ActivityBlocks, row.ActivityBranchPairs, row.ActivityChanges = &a.Blocks, &a.BranchPairs, &a.Changes
	row.ActivityPeriodicChanges, row.ActivityWriteEvictions, row.ActivityLoadDelayX4 = a.PeriodicChanges, a.WriteEvictions, a.LoadDelayX4
	row.ActivityOverlappedDivides, row.ActivityBoundedHops = a.OverlappedDivides, a.BoundedHops
	row.ActivityDivides, row.ActivityIndirect, row.ActivityExcessX4 = &a.Divides, &a.Indirect, &a.ExcessX4
	row.ActivityAddresses, row.ActivityRegions = &a.Addresses, &a.Regions
	row.ActivityPressureX128 = &a.PressureX128
	return row
}

func activityTree() map[int][]event {
	rows := localityTree()
	for _, stream := range rows {
		for i := range stream {
			if stream[i].Event == "start" {
				stream[i].ActivityVersion = repCount(1)
			}
		}
	}
	rows[10][2] = withActivity(rows[10][2], Activity{Blocks: 20, BranchPairs: 8, Changes: 1,
		Divides: 13, Indirect: 15, ExcessX4: 240, Addresses: 12, Regions: 11, PressureX128: 731})
	rows[20][1] = withActivity(rows[20][1], Activity{Blocks: 2, BranchPairs: 1, Changes: 1,
		Divides: 3, Indirect: 6, ExcessX4: 254, Addresses: 2, Regions: 1, PressureX128: 4096})
	rows[20][3] = withActivity(rows[20][3], Activity{})
	return rows
}

func TestActivityReport(t *testing.T) {
	r := collectREPRows(t, localityTree())
	r.EngineProfile = engineProfileV15
	wire, err := json.Marshal(r)
	if err != nil || !r.Complete || !r.ValidSampleCounters() || r.Activity != nil || strings.Contains(string(wire), "activity") {
		t.Fatalf("locality-only report acquired activity: %s, %v", wire, err)
	}
	const locality = `"locality":{"version":1,"serial_pairs":0,"serial_far":0,"parallel_pairs":0,"parallel_far":0},`
	const zero = `{"version":1,"blocks":0,"branch_pairs":0,"changes":0,"divides":0,"indirect":0,"excess_x4":0,"addresses":0,"regions":0,"pressure_x128":0}`
	const raw = `{"engine_profile":"` + engineProfileV15 + `","complete":true,"signals_observed":0,"quality":"uninterrupted","instructions":1,` + locality + `"activity":` + zero + `}`
	if err := json.Unmarshal([]byte(raw), &r); err != nil || !r.ValidSampleCounters() || r.Activity == nil || *r.Activity != (Activity{Version: 1}) {
		t.Fatalf("measured zero: %+v, %v", r.Activity, err)
	}
	stopped := r.WithoutTotals("stopped")
	if stopped.Activity != nil || !stopped.ValidUnavailableResult() {
		t.Fatal("stopped report retained activity")
	}
	stopped.Activity = r.Activity
	if stopped.ValidUnavailableResult() || stopped.ValidSampleCounters() {
		t.Fatal("accepted activity without locality")
	}
	for _, tc := range []struct{ from, to string }{
		{locality, ""}, {engineProfileV15, engineProfileV14}, {zero, "null"},
		{`"activity"`, `"ACTIVITY"`}, {`"activity"`, `"activity":` + zero + `,"activity"`},
		{zero, strings.Replace(zero, `"version":1`, `"version":2`, 1)},
		{`"blocks":0`, `"blocks":0,"blocks":1`}, {`"changes":0`, `"CHANGES":0`},
		{`"addresses":0`, `"addresses":0,"extra":1`}, {`"regions":0`, `"regions":null`},
		{`"excess_x4":0`, `"excess_x4":18446744073709551616`}, {`"divides":0`, `"divides":-1`},
		{`"divides":0`, `"divides":0,"overlapped_divides":0`},
		{`"divides":0`, `"divides":0,"bounded_hops":0`},
		{`"pressure_x128":0`, `"pressure_x128":null`}, {`"pressure_x128":0`, `"pressure_x128":1`},
		{`"pressure_x128":0`, `"pressure_x128":0,"pressure_x128":0`}, {`"pressure_x128":0`, `"PRESSURE_X128":0`},
	} {
		input := strings.Replace(raw, tc.from, tc.to, 1)
		if err := json.Unmarshal([]byte(input), &r); err == nil {
			t.Errorf("accepted invalid activity: %s", input)
		}
	}
	terminal, err := json.Marshal(activityTree()[20][3])
	if err != nil {
		t.Fatal(err)
	}
	for _, key := range []string{"blocks", "branch_pairs", "changes", "divides", "indirect", "excess_x4", "addresses", "regions", "pressure_x128"} {
		input := strings.Replace(raw, `,"`+key+`":0`, "", 1)
		if err := json.Unmarshal([]byte(input), &r); err == nil {
			t.Errorf("report accepted absent %s as zero", key)
		}
		input = strings.Replace(string(terminal), `,"activity_`+key+`":0`, "", 1)
		row, err := decodeEvent([]byte(input))
		totals := Activity{Version: 1}
		if err != nil || totals.addTerminal(&row) == nil {
			t.Errorf("missing terminal %s was not checked at selection: %v", key, err)
		}
	}
}

func TestActivityV2Wire(t *testing.T) {
	const periodic = `,"periodic_changes":0`
	const evictions = `,"write_evictions":0`
	const delay = `,"load_delay_x4":0`
	const overlap = `,"overlapped_divides":0`
	const hops = `,"bounded_hops":0`
	const additions = periodic + evictions + delay + overlap + hops
	const zero = `{"version":2,"blocks":0,"branch_pairs":0,"changes":0` + additions +
		`,"divides":0,"indirect":0,"excess_x4":0,"addresses":0,"regions":0,"pressure_x128":0}`
	var a Activity
	if err := json.Unmarshal([]byte(zero), &a); err != nil || !a.valid() {
		t.Fatalf("invalid measured zero: %+v, %v", a, err)
	}
	wire, err := json.Marshal(a)
	if err != nil || !bytes.Contains(wire, []byte(additions)) {
		t.Fatalf("lost explicit v2 zeros: %s, %v", wire, err)
	}
	for _, tc := range []struct{ from, to string }{
		{periodic, ""}, {`"version":2`, `"version":1`}, {`"version":2`, `"version":3`},
		{periodic, periodic + periodic}, {periodic, `,"PERIODIC_CHANGES":0`},
		{periodic, `,"periodic_changes":null`}, {periodic, `,"periodic_changes":1`},
		{periodic, `,"periodic_changes":false`}, {periodic, `,"periodic_changes":1.0`},
		{periodic, `,"periodic_changes":-1`}, {periodic, `,"periodic_changes":18446744073709551616`},
		{evictions, ""}, {evictions, evictions + evictions}, {evictions, `,"WRITE_EVICTIONS":0`},
		{evictions, `,"write_evictions":null`}, {evictions, `,"write_evictions":1`},
		{evictions, `,"write_evictions":false`}, {evictions, `,"write_evictions":1.0`},
		{evictions, `,"write_evictions":-1`}, {evictions, `,"write_evictions":18446744073709551616`},
		{delay, ""}, {delay, delay + delay}, {delay, `,"LOAD_DELAY_X4":0`},
		{delay, `,"load_delay_x4":null`}, {delay, `,"load_delay_x4":1`},
		{delay, `,"load_delay_x4":false`}, {delay, `,"load_delay_x4":1.0`},
		{delay, `,"load_delay_x4":-1`}, {delay, `,"load_delay_x4":18446744073709551616`},
		{overlap, ""}, {overlap, overlap + overlap}, {overlap, `,"OVERLAPPED_DIVIDES":0`},
		{overlap, `,"overlapped_divides":null`}, {overlap, `,"overlapped_divides":1`},
		{overlap, `,"overlapped_divides":false`}, {overlap, `,"overlapped_divides":1.0`},
		{overlap, `,"overlapped_divides":-1`}, {overlap, `,"overlapped_divides":18446744073709551616`},
		{hops, ""}, {hops, hops + hops}, {hops, `,"BOUNDED_HOPS":0`},
		{hops, `,"bounded_hops":null`}, {hops, `,"bounded_hops":1`},
		{hops, `,"bounded_hops":false`}, {hops, `,"bounded_hops":1.0`},
		{hops, `,"bounded_hops":-1`}, {hops, `,"bounded_hops":18446744073709551616`},
		{`,"pressure_x128":0`, ""},
	} {
		input := strings.Replace(zero, tc.from, tc.to, 1)
		if err := json.Unmarshal([]byte(input), &a); err == nil {
			t.Errorf("accepted invalid activity: %s", input)
		}
	}
	legacy := strings.Replace(strings.Replace(zero, additions, "", 1), `"version":2`, `"version":1`, 1)
	if err := json.Unmarshal([]byte(legacy), &a); err != nil || a != (Activity{Version: 1}) {
		t.Fatalf("stale v2 counters after v1 decode: %+v, %v", a, err)
	}
}

func TestActivityForkExec(t *testing.T) {
	r := collectREPRows(t, activityTree())
	r.EngineProfile = engineProfileV15
	want := Activity{Version: 1, Blocks: 22, BranchPairs: 9, Changes: 2, Divides: 16,
		Indirect: 21, ExcessX4: 494, Addresses: 14, Regions: 12, PressureX128: 4827}
	if !r.Complete || !r.ValidSampleCounters() || r.Images != 3 || r.Activity == nil || *r.Activity != want {
		t.Fatalf("incorrect activity totals: %+v, activity=%+v", r, r.Activity)
	}
	for name, edit := range map[string]func(map[int][]event){
		"mixed root":                  func(m map[int][]event) { m[10][0].ActivityVersion = nil },
		"mixed fork":                  func(m map[int][]event) { m[20][0].ActivityVersion = nil },
		"mixed exec":                  func(m map[int][]event) { m[20][2].ActivityVersion = nil },
		"missing checkpoint count":    func(m map[int][]event) { m[20][1].ActivityChanges = nil },
		"missing checkpoint pressure": func(m map[int][]event) { m[20][1].ActivityPressureX128 = nil },
		"unadvertised": func(m map[int][]event) {
			m[10][0].ActivityVersion, m[20][0].ActivityVersion, m[20][2].ActivityVersion = nil, nil, nil
		},
		// Each invalid checkpoint below would fit the bounds after summation.
		"changes":        func(m map[int][]event) { m[20][1].ActivityChanges = repCount(2) },
		"branch pairs":   func(m map[int][]event) { m[20][1].ActivityBranchPairs = repCount(3) },
		"divides":        func(m map[int][]event) { m[20][1].ActivityDivides = repCount(7) },
		"indirect":       func(m map[int][]event) { m[20][1].ActivityIndirect = repCount(7) },
		"excess":         func(m map[int][]event) { m[20][1].ActivityExcessX4 = repCount(255) },
		"addresses":      func(m map[int][]event) { m[20][1].ActivityAddresses = repCount(3) },
		"regions":        func(m map[int][]event) { m[20][1].ActivityRegions = repCount(3) },
		"pressure":       func(m map[int][]event) { m[20][1].ActivityPressureX128 = repCount(4097) },
		"block overflow": func(m map[int][]event) { m[20][3].ActivityBlocks = repCount(math.MaxUint64) },
		"divide overflow": func(m map[int][]event) {
			m[20][3] = withActivity(m[20][3], Activity{Blocks: math.MaxUint64 / 3, Divides: math.MaxUint64})
		},
		"indirect overflow": func(m map[int][]event) {
			m[20][3] = withActivity(m[20][3], Activity{Blocks: math.MaxUint64 / 3, Indirect: math.MaxUint64})
		},
		"excess overflow": func(m map[int][]event) {
			m[20][3] = withActivity(m[20][3], Activity{Blocks: math.MaxUint64/127 + 1, ExcessX4: math.MaxUint64})
		},
		"pressure overflow": func(m map[int][]event) {
			m[20][3] = withActivity(m[20][3], Activity{Blocks: math.MaxUint64/2048 + 1, PressureX128: math.MaxUint64})
		},
	} {
		t.Run(name, func(t *testing.T) {
			rows := activityTree()
			edit(rows)
			if got := collectREPRows(t, rows); !got.ValidUnavailableResult() {
				t.Fatalf("invalid tree retained totals: %+v", got)
			}
		})
	}
}

func withActivityV2(rows map[int][]event) map[int][]event {
	for _, stream := range rows {
		for i := range stream {
			row := &stream[i]
			if row.Event == "start" {
				row.ActivityVersion = repCount(2)
			} else if row.ActivityChanges != nil {
				row.ActivityPeriodicChanges = repCount(*row.ActivityChanges)
				row.ActivityWriteEvictions = repCount(0)
				row.ActivityLoadDelayX4 = repCount(0)
				row.ActivityOverlappedDivides = repCount(0)
				row.ActivityBoundedHops = repCount(0)
			}
		}
	}
	rows[10][2].ActivityChanges = repCount(4)
	rows[10][2].ActivityWriteEvictions = repCount(3)
	rows[10][2].ActivityLoadDelayX4 = repCount(17)
	rows[10][2].ActivityOverlappedDivides = repCount(5)
	rows[10][2].ActivityBoundedHops = repCount(2)
	rows[20][1].ActivityAddresses, rows[20][1].ActivityWriteEvictions = repCount(1), repCount(1)
	rows[20][1].ActivityLoadDelayX4 = repCount(4096)
	rows[20][1].ActivityOverlappedDivides = repCount(3)
	rows[20][1].ActivityBoundedHops = repCount(1)
	return rows
}

func TestActivityV2ForkExec(t *testing.T) {
	for _, rows := range []map[int][]event{activityTree(), repLocalityTree()} {
		r := collectREPRows(t, withActivityV2(rows))
		r.EngineProfile = engineProfileV15
		if !r.Complete || !r.ValidSampleCounters() || r.Images != 3 || r.Activity == nil ||
			r.Activity.Version != 2 || r.Activity.Changes != 5 || r.Activity.PeriodicChanges == nil ||
			*r.Activity.PeriodicChanges != 2 || r.Activity.WriteEvictions == nil || *r.Activity.WriteEvictions != 4 ||
			r.Activity.LoadDelayX4 == nil || *r.Activity.LoadDelayX4 != 4113 ||
			r.Activity.Divides != 16 || r.Activity.OverlappedDivides == nil || *r.Activity.OverlappedDivides != 8 ||
			r.Activity.BoundedHops == nil || *r.Activity.BoundedHops != 3 ||
			(r.REPLocality != nil) != (rows[10][0].REPLocalityVersion != nil) {
			t.Fatalf("incorrect activity v2 totals: %+v, %+v", r, r.Activity)
		}
		wire, err := json.Marshal(r)
		if err != nil {
			t.Fatal(err)
		}
		var decoded Report
		if err := json.Unmarshal(wire, &decoded); err != nil || !reflect.DeepEqual(r.Activity, decoded.Activity) {
			t.Fatalf("activity v2 round trip: %+v, %v", decoded.Activity, err)
		}
	}
	for name, edit := range map[string]func(map[int][]event){
		"mixed root":              func(m map[int][]event) { m[10][0].ActivityVersion = repCount(1) },
		"mixed fork":              func(m map[int][]event) { m[20][0].ActivityVersion = repCount(1) },
		"mixed exec":              func(m map[int][]event) { m[20][2].ActivityVersion = repCount(1) },
		"missing exec count":      func(m map[int][]event) { m[20][1].ActivityPeriodicChanges = nil },
		"missing final zero":      func(m map[int][]event) { m[20][3].ActivityPeriodicChanges = nil },
		"missing exec evictions":  func(m map[int][]event) { m[20][1].ActivityWriteEvictions = nil },
		"missing final evictions": func(m map[int][]event) { m[20][3].ActivityWriteEvictions = nil },
		"missing exec delay":      func(m map[int][]event) { m[20][1].ActivityLoadDelayX4 = nil },
		"missing final delay":     func(m map[int][]event) { m[20][3].ActivityLoadDelayX4 = nil },
		"missing exec overlap":    func(m map[int][]event) { m[20][1].ActivityOverlappedDivides = nil },
		"missing final overlap":   func(m map[int][]event) { m[20][3].ActivityOverlappedDivides = nil },
		"missing exec hops":       func(m map[int][]event) { m[20][1].ActivityBoundedHops = nil },
		"missing final hops":      func(m map[int][]event) { m[20][3].ActivityBoundedHops = nil },
		"missing pressure":        func(m map[int][]event) { m[20][3].ActivityPressureX128 = nil },
		// Each aggregate would fit, but these counts exceed this image's bounds.
		"excess periodic":        func(m map[int][]event) { m[20][1].ActivityPeriodicChanges = repCount(2) },
		"excess evictions":       func(m map[int][]event) { m[20][1].ActivityWriteEvictions = repCount(2) },
		"excess delay":           func(m map[int][]event) { m[20][1].ActivityLoadDelayX4 = repCount(4097) },
		"excess overlap":         func(m map[int][]event) { m[20][1].ActivityOverlappedDivides = repCount(4) },
		"hops exceed serial far": func(m map[int][]event) { m[20][1].ActivityBoundedHops = repCount(2) },
		"hops exceed blocks":     func(m map[int][]event) { m[20][3].ActivityBoundedHops = repCount(1) },
		"no divides":             func(m map[int][]event) { m[20][3].ActivityOverlappedDivides = repCount(1) },
		"overflow": func(m map[int][]event) {
			m[20][3] = withActivity(m[20][3], Activity{Blocks: math.MaxUint64, BranchPairs: math.MaxUint64,
				Changes: math.MaxUint64, PeriodicChanges: repCount(math.MaxUint64), WriteEvictions: repCount(math.MaxUint64),
				LoadDelayX4: repCount(0), OverlappedDivides: repCount(0), BoundedHops: repCount(0)})
		},
	} {
		t.Run(name, func(t *testing.T) {
			rows := withActivityV2(activityTree())
			edit(rows)
			if got := collectREPRows(t, rows); !got.ValidUnavailableResult() {
				t.Fatalf("invalid v2 tree retained totals: %+v", got)
			}
		})
	}
	for _, rows := range []map[int][]event{activityTree(), localityTree()} {
		rows[20][3].ActivityPeriodicChanges = repCount(0)
		if got := collectREPRows(t, rows); !got.ValidUnavailableResult() {
			t.Fatalf("accepted unadvertised periodic count: %+v", got)
		}
		rows[20][3].ActivityPeriodicChanges, rows[20][3].ActivityWriteEvictions = nil, repCount(0)
		if got := collectREPRows(t, rows); !got.ValidUnavailableResult() {
			t.Fatalf("accepted unadvertised write evictions: %+v", got)
		}
		rows[20][3].ActivityWriteEvictions, rows[20][3].ActivityLoadDelayX4 = nil, repCount(0)
		if got := collectREPRows(t, rows); !got.ValidUnavailableResult() {
			t.Fatalf("accepted unadvertised load delay: %+v", got)
		}
		rows[20][3].ActivityLoadDelayX4, rows[20][3].ActivityOverlappedDivides = nil, repCount(0)
		if got := collectREPRows(t, rows); !got.ValidUnavailableResult() {
			t.Fatalf("accepted unadvertised overlapped divides: %+v", got)
		}
		rows[20][3].ActivityOverlappedDivides, rows[20][3].ActivityBoundedHops = nil, repCount(0)
		if got := collectREPRows(t, rows); !got.ValidUnavailableResult() {
			t.Fatalf("accepted unadvertised bounded hops: %+v", got)
		}
	}
}

func TestActivityBoundedHopsReport(t *testing.T) {
	r := collectREPRows(t, withActivityV2(activityTree()))
	r.EngineProfile = engineProfileV15
	if !r.ValidSampleCounters() || r.Activity == nil {
		t.Fatalf("invalid fixture: %+v", r)
	}
	for _, tc := range []struct {
		blocks, serialFar, hops uint64
		valid                   bool
	}{
		{22, 0, 0, true},
		{22, 5, 5, true},
		{22, 5, 6, false},
		{22, 23, 23, false},
		{math.MaxUint64, math.MaxUint64, math.MaxUint64, true},
	} {
		r.Locality.SerialPairs, r.Locality.SerialFar = math.MaxUint64, tc.serialFar
		r.Activity.Blocks, r.Activity.BoundedHops = tc.blocks, repCount(tc.hops)
		wire, err := json.Marshal(r)
		if err != nil {
			t.Fatal(err)
		}
		var decoded Report
		err = json.Unmarshal(wire, &decoded)
		if r.ValidSampleCounters() != tc.valid || (err == nil) != tc.valid || tc.valid && !reflect.DeepEqual(decoded.Activity, r.Activity) {
			t.Errorf("unexpected bounded hop validation: %+v, %v", tc, err)
		}
	}
}

func TestActivityLoadDelayOverflow(t *testing.T) {
	// Each image and the total number of blocks fit even when the
	// combined delay would exceed the wire limit by one.
	for _, extra := range []uint64{0, 1} {
		rows := withActivityV2(activityTree())
		rows[20][3].ActivityBlocks = repCount(math.MaxUint64/2048 + 1)
		rows[20][3].ActivityLoadDelayX4 = repCount(math.MaxUint64 - 4113 + extra)
		r := collectREPRows(t, rows)
		if extra == 0 {
			if !r.Complete || r.Activity == nil || r.Activity.LoadDelayX4 == nil || *r.Activity.LoadDelayX4 != math.MaxUint64 {
				t.Fatalf("lost full-width delay sum: %+v", r)
			}
		} else if !r.ValidUnavailableResult() {
			t.Fatalf("accepted load delay overflow: %+v", r)
		}
	}
}

func TestActivityWriteEvictionBounds(t *testing.T) {
	for _, tc := range []struct {
		blocks, addresses, evictions uint64
		valid                        bool
	}{
		{0, 0, 0, true},
		{0, 1, 0, false},
		{9, 3, 6, true},
		{9, 3, 7, false},
		{math.MaxUint64, 0, math.MaxUint64, true},
		{math.MaxUint64, 1, math.MaxUint64, false},
		{math.MaxUint64, math.MaxUint64, 0, true},
		{math.MaxUint64, math.MaxUint64, 1, false},
	} {
		a := Activity{Version: 2, Blocks: tc.blocks, Addresses: tc.addresses,
			PeriodicChanges: repCount(0), WriteEvictions: repCount(tc.evictions), LoadDelayX4: repCount(0),
			OverlappedDivides: repCount(0), BoundedHops: repCount(0)}
		wire, err := json.Marshal(a)
		if err != nil {
			t.Fatal(err)
		}
		var decoded Activity
		err = json.Unmarshal(wire, &decoded)
		if a.valid() != tc.valid || (err == nil) != tc.valid || tc.valid && !reflect.DeepEqual(decoded, a) {
			t.Errorf("unexpected write eviction bound: %s, %v", wire, err)
		}
	}
}

func TestActivityProductBounds(t *testing.T) {
	for _, tc := range []struct {
		a     Activity
		valid bool
	}{
		{Activity{Blocks: math.MaxUint64 / 3, Divides: math.MaxUint64, Indirect: math.MaxUint64}, true},
		{Activity{Blocks: math.MaxUint64/3 + 1, Divides: math.MaxUint64, Indirect: math.MaxUint64}, true},
		{Activity{Blocks: math.MaxUint64/3 - 1, Divides: math.MaxUint64 - 2}, false},
		{Activity{Blocks: math.MaxUint64/3 - 1, Indirect: math.MaxUint64 - 2}, false},
		{Activity{Blocks: math.MaxUint64 / 127, ExcessX4: math.MaxUint64 - 1}, true},
		{Activity{Blocks: math.MaxUint64 / 127, ExcessX4: math.MaxUint64}, false},
		{Activity{Blocks: math.MaxUint64/127 + 1, ExcessX4: math.MaxUint64}, true},
		{Activity{Blocks: math.MaxUint64 / 2048, PressureX128: math.MaxUint64 - 2047}, true},
		{Activity{Blocks: math.MaxUint64 / 2048, PressureX128: math.MaxUint64 - 2046}, false},
		{Activity{Blocks: math.MaxUint64/2048 + 1, PressureX128: math.MaxUint64}, true},
		{Activity{Blocks: math.MaxUint64 / 2048, LoadDelayX4: repCount(math.MaxUint64 - 2047)}, true},
		{Activity{Blocks: math.MaxUint64 / 2048, LoadDelayX4: repCount(math.MaxUint64 - 2046)}, false},
		{Activity{Blocks: math.MaxUint64/2048 + 1, LoadDelayX4: repCount(math.MaxUint64)}, true},
	} {
		tc.a.Version = 1
		if tc.a.LoadDelayX4 != nil {
			tc.a.Version, tc.a.PeriodicChanges, tc.a.WriteEvictions = 2, repCount(0), repCount(0)
			tc.a.OverlappedDivides, tc.a.BoundedHops = repCount(0), repCount(0)
		}
		wire, err := json.Marshal(tc.a)
		if err != nil {
			t.Fatal(err)
		}
		var decoded Activity
		err = json.Unmarshal(wire, &decoded)
		if (err == nil) != tc.valid || tc.valid && !reflect.DeepEqual(decoded, tc.a) {
			t.Errorf("unexpected activity boundary result: %s, %v", wire, err)
		}
	}
}

func TestActivityFailedExecDiscardsCheckpoint(t *testing.T) {
	s := start(10, "10-1", "initial", 0, "")
	attempt := withLocality(end(s, 2, 50), 0, 0, 0, 0)
	attempt.Event, attempt.ExitSeen = "exec_attempt", false
	failed := next(s, 3, "exec_failed")
	failed.Syscall, failed.Result = 59, -2
	partial := attempt
	partial.ActivityPressureX128 = repCount(2049)
	terminal := withLocality(end(s, 4, 100), math.MaxUint64, math.MaxUint64, 0, 0)
	for _, want := range []Activity{
		{Version: 1, Blocks: math.MaxUint64, Addresses: 2, Regions: 1},
		{Version: 2, Blocks: math.MaxUint64, BranchPairs: math.MaxUint64,
			Changes: math.MaxUint64, PeriodicChanges: repCount(math.MaxUint64), WriteEvictions: repCount(math.MaxUint64),
			LoadDelayX4: repCount(math.MaxUint64), Divides: math.MaxUint64, OverlappedDivides: repCount(math.MaxUint64),
			BoundedHops: repCount(math.MaxUint64)},
	} {
		final := withActivity(terminal, want)
		s.LocalityVersion, s.ActivityVersion = repCount(1), repCount(want.Version)
		for _, row := range []event{
			partial, withActivity(attempt, Activity{Blocks: 1}), withActivity(attempt, Activity{Changes: 1}),
			withActivity(attempt, Activity{Blocks: 1, PressureX128: 2049}),
			withActivity(attempt, Activity{PeriodicChanges: repCount(1)}),
			withActivity(attempt, Activity{WriteEvictions: repCount(1)}),
			withActivity(attempt, Activity{PeriodicChanges: repCount(0), WriteEvictions: repCount(1)}),
			withActivity(attempt, Activity{LoadDelayX4: repCount(1)}),
			withActivity(attempt, Activity{PeriodicChanges: repCount(0), WriteEvictions: repCount(0), LoadDelayX4: repCount(1)}),
			withActivity(attempt, Activity{OverlappedDivides: repCount(1)}),
			withActivity(attempt, Activity{BoundedHops: repCount(1)}),
			withActivity(attempt, Activity{PeriodicChanges: repCount(0), WriteEvictions: repCount(0),
				LoadDelayX4: repCount(0), OverlappedDivides: repCount(1), BoundedHops: repCount(0)}),
		} {
			r := collectREPRows(t, map[int][]event{10: {s, row, failed, final}})
			if !r.Complete || r.Images != 1 || !reflect.DeepEqual(r.Activity, &want) {
				t.Fatalf("failed checkpoint affected activity: %+v, %+v", r, r.Activity)
			}
		}
	}
}

func TestLocalityDoesNotChangeTime(t *testing.T) {
	rows := activityTree()
	rows[20][3].Signals, rows[20][3].Quality = 1, "signals_observed"
	r := collectREPRows(t, rows)
	r.EngineProfile = engineProfileV15
	if !r.Complete || !r.ValidSampleCounters() || r.Locality == nil || r.Activity == nil || r.TimeConversionEligibility(TimeMethod).Eligible {
		t.Fatalf("signal should keep diagnostics but disqualify time: %+v", r)
	}
	if EngineProfile == engineProfileV15 || EngineProfile == engineProfileV15R1 {
		p := timePolicyFixture()
		report := timeReportFixture(100, 7)
		report.Locality = r.Locality
		v2 := *r.Activity
		v2.Version, v2.PeriodicChanges, v2.WriteEvictions = 2, repCount(1), repCount(1)
		v2.LoadDelayX4, v2.OverlappedDivides, v2.BoundedHops = repCount(17), repCount(8), repCount(5)
		for _, activity := range []*Activity{r.Activity, &v2} {
			report.Activity = activity
			if estimate, err := p.Estimate(p.RuntimeID, report); err != nil || estimate.Nanoseconds != 107 {
				t.Fatalf("diagnostic counters changed estimate: %+v, %v", estimate, err)
			}
		}
	}
}
