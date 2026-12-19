package durante

import (
	"encoding/json"
	"math"
	"strings"
	"testing"
)

func withREPLocality(row event, movsWide, movsStream, stosWide, stosStream uint64) event {
	row.REPLocalityMOVSWideBytes, row.REPLocalityMOVSStreamBytes = &movsWide, &movsStream
	row.REPLocalitySTOSWideBytes, row.REPLocalitySTOSStreamBytes = &stosWide, &stosStream
	return row
}

func repLocalityTree() map[int][]event {
	rows := activityTree()
	for _, stream := range rows {
		for i := range stream {
			if stream[i].Event == "start" {
				stream[i].REPLocalityVersion = repCount(1)
			}
		}
	}
	rows[10][2] = withREPLocality(rows[10][2], 10, 7, 5, 4)
	rows[20][1] = withREPLocality(rows[20][1], 7, 1, 3, 0)
	rows[20][3] = withREPLocality(rows[20][3], 0, 0, 0, 0)
	return rows
}

func TestREPLocalityCapability(t *testing.T) {
	for name, edit := range map[string]func(*event){
		"version":              func(s *event) { s.REPLocalityVersion = repCount(2) },
		"missing locality":     func(s *event) { s.LocalityVersion = nil },
		"missing activity":     func(s *event) { s.ActivityVersion = nil },
		"disabled REP":         func(s *event) { s.REPEnabled = false },
		"missing breakdown":    func(s *event) { s.REPBreakdownVersion = nil },
		"start carries counts": func(s *event) { s.REPLocalitySTOSStreamBytes = repCount(0) },
	} {
		s := repLocalityTree()[10][0]
		edit(&s)
		wire, err := json.Marshal(s)
		if err != nil {
			t.Fatal(err)
		}
		if _, err := decodeEvent(wire); err == nil {
			t.Errorf("accepted malformed start: %s", name)
		}
	}
}

func TestREPLocalityForkExec(t *testing.T) {
	r := collectREPRows(t, repLocalityTree())
	r.EngineProfile = engineProfileV15
	want := REPLocality{Version: 1, MOVSWideBytes: 17, MOVSStreamBytes: 8, STOSWideBytes: 8, STOSStreamBytes: 4}
	if !r.Complete || !r.ValidSampleCounters() || r.Images != 3 || r.REPLocality == nil || *r.REPLocality != want {
		t.Fatalf("incorrect REP locality totals: %+v, %+v", r, r.REPLocality)
	}
	for name, edit := range map[string]func(map[int][]event){
		"mixed fork": func(m map[int][]event) {
			old := activityTree()
			m[20][0], m[20][1] = old[20][0], old[20][1]
		},
		"mixed exec": func(m map[int][]event) {
			old := activityTree()
			m[20][2], m[20][3] = old[20][2], old[20][3]
		},
		"unadvertised": func(m map[int][]event) {
			m[10][0].REPLocalityVersion, m[20][0].REPLocalityVersion, m[20][2].REPLocalityVersion = nil, nil, nil
		},
		"count on spawn":      func(m map[int][]event) { m[10][1].REPLocalitySTOSWideBytes = repCount(0) },
		"version on end":      func(m map[int][]event) { m[10][2].REPLocalityVersion = repCount(1) },
		"missing MOVS wide":   func(m map[int][]event) { m[20][3].REPLocalityMOVSWideBytes = nil },
		"missing MOVS stream": func(m map[int][]event) { m[20][3].REPLocalityMOVSStreamBytes = nil },
		"missing STOS wide":   func(m map[int][]event) { m[20][3].REPLocalitySTOSWideBytes = nil },
		"missing STOS stream": func(m map[int][]event) { m[20][1].REPLocalitySTOSStreamBytes = nil },
		// Each invalid checkpoint would fit the bounds after summation.
		"MOVS wide":   func(m map[int][]event) { m[20][1].REPLocalityMOVSWideBytes = repCount(20) },
		"MOVS stream": func(m map[int][]event) { m[20][1].REPLocalityMOVSStreamBytes = repCount(8) },
		"STOS wide":   func(m map[int][]event) { m[20][1].REPLocalitySTOSWideBytes = repCount(8) },
		"STOS stream": func(m map[int][]event) { m[20][1].REPLocalitySTOSStreamBytes = repCount(4) },
		"overflow": func(m map[int][]event) {
			last := withREPBreakdown(m[20][3], REPBreakdown{MOVSBytes: math.MaxUint64, MOVSEntries: 1})
			m[20][3] = withREPLocality(last, math.MaxUint64, math.MaxUint64, 0, 0)
		},
	} {
		t.Run(name, func(t *testing.T) {
			rows := repLocalityTree()
			edit(rows)
			if r := collectREPRows(t, rows); !r.ValidUnavailableResult() {
				t.Fatalf("invalid REP locality tree exposed totals: %+v", r)
			}
		})
	}
}

