package execute

import (
	"context"
	"errors"
	"strings"

	"aonohako/internal/model"
)

// Buffer the provisional output until the scoped confirmation policy chooses the final run.
func runWithNativeClockConfirmation(ctx context.Context, req *model.RunRequest, hooks Hooks, run func(context.Context, *model.RunRequest, Hooks) model.RunResponse) model.RunResponse {
	// Eligible batch cases have no sidecars. The ordinary runners cap log bytes
	// per stream before calling OnLog. Coalesce chunks to keep storage bounded
	// independently of how a worker fragments each stream.
	var stdout, stderr strings.Builder
	var provisional Hooks
	if hooks.OnLog != nil {
		provisional.OnLog = func(stream, chunk string) {
			switch stream {
			case "stdout":
				stdout.WriteString(chunk)
			case "stderr":
				stderr.WriteString(chunk)
			}
		}
	}
	measured := run(ctx, req, provisional)
	if err := ctx.Err(); err != nil {
		return model.RunResponse{Status: model.RunStatusInitFail, Reason: err.Error()}
	}
	var confirmation *model.WorkMeasurementConfirmation
	if measured.Status == model.RunStatusTLE {
		j := measured.WorkMeasurementJudgment
		execution := measured.WorkMeasurementExecution
		if measured.VerdictSource != "durante_judge" || j == nil || j.Verdict != model.RunStatusTLE || j.State != "budget_exceeded" ||
			(j.TerminationSource != "durante_work_clock" && j.TerminationSource != "durante_work_clock_final") ||
			execution == nil || execution.Clock == nil || execution.Clock.Progress == nil {
			return model.RunResponse{Status: model.RunStatusInitFail, Reason: "automatic judge timeout without a verified work-clock crossing"}
		}
		confirmation = &model.WorkMeasurementConfirmation{
			Version: 1, TerminationSource: j.TerminationSource,
			Clock: *execution.Clock, RawCPUTimeNs: judgeRawCPUTimeNs(measured),
		}
	} else if req.CompletedCPUConfirmationClock != nil && (measured.Status == model.RunStatusAccepted || measured.Status == model.RunStatusWA) {
		var err error
		confirmation, err = completedCPUConfirmation(req, measured)
		if err != nil {
			return model.RunResponse{Status: model.RunStatusInitFail, Reason: err.Error()}
		}
	}
	if confirmation != nil {
		native := run(ctx, req.NativeOnClockTimeout, hooks)
		native.WorkMeasurementConfirmation = confirmation
		return native
	}
	if hooks.OnLog != nil {
		if stdout.Len() != 0 {
			hooks.OnLog("stdout", stdout.String())
		}
		if stderr.Len() != 0 {
			hooks.OnLog("stderr", stderr.String())
		}
	}
	return measured
}

// Both execution transports have finalized or independently checked the first verdict.
// Bind its complete work, original limits and output to the automatic admission
// before using scheduled target CPU to decide whether to request a native run.
func completedCPUConfirmation(req *model.RunRequest, measured model.RunResponse) (*model.WorkMeasurementConfirmation, error) {
	clock := req.CompletedCPUConfirmationClock
	j, execution := measured.WorkMeasurementJudgment, measured.WorkMeasurementExecution
	if measured.VerdictSource != "durante_judge" || j == nil || j.Verdict != measured.Status || j.State != "complete" ||
		execution == nil || execution.State != "complete" || j.TerminationSource != "stdout" || execution.TerminationSource != "stdout" ||
		execution.NominalLimits != req.Limits || j.NominalTimeMs != int64(req.Limits.TimeMs) ||
		measured.ExitCode == nil || *measured.ExitCode != 0 || execution.OutputMatches == nil ||
		*execution.OutputMatches != (measured.Status == model.RunStatusAccepted) || validateRemoteWorkClock(req, measured, clock) != nil {
		return nil, errors.New("automatic judge completion without verified terminal clock and output")
	}
	cpu := judgeRawCPUTimeNs(measured)
	if cpu == nil || *cpu == 0 {
		return nil, errors.New("scheduled target CPU is unavailable for automatic completion confirmation")
	}
	if *cpu <= clock.Budget {
		return nil, nil
	}
	return &model.WorkMeasurementConfirmation{Version: 2, Reason: "completed_cpu_exceeds_nominal",
		TerminationSource: j.TerminationSource, MeasuredVerdict: measured.Status, NominalTimeNs: clock.Budget,
		Clock: *execution.Clock, RawCPUTimeNs: cpu}, nil
}
