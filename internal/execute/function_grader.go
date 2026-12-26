package execute

import (
	"bytes"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"math"
	"strings"
	"time"
	"unicode/utf8"

	"aonohako/internal/isolation/cgroup"
	"aonohako/internal/model"
)

var errFunctionGraderIncomplete = errors.New("incomplete function grader result")

func functionGraderDecodeError(err error) error {
	if errors.Is(err, io.EOF) || errors.Is(err, io.ErrUnexpectedEOF) {
		return errFunctionGraderIncomplete
	}
	return errors.New("invalid function grader result")
}

// Read only the private manager result descriptor. Participant stdout is
// an RPC data stream and can never select the score.
func readFunctionGraderResult(reader io.Reader) (communicationManagerResult, error) {
	data, err := io.ReadAll(io.LimitReader(reader, communicationResultMaxBytes+1))
	if err != nil || len(data) > communicationResultMaxBytes || !utf8.Valid(data) {
		return communicationManagerResult{}, fmt.Errorf("invalid function grader result")
	}
	decoder := json.NewDecoder(bytes.NewReader(data))
	token, err := decoder.Token()
	if err != nil || token != json.Delim('{') {
		return communicationManagerResult{}, functionGraderDecodeError(err)
	}
	seen := map[string]bool{}
	for decoder.More() {
		keyToken, err := decoder.Token()
		key, ok := keyToken.(string)
		if err != nil || !ok || seen[key] || (key != "verdict" && key != "score" && key != "message") {
			return communicationManagerResult{}, functionGraderDecodeError(err)
		}
		seen[key] = true
		var value json.RawMessage
		if err := decoder.Decode(&value); err != nil || bytes.Equal(value, []byte("null")) {
			return communicationManagerResult{}, functionGraderDecodeError(err)
		}
	}
	if _, err := decoder.Token(); err != nil || !seen["score"] || !seen["verdict"] {
		return communicationManagerResult{}, functionGraderDecodeError(err)
	}
	result, err := readCommunicationManagerResult(bytes.NewReader(data))
	if err != nil || !validFunctionGraderScore(result.Verdict, result.Score) {
		return communicationManagerResult{}, fmt.Errorf("invalid function grader verdict or score")
	}
	result.Message = ""
	return result, nil
}

func validFunctionGraderScore(verdict string, score *float64) bool {
	return score != nil && !math.IsNaN(*score) && !math.IsInf(*score, 0) && *score >= 0 && *score <= 1 &&
		((verdict == "accepted" && *score == 1) || (verdict == "wrong_answer" && *score < 1))
}

