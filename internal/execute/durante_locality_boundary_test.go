//go:build durante_v15 || durante_v15r1

package execute

import (
	"context"
	"reflect"
	"testing"

	"aonohako/internal/model"
)

// Enabling a model on the worker must not grant diagnostic requests a verdict.
// The synthetic model prices instructions at 1 ns and ignores sampled counters.
func TestLocalityJudgmentRequiresExplicitRequest(t *testing.T) {
	cfg := judgeMeasurementConfig()
	for _, tc := range []struct {
		name, output, verdict string
		instructions          uint64
	}{
		{"equal", model.RunStatusAccepted, model.RunStatusAccepted, 10_000_000},
		{"one nanosecond over", model.RunStatusAccepted, model.RunStatusTLE, 10_000_001},
		{"wrong output over limit", model.RunStatusWA, model.RunStatusWA, 10_000_001},
	} {
		t.Run(tc.name, func(t *testing.T) {
			for _, judge := range []bool{false, true} {
				req := timeMeasurementRequest()
				req.WorkMeasurementJudge = judge
				report := localityEnvelopeReport()
				report.CPUIDProfile, report.Activity, report.Instructions = cfg.CPUIDProfile, largeActivity(2), &tc.instructions
				raw := timeMeasurementDiagnostic(req, tc.output, report)
				timed := finishWorkMeasurementTime(req, raw, cfg)
				local := finishWorkMeasurementJudge(req, timed, cfg)
				got := exchangeTimeMeasurementResult(t, req, local, cfg)
				if !reflect.DeepEqual(got, local) {
					t.Fatalf("judge=%t: SSE changed measured result: got %+v, want %+v", judge, got, local)
				}
				d := got.WorkMeasurementExecution
				if d == nil || d.TimeEstimate == nil || d.TimeEstimate.Nanoseconds != int64(tc.instructions) ||
					got.CPUTimeNs != 12_000_000 || got.CPUTimeMs != 12 {
					t.Fatalf("judge=%t: lost estimate or independent raw time: %+v", judge, got)
				}
				if !judge {
					if got.Status != model.RunStatusInitFail || got.Score != nil || got.WorkMeasurementJudgment != nil {
						t.Fatalf("diagnostic request received a verdict: %+v", got)
					}
					continue
				}
				if got.Status != tc.verdict || got.VerdictSource != "durante_judge" ||
					got.WorkMeasurementJudgment == nil || got.WorkMeasurementJudgment.Verdict != tc.verdict ||
					(got.Score != nil) != (tc.verdict == model.RunStatusAccepted) {
					t.Fatalf("expected explicit verdict %s, got %+v", tc.verdict, got)
				}
				if tc.verdict == model.RunStatusAccepted {
					// Keep the worker's AC and score but invalidate its supporting report.
					*local.WorkMeasurement.Activity.BoundedHops = report.Locality.SerialFar + 1
					rejected := exchangeTimeMeasurementResult(t, req, local, cfg)
					if rejected.Status != model.RunStatusInitFail || rejected.Score != nil || rejected.WorkMeasurementJudgment != nil {
						t.Fatalf("accepted an invalid report as evidence for AC: %+v", rejected)
					}
				}
			}
		})
	}
}

