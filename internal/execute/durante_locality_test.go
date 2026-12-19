//go:build durante_v15 || durante_v15r1

package execute

import (
	"math"
	"reflect"
	"strings"
	"testing"

	"aonohako/internal/durante"
	"aonohako/internal/model"
)

func localityEnvelopeReport() *durante.Report {
	report := completeEnvelopeReport()
	// Exercise both float64 precision loss and signed integer overflow on the wire.
	report.Locality = &durante.Locality{
		Version: 1, SerialPairs: 1<<53 + 3, SerialFar: 1<<53 + 1,
		ParallelPairs: math.MaxUint64, ParallelFar: math.MaxUint64 - 2,
	}
	return report
}

func largeActivity(version uint64) *durante.Activity {
	a := &durante.Activity{
		Version: version, Blocks: math.MaxUint64, BranchPairs: 1<<53 + 5, Changes: 1<<53 + 3,
		Divides: math.MaxUint64 - 1, Indirect: math.MaxUint64 - 2, ExcessX4: math.MaxUint64 - 3,
		Addresses: math.MaxUint64 - 4, Regions: math.MaxUint64 - 5, PressureX128: math.MaxUint64 - 6,
	}
	if version == 2 {
		periodic, evictions, delay := uint64(1<<53+1), uint64(1<<53+7), uint64(math.MaxUint64)
		a.PeriodicChanges, a.WriteEvictions, a.LoadDelayX4 = &periodic, &evictions, &delay
		overlap, hops := a.Divides, uint64(1<<53+1) // equal to the report's SerialFar
		a.OverlappedDivides, a.BoundedHops = &overlap, &hops
		a.Addresses, a.Regions = a.Blocks-evictions, a.Blocks-evictions-1
	}
	return a
}

func excessLoadDelay(a *durante.Activity) {
	delay := uint64(2049)
	*a = durante.Activity{Version: 2, Blocks: 1, PeriodicChanges: new(uint64), WriteEvictions: new(uint64),
		LoadDelayX4: &delay, OverlappedDivides: new(uint64), BoundedHops: new(uint64)}
}

func TestRemoteLocalityTime(t *testing.T) {
	for _, tc := range []struct {
		name            string
		instructions    uint64
		exceeded        bool
		activityVersion uint64
	}{
		{"equal", 10_000_000, false, 0},
		{"one nanosecond over", 10_000_001, true, 0},
		{"activity equal", 10_000_000, false, 1},
		{"activity one nanosecond over", 10_000_001, true, 1},
		{"activity v2 equal", 10_000_000, false, 2},
		{"activity v2 one nanosecond over", 10_000_001, true, 2},
	} {
		t.Run(tc.name, func(t *testing.T) {
			req, cfg := timeMeasurementRequest(), timeMeasurementConfig()
			report := localityEnvelopeReport()
			report.Instructions = &tc.instructions
			if tc.activityVersion != 0 {
				report.Activity = largeActivity(tc.activityVersion)
			}
			local := finishWorkMeasurementTime(req, timeMeasurementDiagnostic(req, model.RunStatusAccepted, report), cfg)
			got := exchangeTimeMeasurementResult(t, req, local, cfg)
			if got.WorkMeasurement == nil || !reflect.DeepEqual(got.WorkMeasurement.Locality, report.Locality) ||
				!reflect.DeepEqual(got.WorkMeasurement.Activity, report.Activity) {
				t.Fatalf("lost diagnostic counters: report=%+v reason=%s", got.WorkMeasurement, got.Reason)
			}
			d := got.WorkMeasurementExecution
			if d == nil || d.TimeEstimate == nil || d.TimeEstimate.Nanoseconds != int64(tc.instructions) ||
				d.NominalTimeExceeded == nil || *d.NominalTimeExceeded != tc.exceeded {
				t.Fatalf("locality changed the nominal time comparison: %+v", d)
			}
			if !reflect.DeepEqual(got, local) {
				t.Fatalf("SSE changed the measured response: local=%+v remote=%+v", local, got)
			}
		})
	}
}

func TestRemoteLocalityRejectsDifferentRevision(t *testing.T) {
	const original = "dynamorio-11.3-durante-v15-vm32m"
	const revision = "dynamorio-11.3-durante-v15r1-vm32m"
	req, cfg := timeMeasurementRequest(), timeMeasurementConfig()
	report := localityEnvelopeReport()
	report.Activity = largeActivity(2)
	wire := finishWorkMeasurementTime(req, timeMeasurementDiagnostic(req, model.RunStatusAccepted, report), cfg)
	wire.WorkMeasurement.EngineProfile = original
	if durante.EngineProfile == original {
		wire.WorkMeasurement.EngineProfile = revision
	}
	got := exchangeTimeMeasurementResult(t, req, wire, cfg)
	if got.Status != model.RunStatusInitFail || got.WorkMeasurement != nil || got.WorkMeasurementExecution != nil {
		t.Fatalf("accepted counters attributed to another revision: %+v", got)
	}
}

