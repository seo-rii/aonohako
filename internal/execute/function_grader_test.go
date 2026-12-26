package execute

import (
	"errors"
	"strings"
	"testing"
	"time"

	"aonohako/internal/isolation/cgroup"
	"aonohako/internal/model"
	"aonohako/internal/platform"
)

func TestFunctionGraderStrictResult(t *testing.T) {
	for _, input := range []string{
		"{\"verdict\":\"accepted\",\"score\":1}",
		"{\"verdict\":\"wrong_answer\",\"score\":0.725,\"message\":\"private\"}",
		"{\"verdict\":\"wrong_answer\",\"score\":0}",
	} {
		result, err := readFunctionGraderResult(strings.NewReader(input))
		if err != nil || result.Message != "" {
			t.Fatalf("result rejected or leaked: %v %+v", err, result)
		}
	}
	for _, input := range []string{
		"{\"verdict\":\"accepted\",\"score\":0.725}",
		"{\"verdict\":\"wrong_answer\",\"score\":1}",
		"{\"verdict\":\"accepted\",\"score\":2}",
		"{\"verdict\":\"wrong_answer\",\"score\":-0.1}",
		"{\"verdict\":\"wrong_answer\",\"score\":null}",
		"{\"verdict\":\"wrong_answer\",\"score\":\"0.5\"}",
		"{\"verdict\":\"wrong_answer\",\"score\":0,\"score\":0.5}",
		"{\"verdict\":\"wrong_answer\",\"Score\":0.5}",
		"{\"verdict\":\"wrong_answer\",\"score\":0.5,\"message\":\"\xff\"}",
		"{\"verdict\":\"wrong_answer\",\"score\":0.5}{\"verdict\":\"accepted\",\"score\":1}",
		"{\"verdict\":\"wrong_answer\",\"score\":0.5,\"message\":null}",
	} {
		if _, err := readFunctionGraderResult(strings.NewReader(input)); err == nil {
			t.Fatalf("invalid result accepted: %q", input)
		}
	}
}

func TestFunctionGraderFailurePrecedenceAndRedaction(t *testing.T) {
	zero := 0
	req := &model.RunRequest{Limits: model.Limits{TimeMs: 1000, MemoryMB: 64}}
	participant := communicationProcessResult{started: true, participant: 0, request: req, result: execResult{Status: "OK", ExitCode: &zero}}
	manager := communicationProcessResult{started: true, manager: true, participant: -1, request: req, result: execResult{Status: "OK", ExitCode: &zero}}
	score := 0.725
	result := communicationManagerResult{Verdict: "wrong_answer", Score: &score, Message: "PRIVATE"}
	run := func(p, m communicationProcessResult, e error, fail *communicationProcessResult) model.RunResponse {
		return RedactFunctionGraderResponse(buildFunctionGraderResponse([]communicationProcessResult{p, m}, result, e, 1, 10, fail, time.Time{}, nil))
	}
	ok := run(participant, manager, nil, nil)
	if ok.Status != model.RunStatusWA || ok.Score == nil || *ok.Score != score || strings.Contains(ok.Reason, "PRIVATE") {
		t.Fatalf("fractional result lost or leaked: %+v", ok)
	}
	badManager := manager
	badManager.result = execResult{Status: model.RunStatusRE, Reason: "PRIVATE"}
	for _, r := range []model.RunResponse{run(participant, badManager, nil, nil), run(participant, manager, errors.New("PRIVATE"), nil)} {
		if r.Status != model.RunStatusInitFail || r.Score != nil || strings.Contains(r.Reason, "PRIVATE") {
			t.Fatalf("manager failure scored or leaked: %+v", r)
		}
	}
	badParticipant := participant
	badParticipant.result = execResult{Status: model.RunStatusTLE, Reason: "PRIVATE", VerdictSource: "wall_time"}
	r := run(badParticipant, manager, nil, &badParticipant)
	if r.Status != model.RunStatusTLE || r.Score == nil || *r.Score != 0 || strings.Contains(r.Reason, "PRIVATE") {
		t.Fatalf("participant failure hidden or leaked: %+v", r)
	}
	r = run(badParticipant, manager, nil, nil)
	if r.Status != model.RunStatusInitFail || r.Score != nil {
		t.Fatalf("incomplete contestant credited: %+v", r)
	}
	ok.Stdout = "PRIVATE"
	ok.Stderr = "PRIVATE"
	ok.Reason = "PRIVATE"
	ok = RedactFunctionGraderResponse(ok)
	if ok.Stdout != "" || ok.Stderr != "" || strings.Contains(ok.Reason, "PRIVATE") {
		t.Fatalf("private diagnostics leaked: %+v", ok)
	}
	if v, allowed := communicationMemoryWithinBudget(1, 64, 576); !allowed || v != 576 {
		t.Fatalf("single participant memory: %d/%t", v, allowed)
	}
	if _, allowed := communicationWorkspaceWithinBudget(1, 8<<20, 128<<20, 1<<30); !allowed {
		t.Fatal("one-participant workspace rejected")
	}
	if _, allowed := communicationWallAllowanceMs(platform.DeploymentTargetCloudRun, "", 1, 2, 1000); !allowed {
		t.Fatal("one-participant wall budget rejected")
	}
}