func TestLocalityObservationPreservesNativeBoundary(t *testing.T) {
	cfg := judgeMeasurementConfig()
	cfg.Observe = true
	service := Service{workMeasurement: cfg}
	for _, tc := range []struct {
		name, status, source, replay, check string
		ns                                  uint64
	}{
		{"at limit", model.RunStatusAccepted, "stdout", model.RunStatusAccepted, "native_output", 10_000_000},
		{"wrong at limit", model.RunStatusWA, "stdout", model.RunStatusWA, "native_output", 10_000_000},
		{"over by one nanosecond", model.RunStatusTLE, "cpu_time_final", model.RunStatusAccepted, "expected_output", 10_000_001},
		{"wrong after timeout", model.RunStatusTLE, "cpu_time_final", model.RunStatusWA, "", 10_000_001},
	} {
		t.Run(tc.name, func(t *testing.T) {
			req := observerRequest()
			req.ExpectedStdout = "42\n"
			native := model.RunResponse{Status: tc.status, VerdictSource: tc.source, ExitCode: new(int),
				CPUTimeNs: tc.ns, CPUTimeMs: ceilCPUMilliseconds(tc.ns), Stdout: req.ExpectedStdout}
			if tc.status == model.RunStatusWA {
				native.Stdout = "41\n"
			} else if tc.status == model.RunStatusTLE {
				native.Stdout, native.ExitCode = "4", nil
			}
			report := localityEnvelopeReport()
			report.CPUIDProfile, report.Activity = cfg.CPUIDProfile, largeActivity(2)
			calls := 0
			local := service.runWithObservation(t.Context(), req, Hooks{}, func(ctx context.Context, stage *model.RunRequest, _ Hooks) model.RunResponse {
				calls++
				capture := ctx.Value(observationOutputKey{}).(*observationOutput)
				if calls == 1 {
					capture.record([]byte(native.Stdout))
					return native
				}
				if !stage.WorkMeasurement || stage.WorkMeasurementTime || stage.WorkMeasurementJudge || stage.WorkMeasurementClock != nil {
					t.Fatal("observation replay requested a clock or verdict")
				}
				output := req.ExpectedStdout
				if tc.replay == model.RunStatusWA {
					output = "41\n"
				}
				capture.record([]byte(output))
				return timeMeasurementDiagnostic(stage, tc.replay, report)
			})
			obs := local.WorkMeasurementObservation
			if calls != 2 || obs == nil || obs.OutputCheck != tc.check {
				t.Fatalf("unexpected replay: calls=%d, observation=%+v", calls, obs)
			}
			if tc.check == "" {
				if obs.State != "unavailable" || obs.Report != nil {
					t.Fatalf("wrong replay published after timeout: %+v", obs)
				}
			} else if obs.State != "complete" || !reflect.DeepEqual(obs.Report, report) {
				t.Fatalf("lost valid replay: %+v", obs)
			}
			got := exchangeTimeMeasurementResult(t, req, local, cfg)
			if !reflect.DeepEqual(got, local) {
				t.Fatalf("SSE changed native result or observation: got %+v, want %+v", got, local)
			}
			got.WorkMeasurementObservation = nil
			if !reflect.DeepEqual(got, native) {
				t.Fatalf("observation changed the native result: got %+v, want %+v", got, native)
			}
		})
	}
}

func TestRemoteInteractiveLocalityStaysDiagnostic(t *testing.T) {
	req, cfg := observedInteractiveRemoteRequest(), observerConfig()
	native := observedInteractiveRemoteResult(req, 1)
	receipt := observedInteractiveRemoteReceipt()
	report := receipt.Steps[0].Report
	report.Locality, report.Activity = localityEnvelopeReport().Locality, largeActivity(2)
	wire := native
	wire.WorkMeasurementObservation = &receipt
	if got := exchangeTimeMeasurementResult(t, req, wire, cfg); !reflect.DeepEqual(got, wire) {
		t.Fatalf("lost contestant counters or changed interactive WA: %+v", got)
	}
	disabled := cfg
	disabled.Observe = false
	if got := exchangeTimeMeasurementResult(t, req, wire, disabled); !reflect.DeepEqual(got, native) {
		t.Fatalf("unsolicited interactive observation changed the result: %+v", got)
	}
	*report.Activity.BoundedHops = report.Locality.SerialFar + 1
	got := exchangeTimeMeasurementResult(t, req, wire, cfg)
	if obs := got.WorkMeasurementObservation; obs == nil || obs.State != "unavailable" || obs.Report != nil || len(obs.Steps) != 0 {
		t.Fatalf("inconsistent interactive locality survived validation: %+v", obs)
	}
	got.WorkMeasurementObservation = nil
	if !reflect.DeepEqual(got, native) {
		t.Fatalf("invalid locality changed participant or judge accounting: %+v", got)
	}
}