func TestREPLocalityFailedExec(t *testing.T) {
	s := start(10, "10-1", "initial", 0, "")
	attempt := withActivity(withLocality(end(s, 2, 50), 0, 0, 0, 0), Activity{})
	attempt = withREPBreakdown(attempt, REPBreakdown{STOSBytes: 1, STOSEntries: 1})
	attempt.Event, attempt.ExitSeen = "exec_attempt", false
	failed := next(s, 3, "exec_failed")
	failed.Syscall, failed.Result = 59, -2
	last := withActivity(withLocality(end(s, 4, 100), 0, 0, 0, 0), Activity{})
	last = withREPBreakdown(last, REPBreakdown{STOSBytes: math.MaxUint64, STOSEntries: 1})
	last = withREPLocality(last, 0, 0, math.MaxUint64, math.MaxUint64)
	s.LocalityVersion, s.ActivityVersion = repCount(1), repCount(1)
	s.REPBreakdownVersion, s.REPLocalityVersion = repCount(1), repCount(1)
	partial := attempt
	partial.REPLocalityMOVSStreamBytes = repCount(1)
	for _, row := range []event{attempt, partial, withREPLocality(attempt, 0, 1, 1, 1), withREPLocality(attempt, 0, 0, 1, 1)} {
		r := collectREPRows(t, map[int][]event{10: {s, row, failed, last}})
		want := REPLocality{Version: 1, STOSWideBytes: math.MaxUint64, STOSStreamBytes: math.MaxUint64}
		if !r.Complete || r.Images != 1 || r.REPLocality == nil || *r.REPLocality != want {
			t.Fatalf("failed exec affected REP locality: %+v, %+v", r, r.REPLocality)
		}
	}
	// Even a discarded checkpoint must use the correct scalar types.
	wire, err := json.Marshal(partial)
	if err != nil {
		t.Fatal(err)
	}
	for _, invalid := range []string{"null", "true", "-1", "1.0", "18446744073709551616"} {
		raw := strings.Replace(string(wire), `"rep_locality_movs_stream_bytes":1`, `"rep_locality_movs_stream_bytes":`+invalid, 1)
		if _, err := decodeEvent([]byte(raw)); err == nil {
			t.Errorf("accepted invalid REP locality scalar %s", invalid)
		}
	}
}

func TestREPLocalityReport(t *testing.T) {
	legacy := collectREPRows(t, activityTree())
	legacy.EngineProfile = engineProfileV15
	wire, err := json.Marshal(legacy)
	if err != nil || !legacy.ValidSampleCounters() || legacy.Activity == nil || strings.Contains(string(wire), "rep_locality") {
		t.Fatalf("legacy activity acquired REP locality: %s, %v", wire, err)
	}
	const zero = `{"version":1,"movs_wide_bytes":0,"movs_stream_bytes":0,"stos_wide_bytes":0,"stos_stream_bytes":0}`
	raw := strings.TrimSuffix(string(wire), "}") + `,"rep_locality":` + zero + "}"
	var report Report
	if err := json.Unmarshal([]byte(raw), &report); err != nil || report.REPLocality == nil || *report.REPLocality != (REPLocality{Version: 1}) {
		t.Fatalf("lost observed zeros: %+v, %v", report.REPLocality, err)
	}
	stopped := report.WithoutTotals("stopped")
	if !stopped.ValidUnavailableResult() || stopped.REPLocality != nil {
		t.Fatal("stopped report retained REP locality")
	}
	stopped.REPLocality = report.REPLocality
	if stopped.ValidUnavailableResult() || stopped.ValidSampleCounters() {
		t.Fatal("accepted unavailable report with REP locality")
	}
	for _, tc := range []struct{ from, to string }{
		{engineProfileV15, engineProfileV14}, {`"complete":true`, `"complete":false`},
		{`"activity"`, `"no_activity"`}, {`"rep_breakdown"`, `"no_breakdown"`},
		{`"rep_bytes_enabled":true`, `"rep_bytes_enabled":false,"REP_BYTES_ENABLED":true`},
		{`"rep_bytes"`, `"REP_BYTES"`}, {`"rep_entries"`, `"REP_ENTRIES"`},
		{`"rep_locality"`, `"REP_LOCALITY"`}, {`"rep_locality"`, `"rep_locality":` + zero + `,"rep_locality"`},
		{zero, "null"}, {zero, strings.Replace(zero, `"version":1`, `"version":2`, 1)},
		{`"movs_wide_bytes":0`, `"movs_wide_bytes":40`}, {`"stos_wide_bytes":0`, `"stos_wide_bytes":18`},
		{`"movs_stream_bytes":0`, `"movs_stream_bytes":1`}, {`"stos_stream_bytes":0`, `"stos_stream_bytes":1`},
		{`"movs_wide_bytes":0`, `"movs_wide_bytes":0,"movs_wide_bytes":1`},
		{`"movs_stream_bytes":0`, `"movs_stream_bytes":0,"extra":0`},
		{`"stos_wide_bytes":0`, `"stos_wide_bytes":18446744073709551616`},
		{`"stos_stream_bytes":0`, `"stos_stream_bytes":null`},
	} {
		input := strings.Replace(raw, tc.from, tc.to, 1)
		if err := json.Unmarshal([]byte(input), &Report{}); err == nil {
			t.Errorf("accepted REP locality report replacing %s with %s", tc.from, tc.to)
		}
	}
	for _, field := range []string{"movs_wide_bytes", "movs_stream_bytes", "stos_wide_bytes", "stos_stream_bytes"} {
		input := strings.Replace(raw, `,"`+field+`":0`, "", 1)
		if err := json.Unmarshal([]byte(input), &Report{}); err == nil {
			t.Errorf("accepted missing %s as zero", field)
		}
	}
	// A consistent zero partition can also describe an explicitly disabled client.
	disabled := timeReportFixture(10, 0)
	disabled.EngineProfile, disabled.REPEnabled, disabled.REPTelemetryStatus = engineProfileV15, false, REPDisabled
	disabled.REPBreakdown = &REPBreakdown{Version: 1}
	disabled.Locality, disabled.Activity, disabled.REPLocality = report.Locality, report.Activity, report.REPLocality
	if !disabled.ValidREPTelemetry() || disabled.ValidSampleCounters() {
		t.Fatal("accepted REP locality without REP accounting")
	}
}