func TestFunctionGraderLateIndependentParticipantFaults(t *testing.T) {
	zero, fail := 0, 9
	req := &model.RunRequest{Limits: model.Limits{TimeMs: 1000, MemoryMB: 64}}
	now := time.Now()
	manager := communicationProcessResult{started: true, manager: true, request: req, participant: -1, completedAt: now, result: execResult{Status: "OK", ExitCode: &zero}}
	score := 0.625
	valid := communicationManagerResult{Verdict: "wrong_answer", Score: &score}
	makeParticipant := func(r execResult) communicationProcessResult {
		return communicationProcessResult{started: true, participant: 0, request: req, completedAt: now.Add(10 * time.Millisecond), result: r}
	}
	for _, tc := range []struct {
		name     string
		r        execResult
		deadline bool
		status   string
	}{
		{"late exit", execResult{Status: "OK", ExitCode: &fail}, false, model.RunStatusRE},
		{"late RSS breach", execResult{Status: "OK", ExitCode: &zero, MemoryKB: 65 * 1024}, false, model.RunStatusMLE},
		{"late CPU breach", execResult{Status: model.RunStatusRE, VerdictSource: "stream_io", CPUTimeMs: 1001}, false, model.RunStatusTLE},
		{"own deadline", execResult{Status: model.RunStatusTLE, VerdictSource: "wall_time"}, true, model.RunStatusTLE},
		{"unattributed pipe", execResult{Status: model.RunStatusRE, VerdictSource: "stream_io"}, false, model.RunStatusInitFail},
	} {
		t.Run(tc.name, func(t *testing.T) {
			p := makeParticipant(tc.r)
			if tc.deadline {
				p.wallDeadlineAt = now.Add(time.Millisecond)
			}
			out := RedactFunctionGraderResponse(buildFunctionGraderResponse([]communicationProcessResult{manager, p}, valid, nil, 1, 20, nil, time.Time{}, nil))
			if out.Status != tc.status || (tc.status == model.RunStatusInitFail && out.Score != nil) || (tc.status != model.RunStatusInitFail && (out.Score == nil || *out.Score != 0)) {
				t.Fatalf("late fault scored or misclassified: %+v", out)
			}
		})
	}
	p := makeParticipant(execResult{Status: model.RunStatusTLE, VerdictSource: "wall_time"})
	p.wallDeadlineAt = now.Add(time.Millisecond)
	// Independently failed manager completes before participant's own timeout.
	broken := manager
	broken.result = execResult{Status: model.RunStatusRE, VerdictSource: "exit_code"}
	out := RedactFunctionGraderResponse(buildFunctionGraderResponse([]communicationProcessResult{broken, p}, valid, nil, 1, 20, &p, time.Time{}, nil))
	if out.Status != model.RunStatusInitFail || out.Score != nil {
		t.Fatalf("manager error wrongly blamed contestant: %+v", out)
	}
	// Proven contestant timeout precedes coordinator's cancellation of manager.
	canceled := manager
	canceled.interrupted = true
	canceledAt := p.completedAt.Add(time.Millisecond)
	canceled.resultProtocolAt = canceledAt.Add(time.Millisecond)
	canceled.completedAt = canceledAt.Add(2 * time.Millisecond)
	canceled.result = execResult{Status: model.RunStatusTLE, VerdictSource: "wall_time"}
	afterFault := func(m communicationProcessResult, data string) model.RunResponse {
		result, err := readFunctionGraderResult(strings.NewReader(data))
		return RedactFunctionGraderResponse(buildFunctionGraderResponse([]communicationProcessResult{m, p}, result, err, 1, 20, &p, canceledAt, nil))
	}
	for _, data := range []string{
		"{\"verdict\":\"accepted\",\"score\":0.5}",
		"{\"verdict\":\"accepted\",\"score\":1,\"score\":0}",
		"{\"verdict\":\"accepted\"}",
		"{\"verdict\":false}",
		"invalid",
	} {
		out := afterFault(canceled, data)
		if out.Status != model.RunStatusInitFail || out.Score != nil {
			t.Fatalf("invalid manager protocol %q blamed contestant: %+v", data, out)
		}
	}
	for _, data := range []string{"", "{\"verdict\":\"accept", "{\"verdict\":\"accepted\",\"score\":1}"} {
		out := afterFault(canceled, data)
		if out.Status != model.RunStatusTLE || out.Score == nil || *out.Score != 0 {
			t.Fatalf("contestant timeout lost with manager output %q: %+v", data, out)
		}
	}
	earlyEOF := canceled
	earlyEOF.resultProtocolAt = p.completedAt
	earlyDeadline := canceled
	earlyDeadline.wallDeadlineAt = p.completedAt
	for _, m := range []communicationProcessResult{earlyEOF, earlyDeadline} {
		if out := afterFault(m, ""); out.Status != model.RunStatusInitFail || out.Score != nil {
			t.Fatalf("manager fault before cancellation blamed contestant: %+v", out)
		}
	}
	badExit := canceled
	badExit.result.ExitCode = &fail
	if out := afterFault(badExit, "{\"verdict\":\"accepted\",\"score\":1}"); out.Status != model.RunStatusInitFail || out.Score != nil {
		t.Fatalf("independent manager exit blamed contestant: %+v", out)
	}
}