func TestRemoteLocalityRejectsInvalidPairs(t *testing.T) {
	req, cfg := timeMeasurementRequest(), timeMeasurementConfig()
	wire := finishWorkMeasurementTime(req, timeMeasurementDiagnostic(req, model.RunStatusAccepted, localityEnvelopeReport()), cfg)
	wire.WorkMeasurement.Locality.SerialFar = wire.WorkMeasurement.Locality.SerialPairs + 1
	got := exchangeTimeMeasurementResult(t, req, wire, cfg)
	if got.Status != model.RunStatusInitFail || got.WorkMeasurement != nil || got.WorkMeasurementExecution != nil ||
		!strings.Contains(got.Reason, "locality") {
		t.Fatalf("invalid locality was not rejected: %+v", got)
	}
}

func TestRemoteActivityRejectsInvalidCounts(t *testing.T) {
	for _, tc := range []struct {
		name    string
		version uint64
		edit    func(*durante.Activity)
	}{
		{"changes exceed pairs", 1, func(a *durante.Activity) { a.Changes = a.BranchPairs + 1 }},
		{"v1 periodic zero", 1, func(a *durante.Activity) { a.PeriodicChanges = new(uint64) }},
		{"v1 evictions zero", 1, func(a *durante.Activity) { a.WriteEvictions = new(uint64) }},
		{"v1 delay zero", 1, func(a *durante.Activity) { a.LoadDelayX4 = new(uint64) }},
		{"v1 overlap zero", 1, func(a *durante.Activity) { a.OverlappedDivides = new(uint64) }},
		{"v1 bounded hops zero", 1, func(a *durante.Activity) { a.BoundedHops = new(uint64) }},
		{"missing periodic", 2, func(a *durante.Activity) { a.PeriodicChanges = nil }},
		{"missing evictions", 2, func(a *durante.Activity) { a.WriteEvictions = nil }},
		{"missing delay", 2, func(a *durante.Activity) { a.LoadDelayX4 = nil }},
		{"missing overlap", 2, func(a *durante.Activity) { a.OverlappedDivides = nil }},
		{"missing bounded hops", 2, func(a *durante.Activity) { a.BoundedHops = nil }},
		{"excess periodic", 2, func(a *durante.Activity) { *a.PeriodicChanges = a.Changes + 1 }},
		{"excess evictions", 2, func(a *durante.Activity) { *a.WriteEvictions++ }},
		{"excess delay", 2, excessLoadDelay},
		{"excess overlap", 2, func(a *durante.Activity) { *a.OverlappedDivides = a.Divides + 1 }},
		{"more bounded hops than blocks", 2, func(a *durante.Activity) {
			*a = durante.Activity{Version: 2, Blocks: 1, PeriodicChanges: new(uint64), WriteEvictions: new(uint64),
				LoadDelayX4: new(uint64), OverlappedDivides: new(uint64), BoundedHops: new(uint64)}
			*a.BoundedHops = 2
		}},
	} {
		t.Run(tc.name, func(t *testing.T) {
			req, cfg := timeMeasurementRequest(), timeMeasurementConfig()
			report := localityEnvelopeReport()
			report.Activity = largeActivity(tc.version)
			wire := finishWorkMeasurementTime(req, timeMeasurementDiagnostic(req, model.RunStatusAccepted, report), cfg)
			if wire.WorkMeasurement == nil || wire.WorkMeasurement.Activity == nil {
				t.Fatal("missing activity before mutating the valid report")
			}
			tc.edit(wire.WorkMeasurement.Activity)
			if validDiagnosticWorkReport(req.Lang, wire.WorkMeasurement) ||
				wire.WorkMeasurement.TimeConversionEligibility(durante.TimeMethod).Eligible {
				t.Fatal("accepted invalid activity in memory")
			}
			got := exchangeTimeMeasurementResult(t, req, wire, cfg)
			if got.Status != model.RunStatusInitFail || got.WorkMeasurement != nil || got.WorkMeasurementExecution != nil ||
				!strings.Contains(got.Reason, "activity") {
				t.Fatalf("invalid activity was not rejected: %+v", got)
			}
		})
	}
}

