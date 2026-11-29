package execute

import (
	"context"
	"crypto/sha256"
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

func completedCPUFixture(t *testing.T, flagged bool) (*model.RunRequest, config.Config) {
	t.Helper()
	req, cfg := autoJudgeFixture(t)
	policy := &cfg.Execution.WorkMeasurement
	policy.ConfirmAutoTimeout = true
	admitted := automaticJudgeRequest(req, *policy, cfg.Execution.RuntimeTuning, cfg.Execution.RuntimeTuningProfiles)
	clock := effectiveWorkClock(admitted, *policy, cfg.Execution.RuntimeTuning)
	registry, err := durante.ParseJudgeCases(fmt.Sprintf(
		`{"schema":2,"cases":[{"problem_id":%q,"source_language":"CPP20","stdin_sha256":"%x","time_ms":%d,"wall_time_ms":%d,"memory_mb":%d,"model_binding":%q,"confirm_completed_cpu":%t}]}`,
		req.ProblemID, sha256.Sum256([]byte(req.Stdin)), req.Limits.TimeMs, req.Limits.WallTimeMs, req.Limits.MemoryMB, clock.ModelBinding(), flagged))
	if err != nil {
		t.Fatal(err)
	}
	policy.JudgeCases = registry
	return req, cfg
}

func TestCompletedCPUConfirmation(t *testing.T) {
	for _, tc := range []struct {
		name, status              string
		delta                     int
		flagged, confirm, invalid bool
	}{
		{"below", model.RunStatusAccepted, -1, true, false, false},
		{"equality", model.RunStatusWA, 0, true, false, false},
		{"AC over", model.RunStatusAccepted, 1, true, true, false},
		{"WA over", model.RunStatusWA, 1, true, true, false},
		{"disabled", model.RunStatusAccepted, 1, false, false, false},
		{"explicit raw CPU", model.RunStatusAccepted, 1, true, true, false},
		{"missing CPU", model.RunStatusAccepted, 1, true, false, true},
		{"zero raw CPU", model.RunStatusAccepted, 1, true, false, true},
		{"wrong binding", model.RunStatusAccepted, 1, true, false, true},
		{"inconsistent output", model.RunStatusAccepted, 1, true, false, true},
		{"wrong limits", model.RunStatusWA, 1, true, false, true},
		{"cancelled", model.RunStatusAccepted, 1, true, false, true},
	} {
		t.Run(tc.name, func(t *testing.T) {
			req, cfg := completedCPUFixture(t, tc.flagged)
			policy := &cfg.Execution.WorkMeasurement
			if err := ApplyJudgeWorkLimits(req, cfg.Execution); err != nil {
				t.Fatal(err)
			}
			clock := effectiveWorkClock(req, *policy, cfg.Execution.RuntimeTuning)
			if (req.CompletedCPUConfirmationClock != nil) != tc.flagged {
				t.Fatal("incorrect admission")
			}
			data, err := json.Marshal(req)
			if err != nil {
				t.Fatal(err)
			}
			var explicit model.RunRequest
			if err = json.Unmarshal(data, &explicit); err != nil {
				t.Fatal(err)
			}
			if err = ApplyJudgeWorkLimits(&explicit, cfg.Execution); err != nil || explicit.CompletedCPUConfirmationClock != nil || explicit.NativeOnClockTimeout != nil {
				t.Fatal("transport exposed automatic confirmation", err)
			}
			measured := judgeResponse(req, *policy, tc.status, 1234, "stdout")
			measured.MemoryKB = 1024
			measured.WorkMeasurement.REPBreakdown = &durante.REPBreakdown{Version: 1}
			measured.WorkMeasurementExecution.Clock = clock.Receipt(&durante.WorkClockProgress{Instructions: 1234})
			measured = finishWorkMeasurementJudge(req, measured, *policy)
			if measured.Status != tc.status {
				t.Fatal(measured.Status, measured.Reason)
			}
			measured.CPUTimeNs = uint64(int(clock.Budget) + tc.delta)
			ctx, cancel := context.WithCancel(context.Background())
			defer cancel()
			switch tc.name {
			case "explicit raw CPU":
				raw := measured.CPUTimeNs
				measured.RawCPUTimeNs = &raw
				measured.CPUTimeNs = 1
			case "missing CPU":
				measured.CPUTimeNs = 0
			case "zero raw CPU":
				measured.RawCPUTimeNs = new(uint64)
			case "wrong binding":
				measured.WorkMeasurementExecution.Clock.ModelBinding = "other-model"
			case "inconsistent output":
				*measured.WorkMeasurementExecution.OutputMatches = false
			case "wrong limits":
				measured.WorkMeasurementExecution.NominalLimits.TimeMs++
			}
			calls := 0
			var logs []string
			got := runWithNativeClockConfirmation(ctx, req, Hooks{OnLog: func(_, text string) { logs = append(logs, text) }},
				func(c context.Context, r *model.RunRequest, h Hooks) model.RunResponse {
					calls++
					if calls == 1 {
						h.OnLog("stdout", "provisional")
						if tc.name == "cancelled" {
							cancel()
						}
						return measured
					}
					if r != req.NativeOnClockTimeout || !r.SkipAutoJudge || r.WorkMeasurementJudge || c != ctx {
						t.Fatal("wrong native retry")
					}
					h.OnLog("stdout", "native")
					return model.RunResponse{Status: model.RunStatusTLE, VerdictSource: "cpu_time", CPUTimeNs: 42}
				})
			switch {
			case tc.invalid:
				if calls != 1 || got.Status != model.RunStatusInitFail || len(logs) != 0 || got.WorkMeasurementConfirmation != nil {
					t.Fatalf("invalid evidence %+v", got)
				}
			case tc.confirm:
				c := got.WorkMeasurementConfirmation
				if calls != 2 || got.Status != model.RunStatusTLE || got.CPUTimeNs != 42 || !reflect.DeepEqual(logs, []string{"native"}) ||
					c == nil || c.Version != 2 || c.TerminationSource != "stdout" || c.Reason != "completed_cpu_exceeds_nominal" || c.MeasuredVerdict != tc.status ||
					c.NominalTimeNs != clock.Budget || c.RawCPUTimeNs == nil || *c.RawCPUTimeNs != clock.Budget+1 ||
					!reflect.DeepEqual(c.Clock, *measured.WorkMeasurementExecution.Clock) {
					t.Fatalf("incorrect confirmation got %+v, receipt %+v", got, c)
				}
				wire, _ := json.Marshal(c)
				var round model.WorkMeasurementConfirmation
				if err := json.Unmarshal(wire, &round); err != nil || !reflect.DeepEqual(c, &round) {
					t.Fatalf("v2 round trip %s: %v", wire, err)
				}
			default:
				if calls != 1 || got.WorkMeasurementConfirmation != nil || got.Status != tc.status || !reflect.DeepEqual(logs, []string{"provisional"}) {
					t.Fatal("changed direct result", got.Status, got.Reason)
				}
			}
		})
	}
}

func TestRemoteCompletedCPUConfirmation(t *testing.T) {
	ordinary, cfg := completedCPUFixture(t, true)
	policy := cfg.Execution.WorkMeasurement
	calls := 0
	worker := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		calls++
		var wire model.RunRequest
		if err := json.NewDecoder(r.Body).Decode(&wire); err != nil {
			t.Error(err)
			return
		}
		w.Header().Set("Content-Type", "text/event-stream")
		var resp model.RunResponse
		switch calls {
		case 1:
			if !wire.WorkMeasurementJudge || !wire.JudgeCaseRequired || wire.JudgeClockBinding == "" ||
				wire.CompletedCPUConfirmationClock != nil || wire.NativeOnClockTimeout != nil {
				t.Error("incorrect measured request")
			}
			clock := effectiveWorkClock(&wire, policy, cfg.Execution.RuntimeTuning)
			resp = judgeResponse(&wire, policy, model.RunStatusAccepted, 1234, "stdout")
			resp.MemoryKB = 1024
			resp.WorkMeasurement.REPBreakdown = &durante.REPBreakdown{Version: 1}
			resp.WorkMeasurementExecution.Clock = clock.Receipt(&durante.WorkClockProgress{Instructions: 1234})
			resp = finishWorkMeasurementJudge(&wire, resp, policy)
		case 2:
			if r.Header.Get(NativeJudgeHeader) != "v1" || !ordinaryMeasurementRequest(&wire) || wire.Limits != ordinary.Limits {
				t.Error("incorrect native request")
			}
			resp = model.RunResponse{Status: model.RunStatusWA, VerdictSource: "stdout", Reason: "wrong output", CPUTimeMs: 1, CPUTimeNs: 1000000}
		default:
			t.Error("unexpected retry")
		}
		body, err := json.Marshal(resp)
		if err != nil {
			t.Error(err)
			return
		}
		fmt.Fprintf(w, "event: result\ndata: %s\n\n", body)
	}))
	defer worker.Close()
	cfg.Execution.Remote.URL = worker.URL
	got := newRemoteRunner(cfg).Run(context.Background(), ordinary, Hooks{})
	if calls != 2 || got.Status != model.RunStatusWA || got.CPUTimeNs != 1000000 ||
		got.WorkMeasurementConfirmation == nil || got.WorkMeasurementConfirmation.Version != 2 ||
		got.WorkMeasurementConfirmation.MeasuredVerdict != model.RunStatusAccepted {
		t.Fatalf("calls %d, status %s reason %s confirmation %+v", calls, got.Status, got.Reason, got.WorkMeasurementConfirmation)
	}
}

