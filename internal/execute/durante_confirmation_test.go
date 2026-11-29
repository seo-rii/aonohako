package execute

import (
	"context"
	"encoding/json"
	"fmt"
	"net/http"
	"net/http/httptest"
	"reflect"
	"strings"
	"testing"

	"aonohako/internal/config"
	"aonohako/internal/durante"
	"aonohako/internal/model"
)

func TestAutomaticClockConfirmationAdmission(t *testing.T) {
	for _, enabled := range []bool{false, true} {
		req, cfg := autoJudgeFixture(t)
		cfg.Execution.WorkMeasurement.ConfirmAutoTimeout = enabled
		original := *req
		if err := ApplyJudgeWorkLimits(req, cfg.Execution); err != nil {
			t.Fatal(err)
		}
		if !req.WorkMeasurementJudge || (req.NativeOnClockTimeout != nil) != enabled {
			t.Fatalf("unexpected auto admission for confirmation=%v", enabled)
		}
		if enabled {
			original.SkipAutoJudge = true
			if !reflect.DeepEqual(req.NativeOnClockTimeout, &original) {
				t.Fatal("native rerun changed the original request")
			}
		}
		data, err := json.Marshal(req)
		if err != nil {
			t.Fatal(err)
		}
		var worker model.RunRequest
		if err := json.Unmarshal(data, &worker); err != nil {
			t.Fatal(err)
		}
		if err := ApplyJudgeWorkLimits(&worker, cfg.Execution); err != nil {
			t.Fatal(err)
		}
		if !worker.WorkMeasurementJudge || worker.NativeOnClockTimeout != nil {
			t.Fatal("explicit or forwarded measurement must stay a single attempt")
		}
	}
}

func TestNativeClockConfirmation(t *testing.T) {
	for _, tc := range []struct {
		name, status, state, source string
		cancel, confirm, invalid    bool
		missingClock, nativeFailure bool
	}{
		{name: "poll crossing", status: model.RunStatusTLE, state: "budget_exceeded", source: "durante_work_clock", confirm: true},
		{name: "terminal crossing", status: model.RunStatusTLE, state: "budget_exceeded", source: "durante_work_clock_final", confirm: true},
		{name: "native fails to start", status: model.RunStatusTLE, state: "budget_exceeded", source: "durante_work_clock", confirm: true, nativeFailure: true},
		{name: "missing clock receipt", status: model.RunStatusTLE, state: "budget_exceeded", source: "durante_work_clock", missingClock: true, invalid: true},
		{name: "completed clock AC", status: model.RunStatusAccepted, state: "complete", source: "stdout"},
		{name: "completed clock WA", status: model.RunStatusWA, state: "complete", source: "stdout"},
		{name: "raw watchdog", status: model.RunStatusInitFail, state: "resource_exhausted", source: "wall_time"},
		{name: "nominal memory withheld", status: model.RunStatusInitFail, state: "budget_exceeded", source: "durante_work_clock"},
		{name: "unexpected timeout", status: model.RunStatusTLE, state: "complete", source: "stdout", invalid: true},
		{name: "canceled clock", status: model.RunStatusTLE, state: "budget_exceeded", source: "durante_work_clock", cancel: true},
	} {
		t.Run(tc.name, func(t *testing.T) {
			req, cfg := autoJudgeFixture(t)
			cfg.Execution.WorkMeasurement.ConfirmAutoTimeout = true
			if err := ApplyJudgeWorkLimits(req, cfg.Execution); err != nil {
				t.Fatal(err)
			}
			ctx, cancel := context.WithCancel(context.Background())
			defer cancel()
			first := model.RunResponse{Status: tc.status, VerdictSource: "durante_judge", WorkMeasurementJudgment: &model.WorkMeasurementJudgment{
				Verdict: tc.status, State: tc.state, TerminationSource: tc.source,
			}}
			plan := effectiveWorkClock(req, cfg.Execution.WorkMeasurement, cfg.Execution.RuntimeTuning)
			clock := plan.Receipt(&durante.WorkClockProgress{Instructions: 90_000_000})
			meterCPU := uint64(123_456_789)
			first.CPUTimeNs = meterCPU
			if !tc.missingClock {
				first.WorkMeasurementExecution = &model.WorkMeasurementExecution{State: tc.state, TerminationSource: tc.source, Clock: clock}
			}
			second := model.RunResponse{Status: model.RunStatusWA, VerdictSource: "stdout", Stdout: "native", CPUTimeNs: 789}
			if tc.nativeFailure {
				second = model.RunResponse{Status: model.RunStatusInitFail, Reason: "native setup failed"}
			}
			var logs []string
			hooks := Hooks{OnLog: func(stream, chunk string) { logs = append(logs, stream+"="+chunk) }}
			calls := 0
			result := runWithNativeClockConfirmation(ctx, req, hooks, func(attemptCtx context.Context, r *model.RunRequest, h Hooks) model.RunResponse {
				calls++
				if attemptCtx != ctx {
					t.Fatal("caller cancellation was detached")
				}
				if calls == 1 {
					if r != req || h.OnImage != nil {
						t.Fatal("unexpected clock request or hooks")
					}
					h.OnLog("stdout", "cl")
					h.OnLog("stdout", "ock")
					h.OnLog("stderr", "diagnostic")
					if len(logs) != 0 {
						t.Fatal("provisional output escaped")
					}
					if tc.cancel {
						cancel()
					}
					return first
				}
				if calls != 2 || r != req.NativeOnClockTimeout || !ordinaryMeasurementRequest(r) || !r.SkipAutoJudge || r.Limits != req.Limits {
					t.Fatal("unexpected native request or repeated confirmation")
				}
				h.OnLog("stdout", "native")
				return second
			})
			switch {
			case tc.cancel || tc.invalid:
				if calls != 1 || result.Status != model.RunStatusInitFail || len(logs) != 0 || result.WorkMeasurementJudgment != nil {
					t.Fatal("invalid verdict or cancellation escaped", calls, result, logs)
				}
			case tc.confirm:
				second.WorkMeasurementConfirmation = &model.WorkMeasurementConfirmation{
					Version: 1, TerminationSource: tc.source, Clock: *clock, RawCPUTimeNs: &meterCPU,
				}
				if calls != 2 || !reflect.DeepEqual(result, second) || !reflect.DeepEqual(logs, []string{"stdout=native"}) {
					t.Fatal("native run does not own the result and logs", calls, result, logs)
				}
			default:
				if calls != 1 || !reflect.DeepEqual(result, first) || !reflect.DeepEqual(logs, []string{"stdout=clock", "stderr=diagnostic"}) {
					t.Fatal("single measured result lost", calls, result, logs)
				}
			}
		})
	}
}

func TestRemoteRunnerRejectsWorkerClockConfirmation(t *testing.T) {
	remote := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "text/event-stream")
		fmt.Fprint(w, "event: result\ndata: "+`{"status":"Accepted","work_measurement_confirmation":{"version":1}}`+"\n\n")
	}))
	defer remote.Close()
	runner := newRemoteRunner(config.Config{Execution: config.ExecutionConfig{Remote: config.RemoteExecutorConfig{URL: remote.URL}}})
	got := runner.Run(context.Background(), &model.RunRequest{}, Hooks{})
	if got.Status != model.RunStatusInitFail || got.WorkMeasurementConfirmation != nil || !strings.Contains(got.Reason, "unsolicited native clock confirmation") {
		t.Fatalf("accepted worker-generated confirmation: %+v", got)
	}
}