func TestRemoteREPLocalityTime(t *testing.T) {
	req, cfg := timeMeasurementRequest(), timeMeasurementConfig()
	report := localityEnvelopeReport()
	report.Activity = largeActivity(2)
	*report.Activity.PeriodicChanges = 0
	*report.Activity.WriteEvictions = 0
	*report.Activity.LoadDelayX4 = 0
	report.Activity.Divides, *report.Activity.OverlappedDivides = 0, 0
	setREPBreakdown(report, 1)
	*report.Instructions = 10_000_000 - *report.REPBytes
	report.REPLocality = &durante.REPLocality{
		Version: 1, MOVSWideBytes: 65, MOVSStreamBytes: 64, STOSWideBytes: 66, STOSStreamBytes: 62,
	}
	wire := finishWorkMeasurementTime(req, timeMeasurementDiagnostic(req, model.RunStatusAccepted, report), cfg)
	got := exchangeTimeMeasurementResult(t, req, wire, cfg)
	d := got.WorkMeasurementExecution
	if !reflect.DeepEqual(got, wire) || d == nil || d.TimeEstimate == nil || d.TimeEstimate.Nanoseconds != 10_000_000 ||
		d.NominalTimeExceeded == nil || *d.NominalTimeExceeded {
		t.Fatalf("REP locality changed the measured response: %+v", got)
	}
	wire.WorkMeasurement.REPLocality.MOVSWideBytes++
	if validDiagnosticWorkReport(req.Lang, wire.WorkMeasurement) {
		t.Fatal("accepted excess MOVS wide bytes in memory")
	}
	got = exchangeTimeMeasurementResult(t, req, wire, cfg)
	if got.Status != model.RunStatusInitFail || got.WorkMeasurement != nil || got.WorkMeasurementExecution != nil {
		t.Fatalf("accepted excess MOVS wide bytes remotely: %+v", got)
	}
}

func TestRemoteLocalityObservation(t *testing.T) {
	req, cfg := observerRequest(), observerConfig()
	zero := 0
	primary := model.RunResponse{Status: model.RunStatusWA, ExitCode: &zero, VerdictSource: "stdout",
		CPUTimeMs: 8, CPUTimeNs: 7_001_000, MemoryKB: 1900, Stdout: "unchanged"}
	report := localityEnvelopeReport()
	setREPBreakdown(report, 1)
	report.REPLocality = &durante.REPLocality{Version: 1, STOSWideBytes: 20, STOSStreamBytes: 20}
	report.CPUIDProfile = cfg.CPUIDProfile
	wire := primary
	wire.WorkMeasurementObservation = &model.WorkMeasurementObservation{
		Version: 1, Authority: durante.Authority, State: "complete", OutputCheck: "native_output", Report: report,
	}
	for _, version := range []uint64{1, 2} {
		report.Activity = largeActivity(version)
		if got := exchangeTimeMeasurementResult(t, req, wire, cfg); !reflect.DeepEqual(got, wire) {
			t.Fatalf("SSE changed the native result or the valid activity v%d observation: %+v", version, got)
		}
	}

	for _, field := range []string{"locality", "activity", "pressure_x128", "periodic_changes", "missing periodic",
		"write_evictions", "missing evictions", "load_delay_x4", "missing delay", "overlapped_divides",
		"missing overlap", "bounded_hops", "missing bounded hops", "rep_locality"} {
		report.Locality = localityEnvelopeReport().Locality
		report.Activity = largeActivity(2)
		switch field {
		case "locality":
			report.Locality.ParallelPairs = report.Locality.ParallelFar - 1
		case "activity":
			report.Activity.Regions = report.Activity.Addresses + 1
		case "pressure_x128":
			report.Activity = &durante.Activity{Version: 1, Blocks: 1, PressureX128: 2049}
		case "periodic_changes":
			*report.Activity.PeriodicChanges = report.Activity.Changes + 1
		case "missing periodic":
			report.Activity.PeriodicChanges = nil
		case "write_evictions":
			*report.Activity.WriteEvictions++
		case "missing evictions":
			report.Activity.WriteEvictions = nil
		case "load_delay_x4":
			excessLoadDelay(report.Activity)
		case "missing delay":
			report.Activity.LoadDelayX4 = nil
		case "overlapped_divides":
			*report.Activity.OverlappedDivides = report.Activity.Divides + 1
		case "missing overlap":
			report.Activity.OverlappedDivides = nil
		case "bounded_hops":
			*report.Activity.BoundedHops = report.Locality.SerialFar + 1
		case "missing bounded hops":
			report.Activity.BoundedHops = nil
		case "rep_locality":
			report.REPLocality.STOSStreamBytes++
		}
		got := exchangeTimeMeasurementResult(t, req, wire, cfg)
		if side := got.WorkMeasurementObservation; side == nil || side.State != "unavailable" || side.Report != nil {
			t.Fatalf("invalid %s observation was not discarded: %+v", field, side)
		}
		got.WorkMeasurementObservation = nil
		if !reflect.DeepEqual(got, primary) {
			t.Fatalf("invalid %s changed the native result: %+v", field, got)
		}
	}
}
