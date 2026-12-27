package execute

import (
	"context"
	"strings"
	"testing"

	"aonohako/internal/config"
	"aonohako/internal/durante"
	"aonohako/internal/model"
	"aonohako/internal/runvalidation"
)

func TestStagedClockParticipantTotals(t *testing.T) {
	req := syntheticInteractiveBatchPipeline(4096)
	req.WorkMeasurement = true
	req.WorkMeasurementPeerTime = &model.PeerTimeRequest{Version: 2}
	p := req.Pipeline
	for i := range p.Programs {
		p.Programs[i].Lang = "PYTHON3"
	}
	p.FinalJudge.SPJ.Lang = "CPP20"
	p.ParticipantTotalLimits = &model.PipelineParticipantTotalLimits{TimeMs: 3000, MemoryMB: 128}
	p.Steps[1].Executor = p.Steps[0].Executor
	p.Steps[1].Outputs = []model.PipelineOutput{{ID: "evidence", Source: model.PipelineOutputSource{Kind: "interactor_output"}, MaxBytes: 4096}}
	p.FinalJudge.Actual = model.PipelineRef{Type: "artifact", ID: "evidence"}

	zero, wall := 0, int64(5)
	cpu, pairCPU := uint64(1_000_000), uint64(2_000_000)
	participant, interactor := int64(64*1024), int64(96*1024)
	resp := model.RunResponse{Status: model.RunStatusAccepted, VerdictSource: "final:spj"}
	for _, step := range p.Steps {
		role := func(name, program string, memory int64) model.PipelineRoleCPU {
			usage := &model.PeerClockUsage{CPUTimeNs: &cpu, WallTimeMs: &wall, MemoryKB: &memory}
			resp.WorkMeasurements = append(resp.WorkMeasurements, model.WorkMeasurementProcess{
				StepID: step.ID, Role: name, ProgramID: program, ExecutionStatus: "OK", ExitCode: &zero,
				TimeBudget: &model.PeerTimeBudgetResult{RawUsage: usage},
			})
			return model.PipelineRoleCPU{ProgramID: program, Status: model.RunStatusAccepted, ExitCode: &zero, CPUTimeMs: 1, CPUTimeNs: &cpu, MemoryKB: &memory}
		}
		resp.Steps = append(resp.Steps, model.StepResult{
			ID: step.ID, ProgramID: "participant", Status: model.RunStatusAccepted, VerdictSource: "interactor", ExitCode: &zero,
			TimeMs: wall, WallTimeMs: wall, CPUTimeMs: 2, CPUTimeNs: &pairCPU, MemoryKB: interactor,
			CPUTimeByRole: &model.PipelineRoleTimes{Contestant: role("contestant", "participant", participant), Interactor: role("interactor", "interactor", interactor)},
		})
	}
	resp.WorkMeasurements = append(resp.WorkMeasurements, model.WorkMeasurementProcess{
		Role: "checker", ProgramID: "checker", ExecutionStatus: "OK", ExitCode: &zero, TimeBudget: &model.PeerTimeBudgetResult{},
	})
	for _, row := range resp.WorkMeasurements {
		req.WorkMeasurementPeerTime.Budgets = append(req.WorkMeasurementPeerTime.Budgets, model.PeerTimeBudget{
			StepID: row.StepID, Role: row.Role, ProgramID: row.ProgramID, TimeMs: 2,
		})
	}
	if err := runvalidation.Validate(req); err != nil {
		t.Fatal(err)
	}
	resp = aggregateStepResponse(resp, resp.Steps)
	if err := validatePeerClockOutcome(req, resp); err == nil {
		t.Fatal("accepted totals including the interactor")
	}
	applyParticipantTotals(p, &resp)
	if err := validatePeerClockOutcome(req, resp); err != nil {
		t.Fatalf("rejected contestant-only totals: %v", err)
	}
	// The interactor still has the larger peak, so the step maximum is unchanged.
	otherPeak := participant + 1
	resp.WorkMeasurements[0].TimeBudget.RawUsage.MemoryKB = &otherPeak
	if err := validatePeerClockOutcome(req, resp); err == nil {
		t.Fatal("accepted contestant memory inconsistent with clock evidence")
	}
	resp.Steps[0].CPUTimeByRole.Contestant.MemoryKB = &otherPeak
	applyParticipantTotals(p, &resp)
	resp.Status, resp.VerdictSource = model.RunStatusMLE, "pipeline:participant_total_limits"
	resp.WorkMeasurements[4] = model.WorkMeasurementProcess{
		Role: "checker", ProgramID: "checker", ExecutionStatus: model.RunStatusInitFail, TerminationSource: "stage_not_started",
		TimeBudget: &model.PeerTimeBudgetResult{RawSource: "stage_not_started", Unavailable: "role_not_started"},
	}
	if err := validatePeerClockOutcome(req, resp); err != nil {
		t.Fatalf("rejected memory cutoff before checker: %v", err)
	}
}

