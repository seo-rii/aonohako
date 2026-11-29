package execute

import (
	"context"
	"strings"

	"aonohako/internal/model"
)

// The first attempt has an operator-selected upper clock. Only an authenticated
// work-clock crossing can start a second execution under the original limits.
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
	if measured.Status == model.RunStatusTLE {
		j := measured.WorkMeasurementJudgment
		if measured.VerdictSource != "durante_judge" || j == nil || j.Verdict != model.RunStatusTLE || j.State != "budget_exceeded" ||
			(j.TerminationSource != "durante_work_clock" && j.TerminationSource != "durante_work_clock_final") {
			return model.RunResponse{Status: model.RunStatusInitFail, Reason: "automatic judge timeout without a verified work-clock crossing"}
		}
		return run(ctx, req.NativeOnClockTimeout, hooks)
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