func TestQualifiedNonzeroExitCPUConfirmation(t *testing.T) {
	for _, tc := range []struct {
		name             string
		flagged, over    bool
		source           string
		exit             int
		invalid, confirm bool
	}{
		{"direct at exact limit", true, false, "exit_code", 1, false, false},
		{"over limit", true, true, "exit_code", 7, false, true},
		{"flag disabled", false, true, "exit_code", 1, false, false},
		{"signal remains separate", true, true, "signal", -1, false, false},
		{"invalid zero exit", true, true, "exit_code", 0, true, false},
		{"missing scheduled CPU", true, true, "exit_code", 1, true, false},
		{"mismatched limits", true, true, "exit_code", 1, true, false},
		{"wrong model", true, true, "exit_code", 1, true, false},
	} {
		t.Run(tc.name, func(t *testing.T) {
			req, cfg := completedCPUFixture(t, tc.flagged)
			if err := ApplyJudgeWorkLimits(req, cfg.Execution); err != nil {
				t.Fatal(err)
			}
			policy := cfg.Execution.WorkMeasurement
			clock := effectiveWorkClock(req, policy, cfg.Execution.RuntimeTuning)
			measured := judgeResponse(req, policy, model.RunStatusRE, 1234, tc.source)
			measured.MemoryKB = 1024
			measured.ExitCode = &tc.exit
			measured.WorkMeasurementExecution.Clock = clock.Receipt(nil)
			measured = finishWorkMeasurementJudge(req, measured, policy)
			measured.CPUTimeNs = clock.Budget
			if tc.over {
				measured.CPUTimeNs++
			}
			switch tc.name {
			case "missing scheduled CPU":
				measured.CPUTimeNs = 0
			case "mismatched limits":
				measured.WorkMeasurementExecution.NominalLimits.TimeMs++
			case "wrong model":
				measured.WorkMeasurementExecution.Clock.ModelBinding = "other"
			}
			calls := 0
			var output []string
			final := runWithNativeClockConfirmation(context.Background(), req, Hooks{OnLog: func(_, s string) { output = append(output, s) }}, func(_ context.Context, request *model.RunRequest, h Hooks) model.RunResponse {
				calls++
				if calls == 1 {
					h.OnLog("stdout", "measured")
					return measured
				}
				if request != req.NativeOnClockTimeout || !request.SkipAutoJudge {
					t.Fatal("wrong retry")
				}
				h.OnLog("stdout", "native")
				return model.RunResponse{Status: model.RunStatusTLE, VerdictSource: "cpu_time"}
			})
			c := final.WorkMeasurementConfirmation
			switch {
			case tc.invalid:
				if calls != 1 || c != nil || len(output) != 0 || final.Status != model.RunStatusInitFail {
					t.Fatalf("invalid exit receipt %+v, output %v", final, output)
				}
			case tc.confirm:
				if calls != 2 || final.Status != model.RunStatusTLE || !reflect.DeepEqual(output, []string{"native"}) || c == nil || c.Version != 3 || c.MeasuredExitCode != tc.exit || c.Reason != "nonzero_exit_cpu_exceeds_nominal" || c.MeasuredVerdict != model.RunStatusRE || c.TerminationSource != "exit_code" || c.NominalTimeNs != clock.Budget || c.RawCPUTimeNs == nil || *c.RawCPUTimeNs <= c.NominalTimeNs {
					t.Fatalf("did not confirm exit: %+v, receipt %+v", final, c)
				}
			default:
				if calls != 1 || c != nil || !reflect.DeepEqual(output, []string{"measured"}) || final.Status != model.RunStatusRE {
					t.Fatalf("changed original RE: %+v", final)
				}
			}
		})
	}
}
