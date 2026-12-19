package execute

import (
	"encoding/json"
	"testing"

	"aonohako/internal/durante"
	"aonohako/internal/model"
)

// Two individually rounded samples can add up to more milliseconds than
// rounding their sum. A stale step can also make those totals appear to agree.
func TestRemoteBatchObservationChecksIndividualStepCPU(t *testing.T) {
	cfg, batch := observerConfig(), observerRequest()
	programs := []model.RunProgram{{ID: "p", Lang: batch.Lang}}
	report := completeEnvelopeReport()
	report.CPUIDProfile = cfg.CPUIDProfile
	for _, kind := range []string{"steps", "pipeline"} {
		t.Run(kind, func(t *testing.T) {
			req := &model.RunRequest{}
			primary := model.RunResponse{Status: model.RunStatusAccepted}
			first, last := uint64(4_000_001), uint64(5_000_001)
			rows := []model.StepResult{
				{ID: "first", ProgramID: "p", Status: model.RunStatusAccepted, ExitCode: new(int), CPUTimeMs: 5, CPUTimeNs: &first},
				{ID: "last", ProgramID: "p", Status: model.RunStatusAccepted, ExitCode: new(int), CPUTimeMs: 6, CPUTimeNs: &last},
			}
			if kind == "steps" {
				req.Programs = programs
				req.Steps = []model.RunStep{
					{ID: "first", ProgramID: "p", Limits: batch.Limits, Handoff: &model.StepHandoff{ID: "text"}},
					{ID: "last", ProgramID: "p", Limits: batch.Limits, StdinFrom: "text"},
				}
				primary.VerdictSource, rows[1].VerdictSource = "step:last:stdout", "stdout"
			} else {
				executor := model.PipelineExecutor{Kind: "batch", ProgramID: "p"}
				req.Pipeline = &model.PipelineV1{Version: 1, Programs: programs, Steps: []model.PipelineStep{
					{ID: "first", Limits: batch.Limits, Executor: executor},
					{ID: "last", Limits: batch.Limits, Executor: executor},
				}}
				primary.VerdictSource = "final:diff"
			}
			block := model.WorkMeasurementObservation{Version: 2, Authority: durante.Authority, State: kind}
			for _, row := range rows {
				block.Steps = append(block.Steps, model.PipelineStepObservation{StepID: row.ID, ProgramID: row.ProgramID,
					State: "complete", OutputCheck: "native_output", Report: report})
			}
			check := func(wantFirst, wantLast string) {
				t.Helper()
				raw, err := json.Marshal(block)
				if err != nil {
					t.Fatal(err)
				}
				got := remoteObservation(req, aggregateStepResponse(primary, rows), cfg, raw)
				if got == nil || got.State != kind || len(got.Steps) != 2 {
					t.Fatalf("lost step observations: %+v", got)
				}
				for i, want := range []string{wantFirst, wantLast} {
					row := got.Steps[i]
					if row.State != want || (row.Report != nil) != (want == "complete") {
						t.Errorf("step %d (%d ms) expected %s, got %+v", i, rows[i].CPUTimeMs, want, row)
					}
				}
			}
			check("complete", "complete")
			rows[0].CPUTimeMs--
			check("unavailable", "complete")
			rows[0].CPUTimeMs++
			rows[1].CPUTimeMs--
			check("complete", "unavailable")
			rows[1].CPUTimeNs = nil
			check("complete", "complete") // Older workers provide only milliseconds.

			if kind == "pipeline" {
				// Each peer rounds up independently. The valid 11 ms sum exceeds
				// the contestant's limit even though each role finished in time.
				req.Pipeline.Steps[1].Executor = model.PipelineExecutor{
					Kind: "interactive", ParticipantProgramID: "p", InteractorProgramID: "judge",
				}
				block.Steps[1].OutputCheck = "interactive_transcript"
				total := first + last
				rows[1].VerdictSource, rows[1].CPUTimeMs, rows[1].CPUTimeNs = "interactor", 11, &total
				rows[1].CPUTimeByRole = &model.PipelineRoleTimes{
					Contestant: model.PipelineRoleCPU{ProgramID: "p", Status: model.RunStatusAccepted, ExitCode: new(int), CPUTimeMs: 5, CPUTimeNs: &first},
					Interactor: model.PipelineRoleCPU{ProgramID: "judge", Status: model.RunStatusAccepted, ExitCode: new(int), CPUTimeMs: 6, CPUTimeNs: &last},
				}
				check("complete", "complete")
			}
		})
	}
}