func buildFunctionGraderResponse(processes []communicationProcessResult, result communicationManagerResult, resultErr error,
	started int, elapsed int64, firstFailure *communicationProcessResult, canceledAt time.Time, contextErr error) model.RunResponse {
	response := model.RunResponse{Status: model.RunStatusInitFail, VerdictSource: "communication:incomplete", StartedParticipants: started, TimeMs: elapsed, WallTimeMs: elapsed}
	var manager, participant *communicationProcessResult
	for i := range processes {
		p := &processes[i]
		addCommunicationProcessUsage(&response, p.result)
		if p.manager {
			manager = p
		} else {
			participant = p
		}
	}
	if contextErr != nil || started != 1 || len(processes) != 2 || manager == nil || !manager.started || participant == nil || !participant.started {
		return response
	}
	if communicationParticipantInfrastructureFailure(*participant) {
		return response
	}
	managerDeadlineExpired := !manager.wallDeadlineAt.IsZero() && !manager.completedAt.Before(manager.wallDeadlineAt)
	validResult := resultErr == nil && validFunctionGraderScore(result.Verdict, result.Score)
	managerValid := !managerDeadlineExpired && !communicationProcessFailed(*manager) && validResult
	// A manager's own failure is not a contestant fault. If the coordinator
	// canceled an otherwise progressing manager after a proven participant
	// failure, the contestant verdict still stands. An earlier or independently
	// failed manager never turns its subsequent broken pipe into a zero score.
	if !managerValid {
		managerStatus, _, managerSource := communicationFinalProcessStatus(*manager)
		// Only a truncated result stream that ended after cancellation can
		// be explained by killing the manager. Malformed data is independent.
		interruptedResult := errors.Is(resultErr, errFunctionGraderIncomplete) &&
			manager.result.ExitCode == nil && !manager.resultProtocolAt.Before(canceledAt)
		canceledAfterParticipant := firstFailure != nil && !canceledAt.IsZero() && manager.interrupted &&
			!canceledAt.Before(firstFailure.completedAt) && !manager.completedAt.Before(canceledAt) &&
			(manager.result.ExitCode == nil || *manager.result.ExitCode == 0) &&
			managerStatus == model.RunStatusTLE && managerSource == "wall_time" &&
			(manager.wallDeadlineAt.IsZero() || manager.wallDeadlineAt.After(canceledAt)) &&
			(validResult || interruptedResult)
		if !canceledAfterParticipant {
			response.VerdictSource = "manager:failure"
			return response
		}
	}
	// Unlike legacy communication, this mode never grace-kills a participant
	// after a valid manager result. A late nonzero exit, resource breach or
	// own wall deadline is independent and must still produce zero credit.
	if firstFailure == nil && managerValid && communicationProcessFailed(*participant) &&
		communicationIndependentParticipantFault(*participant, time.Time{}) {
		firstFailure = participant
	}
	if firstFailure != nil {
		status, _, source := communicationFinalProcessStatus(*firstFailure)
		if status == "OK" {
			status = model.RunStatusRE
		}
		if status != model.RunStatusInitFail {
			response.Status = status
			response.VerdictSource = "participant:0:" + firstNonEmptyString(source, "runtime")
			zero := 0.0
			response.Score = &zero
		}
		return response
	}
	// The public wrapper must terminate cleanly to receive nonzero credit.
	if *result.Score > 0 && communicationProcessFailed(*participant) {
		response.VerdictSource = "communication:participant_incomplete"
		return response
	}
	response.Score = result.Score
	response.VerdictSource = "manager"
	response.Status = model.RunStatusWA
	if result.Verdict == "accepted" {
		response.Status = model.RunStatusAccepted
	}
	return response
}

// An aggregate cgroup normally includes its children's limit events. Only
// discount an exact match with an independently established contestant fault.
func functionGraderParticipantLimit(response model.RunResponse, aggregate cgroup.Stats, participant *cgroup.Stats) bool {
	if participant == nil || !strings.HasPrefix(response.VerdictSource, "participant:0:") {
		return false
	}
	if aggregate.OOMEvents() != participant.OOMEvents() || aggregate.MemoryMaxEvents() != participant.MemoryMaxEvents() ||
		aggregate.PidsMaxEvents() != participant.PidsMaxEvents() {
		return false
	}
	return (response.Status == model.RunStatusMLE && participant.MemoryLimitBreached(0)) ||
		(response.Status == model.RunStatusRE && participant.PidsLimitBreached())
}

// A private protocol may put hidden material even in participant stderr.
// Keep only scalar verdict and usage fields, also enforced at HTTP boundary.
func RedactFunctionGraderResponse(in model.RunResponse) model.RunResponse {
	out := model.RunResponse{Status: model.RunStatusInitFail, Reason: "isolated function grader failed", VerdictSource: "communication:failure",
		StartedParticipants: in.StartedParticipants, TimeMs: in.TimeMs, WallTimeMs: in.WallTimeMs, CPUTimeMs: in.CPUTimeMs, RawCPUTimeMs: in.RawCPUTimeMs, MemoryKB: in.MemoryKB}
	if in.StartedParticipants != 1 {
		return out
	}
	if in.VerdictSource == "manager" {
		verdict := ""
		if in.Status == model.RunStatusAccepted {
			verdict = "accepted"
		}
		if in.Status == model.RunStatusWA {
			verdict = "wrong_answer"
		}
		if validFunctionGraderScore(verdict, in.Score) {
			out.Status, out.Score, out.VerdictSource = in.Status, in.Score, "manager"
			out.Reason = ""
			if in.Status == model.RunStatusWA {
				out.Reason = "wrong answer"
			}
		}
		return out
	}
	if strings.HasPrefix(in.VerdictSource, "participant:0:") && in.Score != nil && *in.Score == 0 {
		switch in.Status {
		case model.RunStatusRE, model.RunStatusTLE, model.RunStatusMLE, model.RunStatusWLE:
			out.Status, out.Score, out.VerdictSource = in.Status, in.Score, "participant:0:runtime"
			out.Reason = ""
		}
	}
	return out
}