func TestFunctionGraderParticipantLimit(t *testing.T) {
	memory := cgroup.Stats{MemoryEvents: map[string]int64{"max": 5, "oom": 1, "oom_kill": 1}}
	pids := cgroup.Stats{PidsEvents: map[string]int64{"max": 1}}
	mle := model.RunResponse{Status: model.RunStatusMLE, VerdictSource: "participant:0:memory_cgroup"}
	re := model.RunResponse{Status: model.RunStatusRE, VerdictSource: "participant:0:pids_cgroup_final"}
	if !functionGraderParticipantLimit(mle, memory, &memory) || !functionGraderParticipantLimit(re, pids, &pids) {
		t.Fatal("hierarchical cgroup events erased participant fault")
	}
	extraMemory := cgroup.Stats{MemoryEvents: map[string]int64{"max": 6, "oom": 1, "oom_kill": 1}}
	both := cgroup.Stats{MemoryEvents: memory.MemoryEvents, PidsEvents: pids.PidsEvents}
	if functionGraderParticipantLimit(mle, extraMemory, &memory) ||
		functionGraderParticipantLimit(re, both, &pids) ||
		functionGraderParticipantLimit(mle, memory, nil) ||
		functionGraderParticipantLimit(mle, memory, &cgroup.Stats{}) ||
		functionGraderParticipantLimit(model.RunResponse{Status: model.RunStatusAccepted, VerdictSource: "manager"}, memory, &memory) {
		t.Fatal("unattributed cgroup event ignored")
	}
}

func TestFunctionGraderManagerDeadlineIsInfrastructureFailure(t *testing.T) {
	zero := 0
	req := &model.RunRequest{Limits: model.Limits{TimeMs: 1000, MemoryMB: 64}}
	now := time.Now()
	p := communicationProcessResult{started: true, participant: 0, request: req, completedAt: now, result: execResult{Status: "OK", ExitCode: &zero}}
	m := communicationProcessResult{started: true, manager: true, participant: -1, request: req, completedAt: now, wallDeadlineAt: now.Add(-time.Millisecond), result: execResult{Status: "OK", ExitCode: &zero}}
	score := 1.0
	r := buildFunctionGraderResponse([]communicationProcessResult{p, m}, communicationManagerResult{Verdict: "accepted", Score: &score}, nil, 1, 1001, nil, time.Time{}, nil)
	if r.Status != model.RunStatusInitFail || r.Score != nil {
		t.Fatalf("manager deadline credited: %+v", r)
	}
}