func TestREPLocalityPartialCoverage(t *testing.T) {
	r := repTimeReport(100, math.MaxUint64, 0)
	r.EngineProfile, r.Quality, r.SignalsObserved = engineProfileV15, "signals_observed", 1
	r.UnsupportedREPEntries, r.REPTelemetryStatus = repCount(1), REPPartial
	r.Locality, r.Activity = &Locality{Version: 1}, &Activity{Version: 1}
	r.REPLocality = &REPLocality{Version: 1, MOVSWideBytes: math.MaxUint64, MOVSStreamBytes: math.MaxUint64 - 1}
	wire, err := json.Marshal(r)
	if err != nil {
		t.Fatal(err)
	}
	var decoded Report
	if err := json.Unmarshal(wire, &decoded); err != nil || decoded.REPLocality == nil || *decoded.REPLocality != *r.REPLocality {
		t.Fatalf("lost partial REP observation: %+v, %v", decoded.REPLocality, err)
	}
	e := decoded.TimeConversionEligibility(TimeMethod)
	if e.Eligible || len(e.ReasonCodes) != 2 || e.ReasonCodes[0] != TimeSignalsObserved || e.ReasonCodes[1] != TimeUnsupportedREP {
		t.Fatalf("REP locality changed partial coverage eligibility: %+v", e)
	}
}

func TestREPLocalityDoesNotChangeWork(t *testing.T) {
	r := repTimeReport(100, 17, 5)
	r.Locality, r.Activity = &Locality{Version: 1}, &Activity{Version: 1}
	r.REPLocality = &REPLocality{Version: 1, MOVSWideBytes: 17, MOVSStreamBytes: 17, STOSWideBytes: 5, STOSStreamBytes: 5}
	if EngineProfile != engineProfileV15 && EngineProfile != engineProfileV15R1 {
		if r.ValidSampleCounters() {
			t.Fatal("older worker accepted REP locality")
		}
		return
	}
	progress := WorkClockProgress{Instructions: 100, MOVSBytes: 17, STOSBytes: 5}
	p := repTimePolicyFixture()
	if got, err := p.Estimate(p.RuntimeID, r); err != nil || got.Nanoseconds != 159 || !progress.Matches(&r) {
		t.Fatalf("REP locality changed estimate or live work: %+v, %v", got, err)
	}
	r.REPLocality.MOVSWideBytes++
	if e := r.TimeConversionEligibility(p.Method); e.Eligible || len(e.ReasonCodes) != 1 || e.ReasonCodes[0] != TimeReportContractMismatch {
		t.Fatalf("unexpected eligibility for malformed REP locality: %+v", e)
	}
}