func TestPipelineClocksPreserveUnstartedRolesOnPreparationFailure(t *testing.T) {
	t.Setenv("AONOHAKO_WORK_ROOT", t.TempDir())
	req := syntheticInteractiveBatchPipeline(4096)
	pipeline := req.Pipeline
	for i := range pipeline.Programs {
		pipeline.Programs[i].Lang = "PYTHON3"
	}
	pipeline.FinalJudge.SPJ.Lang = "CPP20"
	roles, err := stageWorkMeasurementRoles(req)
	if err != nil {
		t.Fatal(err)
	}
	plans := make(map[peerTimeIdentity]peerTimePlan, len(roles))
	for i, role := range roles {
		plans[peerTimeKey(role.role, role.programID, nil, role.stepID)] = peerTimePlan{role: role, order: i}
	}
	clocks := newStagedWorkClocks(plans, durante.Config{})
	service := New()
	tuning := config.DefaultRuntimeTuningConfig()
	// The unavailable meter stops preparation before either peer starts.
	result := service.runPipelineV1Private(context.Background(), req, tuning, clocks)
	if len(result.Steps) != 1 || result.Steps[0].ID != "phase1" || result.Steps[0].HandoffBytes != 0 ||
		result.Status != model.RunStatusInitFail || result.VerdictSource != "step:phase1" ||
		!strings.Contains(result.Reason, "durante preparation failed") || result.Score != nil {
		t.Fatalf("unavailable interactive stage advanced or was scored: %+v", result)
	}
	for i, row := range clocks.rows {
		if row.Role != roles[i].role || row.StepID != roles[i].stepID || row.ProgramID != roles[i].programID ||
			row.TerminationSource != "stage_not_started" || row.ExitCode != nil || row.Report != nil {
			t.Fatalf("unstarted role %d received evidence: %+v", i, row)
		}
	}

	// A checker that cannot be prepared also lacks execution evidence and a score.
	plan, err := compileExecutionPlan(req)
	if err != nil {
		t.Fatal(err)
	}
	result = service.runPipelineFinalJudge(context.Background(), req, plan.finalJudge, []byte("private handoff"), tuning, clocks)
	if result.Status != model.RunStatusInitFail || result.VerdictSource != "final:checker:spj" || result.Score != nil {
		t.Fatalf("unavailable checker became a contestant verdict: %+v", result)
	}
	checker := clocks.rows[len(clocks.rows)-1]
	if checker.Role != "checker" || checker.TerminationSource != "stage_not_started" || checker.Report != nil {
		t.Fatalf("unstarted checker received evidence: %+v", checker)
	}
	public := RedactPipelineResponse(result)
	if public.Reason != "pipeline initialization failed" {
		t.Fatalf("private checker diagnostics were exposed: %q", public.Reason)
	}
}
