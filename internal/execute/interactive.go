package execute

import (
	"context"
	"fmt"
	"io"
	"log/slog"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"sync/atomic"
	"syscall"
	"time"

	"aonohako/internal/config"
	"aonohako/internal/durante"
	"aonohako/internal/model"
	"aonohako/internal/profiles"
	"aonohako/internal/runvalidation"
	"aonohako/internal/timing"
)

const interactiveAcceptedGrace = 100 * time.Millisecond

type interactiveRunResult struct {
	response              model.RunResponse
	participantStdout     []byte
	participantFileOutput []byte
	participantFileErr    error
	interactorOutputBytes int64
	interactorOutputErr   error
}

type interactivePipeWriter struct {
	w              io.WriteCloser
	transcript     *interactiveTranscript
	fromContestant bool
	closed         atomic.Bool
	errMu          sync.Mutex
	err            error
}

func (w *interactivePipeWriter) Write(p []byte) (int, error) {
	if w != nil && w.transcript != nil {
		w.transcript.begin(false)
	}
	if w == nil || w.w == nil || w.closed.Load() {
		if w != nil {
			w.recordError(io.ErrClosedPipe)
			if w.transcript != nil {
				w.transcript.end(w.fromContestant, p, false, false)
			}
		}
		return 0, io.ErrClosedPipe
	}
	n, err := w.w.Write(p)
	if w.transcript != nil {
		w.transcript.end(w.fromContestant, p, false, n == len(p) && err == nil)
	}
	w.recordError(err)
	return n, err
}

// Keep draining the interactor's stdout after the contestant closes stdin.
// Returning a peer-close error to os/exec closes the read end and a second
// part of the final reply can then raise SIGPIPE before the meter flushes.
// The pipe retains the error for reconciliation once both exit codes are
// known. The capture limit and failed transcript still apply.
type interactorReplyWriter struct{ to *interactivePipeWriter }

func (w interactorReplyWriter) Write(p []byte) (int, error) {
	n, err := w.to.Write(p)
	if err != nil && isExpectedPostExitStdinRelayError(err) {
		return len(p), nil
	}
	return n, err
}

func (w *interactivePipeWriter) Close() {
	if w == nil || w.w == nil {
		return
	}
	if w.closed.CompareAndSwap(false, true) {
		if w.transcript != nil {
			w.transcript.begin(true)
		}
		err := w.w.Close()
		if w.transcript != nil {
			w.transcript.end(w.fromContestant, nil, true, err == nil)
		}
		w.recordError(err)
	}
}

func (w *interactivePipeWriter) recordError(err error) {
	if w == nil || err == nil {
		return
	}
	w.errMu.Lock()
	defer w.errMu.Unlock()
	if w.err == nil {
		w.err = err
	}
}

func (w *interactivePipeWriter) Err() error {
	if w == nil {
		return nil
	}
	w.errMu.Lock()
	defer w.errMu.Unlock()
	return w.err
}

func (s *Service) runInteractive(ctx context.Context, req *model.RunRequest, hooks Hooks, tuning config.RuntimeTuningConfig, plans map[peerTimeIdentity]peerTimePlan) model.RunResponse {
	return s.runInteractiveExecution(ctx, req, nil, 0, nil, 0, false, hooks, tuning, plans).response
}

func (s *Service) runInteractiveExecution(ctx context.Context, req *model.RunRequest, stdin io.Reader, stdinMaxBytes int64, interactorOutputDest io.Writer, interactorOutputMaxBytes int64, captureParticipantStdout bool, hooks Hooks, tuning config.RuntimeTuningConfig, plans map[peerTimeIdentity]peerTimePlan) interactiveRunResult {
	startWall := timing.MonotonicNow()
	if req.Interactor == nil {
		return interactiveRunResult{response: model.RunResponse{Status: model.RunStatusInitFail, Reason: "interactor is required"}}
	}
	if reason := s.networkRequestRejection(req.EnableNetwork); reason != "" {
		return interactiveRunResult{response: model.RunResponse{
			Status: model.RunStatusInitFail,
			Reason: reason,
		}}
	}
	if len(req.SidecarOutputs) > maxSidecarOutputSpecs {
		return interactiveRunResult{response: model.RunResponse{Status: model.RunStatusInitFail, Reason: fmt.Sprintf("too many sidecar outputs: max %d", maxSidecarOutputSpecs)}}
	}
	if len(req.Binaries) > maxBinaryFiles {
		return interactiveRunResult{response: model.RunResponse{Status: model.RunStatusInitFail, Reason: fmt.Sprintf("too many binaries: max %d", maxBinaryFiles)}}
	}
	if len(req.Binaries) == 0 {
		return interactiveRunResult{response: model.RunResponse{Status: model.RunStatusInitFail, Reason: "no binaries"}}
	}

	interactorReq := interactorRunRequest(req)
	clocked := req.WorkMeasurementPeerTime != nil && req.WorkMeasurementPeerTime.Version == 2
	if clocked {
		contestantReq := *req
		req = &contestantReq
		applyPeerWorkClock(req, plans[peerTimeKey("contestant", "contestant", nil)])
		applyPeerWorkClock(interactorReq, plans[peerTimeKey("interactor", "interactor", nil)])
	}
	contestantWorkDir, contestantWS, contestantArgs, contestantInit := prepareInteractiveCommand(req, tuning, "contestant")
	if contestantInit != nil {
		return interactiveRunResult{response: *contestantInit}
	}
	defer os.RemoveAll(contestantWorkDir)

	interactorWorkDir, interactorWS, interactorArgs, interactorInit := prepareInteractiveCommand(interactorReq, tuning, "interactor")
	if interactorInit != nil {
		return interactiveRunResult{response: *interactorInit}
	}
	defer os.RemoveAll(interactorWorkDir)
	if err := validateInteractivePeerRuntimeIsolation(req.Lang, interactorReq.Lang); err != nil {
		return interactiveRunResult{response: model.RunResponse{Status: model.RunStatusInitFail, Reason: err.Error()}}
	}

	var err error
	var contestantMeter, interactorMeter *durante.Session
	contestantMeter, err = s.prepareContestantDurante(ctx, contestantWS, req)
	if err != nil {
		return interactiveRunResult{response: model.RunResponse{Status: model.RunStatusInitFail, Reason: "contestant durante preparation failed: " + err.Error()}}
	}
	if req.WorkMeasurement {
		interactorMeter, err = durante.Prepare(ctx, interactorWS.RootDir, s.workMeasurement, interactorReq.Lang, int(interactiveJudgeSandboxUID), int(interactiveJudgeSandboxGID))
		if err != nil {
			return interactiveRunResult{response: model.RunResponse{Status: model.RunStatusInitFail, Reason: "interactor durante preparation failed: " + err.Error()}}
		}
	}

	var inputPath string
	if stdin != nil {
		if stdinMaxBytes <= 0 {
			stdinMaxBytes = runvalidation.MaxTextFieldBytes
		}
		inputPath, err = writeTempFileFromReader(filepath.Join(interactorWS.RootDir, ".tmp"), "interactive-input-*", stdin, stdinMaxBytes)
	} else {
		inputPath, err = writeStdinTempFile(ctx, filepath.Join(interactorWS.RootDir, ".tmp"), "interactive-input-*", req, "")
	}
	if err != nil {
		return interactiveRunResult{response: model.RunResponse{Status: model.RunStatusInitFail, Reason: "interactive input materialization failed: " + err.Error()}}
	}
	answerPath, err := writeTempFile(filepath.Join(interactorWS.RootDir, ".tmp"), "interactive-answer-*", req.ExpectedStdout)
	if err != nil {
		return interactiveRunResult{response: model.RunResponse{Status: model.RunStatusInitFail, Reason: "interactive answer materialization failed: " + err.Error()}}
	}
	outputPath := filepath.Join(interactorWS.RootDir, ".tmp", "interactive-output")
	interactorArgs = append(interactorArgs, inputPath, outputPath, answerPath)

	// Retain bounded stdout capture but pass each peer's stdin as an OS pipe
	// directly. Avoid the io.Pipe -> stdin copy goroutine on each exchange.
	contestantInR, contestantInW, err := os.Pipe()
	if err != nil {
		return interactiveRunResult{response: model.RunResponse{Status: model.RunStatusInitFail, Reason: "contestant input pipe failed: " + err.Error()}}
	}
	interactorInR, interactorInW, err := os.Pipe()
	if err != nil {
		_ = contestantInR.Close()
		_ = contestantInW.Close()
		return interactiveRunResult{response: model.RunResponse{Status: model.RunStatusInitFail, Reason: "interactor input pipe failed: " + err.Error()}}
	}
	transcript, _ := ctx.Value(interactiveTranscriptKey{}).(*interactiveTranscript)
	capture, _ := ctx.Value(standaloneInteractiveCaptureKey{}).(*standaloneInteractiveCapture)
	if capture != nil {
		transcript = &capture.trace
		capture.tuning = tuning
	}
	contestantIn := &interactivePipeWriter{w: contestantInW, transcript: transcript}
	interactorIn := &interactivePipeWriter{w: interactorInW, transcript: transcript, fromContestant: true}
	defer contestantInR.Close()
	defer interactorInR.Close()
	defer contestantIn.Close()
	defer interactorIn.Close()

	contestantCtx, stopContestant := context.WithCancelCause(ctx)
	interactorCtx, stopInteractor := context.WithCancelCause(ctx)
	cancelContestant := func() { stopContestant(context.Canceled) }
	cancelInteractor := func() { stopInteractor(context.Canceled) }
	deadlineCause := error(context.Canceled)
	if clocked {
		deadlineCause = context.DeadlineExceeded
	}
	defer cancelContestant()
	defer cancelInteractor()

	var contestantDeadlineHit atomic.Bool
	var contestantFinished atomic.Bool
	var interactorFinished atomic.Bool
	var contestantCanceledByInteractor atomic.Bool
	// Explicit walls remain hard deadlines; implicit walls cover both
	// protocol waits and the CPU allowance on this calibrated host.
	contestantLimitMs := executionWallTimeMs(req.Limits, true, s.cpuNormalizer.WallLimitMillis)
	interactorLimitMs := executionWallTimeMs(interactorReq.Limits, true, s.cpuNormalizer.WallLimitMillis)
	contestantLimit := time.Duration(contestantLimitMs) * time.Millisecond
	interactorLimit := time.Duration(interactorLimitMs) * time.Millisecond
	startupLimit := max(stdinURLDownloadTimeout, contestantLimit, interactorLimit)
	timers := newInteractiveExecutionTimers(ctx, startupLimit, contestantLimit, interactorLimit, func() {
		if contestantFinished.Load() {
			return
		}
		contestantDeadlineHit.Store(true)
		stopContestant(deadlineCause)
		cancelInteractor()
	}, func() {
		if interactorFinished.Load() {
			return
		}
		if !contestantFinished.Load() {
			contestantCanceledByInteractor.Store(true)
		}
		stopInteractor(deadlineCause)
		cancelContestant()
	}, func() {
		stopContestant(deadlineCause)
		stopInteractor(deadlineCause)
	})
	defer timers.stop()

	contestantCh := make(chan execResult, 1)
	interactorCh := make(chan execResult, 1)
	// Each channel synchronizes the corresponding completion flag. Capture
	// cancellation before coordination cancels already-finished peers.
	var contestantInterrupted, interactorInterrupted bool
	var contestantCause, interactorCause error
	go func() {
		res := executeSandboxCommandWithStreams(
			contestantCtx,
			contestantWS,
			contestantArgs,
			req,
			sandboxStreamConfig{
				stdinFile:       contestantInR,
				stdout:          interactorIn,
				onStdoutDone:    interactorIn.Close,
				onTargetReady:   func() { timers.targetReady(0) },
				targetRelease:   timers.release,
				startWallTimer:  func() bool { return contestantCtx.Err() == nil },
				cpuNormalizer:   s.cpuNormalizer,
				workMeasurement: contestantMeter,
			},
			hooks,
			outputLimitBytes(req),
			tuning,
			s.cgroupParentDir,
		)
		contestantInterrupted = contestantCtx.Err() != nil
		contestantCause = peerWorkClockCause(ctx, contestantCtx)
		contestantFinished.Store(true)
		timers.finish(0)
		if clocked {
			if len(req.DisallowedCPUFeatures) > 0 && res.VerdictSource != "durante_work_clock_cleanup" {
				res.WorkMeasurement = collectCPUFeatureResult(req.DisallowedCPUFeatures, &res, contestantMeter)
			}
			if !pendingInteractiveRelay(&res) {
				finishPeerWorkClock(req, contestantMeter, &res, contestantCause, "contestant")
			}
		}
		contestantCh <- res
	}()
	go func() {
		res := executeSandboxCommandWithStreams(
			interactorCtx,
			interactorWS,
			interactorArgs,
			interactorReq,
			sandboxStreamConfig{
				stdinFile:      interactorInR,
				stdout:         interactorReplyWriter{contestantIn},
				onStdoutDone:   contestantIn.Close,
				onTargetReady:  func() { timers.targetReady(1) },
				targetRelease:  timers.release,
				startWallTimer: func() bool { return interactorCtx.Err() == nil },
				identity: sandboxIdentity{
					uid: interactiveJudgeSandboxUID,
					gid: interactiveJudgeSandboxGID,
				},
				cpuNormalizer:   s.cpuNormalizer,
				workMeasurement: interactorMeter,
			},
			Hooks{},
			outputLimitBytes(interactorReq),
			tuning,
			s.cgroupParentDir,
		)
		interactorInterrupted = interactorCtx.Err() != nil
		interactorCause = peerWorkClockCause(ctx, interactorCtx)
		interactorFinished.Store(true)
		timers.finish(1)
		if clocked {
			if !pendingInteractiveRelay(&res) {
				finishPeerWorkClock(interactorReq, interactorMeter, &res, interactorCause, "interactor")
			}
		}
		interactorCh <- res
	}()

	var contestantRes execResult
	var interactorRes execResult
	gotContestant := false
	gotInteractor := false
	for !gotContestant || !gotInteractor {
		select {
		case res := <-contestantCh:
			contestantRes = res
			gotContestant = true
			contestantIn.Close()
			contestantStatus, _, _ := classifyRunStatusWithoutOutput(req, res)
			if contestantStatus != "OK" && !(clocked && pendingInteractiveRelay(&res)) {
				cancelInteractor()
			}
		case res := <-interactorCh:
			interactorRes = res
			gotInteractor = true
			interactorIn.Close()
			if clocked && pendingInteractiveRelay(&res) {
				res.Status, res.VerdictSource = "OK", "" // Reconcile the final reply after both exits.
			}
			interactorStatus, _, _ := classifyInteractorStatus(interactorReq, res)
			if interactorStatus == model.RunStatusAccepted {
				time.AfterFunc(interactiveAcceptedGrace, func() {
					if !contestantFinished.Load() {
						contestantCanceledByInteractor.Store(true)
						cancelContestant()
					}
				})
				continue
			}
			if !contestantFinished.Load() {
				contestantCanceledByInteractor.Store(true)
			}
			cancelContestant()
		}
	}
	cancelContestant()
	cancelInteractor()
	contestantIn.Close()
	interactorIn.Close()
	reconcileInteractiveRelayResults(&contestantRes, &interactorRes, interactorIn.Err(), contestantIn.Err())
	if clocked {
		// Expected pipe closure can be confirmed only after both exit codes are known.
		if contestantRes.workClockReceipt == nil || contestantRes.VerdictSource == "stream_io" {
			finishPeerWorkClock(req, contestantMeter, &contestantRes, contestantCause, "contestant")
		}
		if interactorRes.workClockReceipt == nil || interactorRes.VerdictSource == "stream_io" {
			finishPeerWorkClock(interactorReq, interactorMeter, &interactorRes, interactorCause, "interactor")
		}
	}
	// Peer timers and cancellation have already stopped. Native policy parsing
	// cannot delay peer teardown or consume an execution budget.
	if !clocked {
		policyReport := collectCPUFeatureResult(req.DisallowedCPUFeatures, &contestantRes, contestantMeter)
		if req.WorkMeasurement {
			contestantRes.WorkMeasurement = policyReport
		}
	}

	sidecarOutputs, sidecarErrors := captureSidecarOutputs(contestantWS, req.SidecarOutputs)
	resp := interactiveResponse(
		req,
		interactorReq,
		contestantRes,
		interactorRes,
		timing.SinceMillis(startWall),
		contestantDeadlineHit.Load() || ctx.Err() != nil,
		contestantCanceledByInteractor.Load(),
	)
	if transcript != nil {
		transcript.seal(ctx.Err() == nil && !contestantInterrupted && !interactorInterrupted && !contestantCanceledByInteractor.Load() &&
			contestantRes.Status == "OK" && contestantRes.ExitCode != nil && *contestantRes.ExitCode == 0 &&
			interactorRes.Status == "OK" && interactorRes.ExitCode != nil &&
			!contestantRes.StdoutTruncated && !interactorRes.StdoutTruncated &&
			(resp.Status == model.RunStatusAccepted || resp.Status == model.RunStatusWA))
		if capture != nil && transcript.ready() {
			capture.outputs = pipelineOutputDigests(contestantRes.Stdout, nil)
		}
	}
	resp.SidecarOutputs = sidecarOutputs
	resp.SidecarErrors = sidecarErrors
	if req.WorkMeasurement {
		// Collect only after peer shutdown and benign final-reply relay errors
		// have been reconciled. Diagnostic totals never select the verdict.
		resp.WorkMeasurements = []model.WorkMeasurementProcess{
			collectPeerWorkMeasurement(contestantMeter, contestantRes, contestantInterrupted, "contestant", "contestant", nil),
			collectPeerWorkMeasurement(interactorMeter, interactorRes, interactorInterrupted, "interactor", "interactor", nil),
		}
	}
	if clocked {
		status, source := interactivePeerClockVerdict(resp.WorkMeasurements, resp.Steps)
		if resp.Status != status || resp.VerdictSource != source {
			resp.Reason = resp.Steps[0].Reason
			if strings.HasPrefix(source, "interactor") {
				resp.Reason = resp.Steps[1].Reason
			}
			if status == model.RunStatusWA && strings.TrimSpace(resp.Reason) == "" {
				resp.Reason = "wrong answer"
			}
			resp.Status, resp.VerdictSource = status, source
		}
		if status == model.RunStatusInitFail {
			resp.Score = nil
		} else {
			score := 0.0
			if status == model.RunStatusAccepted {
				score = 1
			}
			resp.Score = &score
		}
	}
	var participantFileOutput []byte
	var participantFileErr error
	if len(req.FileOutputs) > 0 {
		participantFileOutput, participantFileErr = captureFileOutput(contestantWS, req.FileOutputs[0])
	}
	var interactorOutputBytes int64
	var interactorOutputErr error
	if interactorOutputMaxBytes > 0 {
		interactorOutputBytes, interactorOutputErr = captureInteractorOutput(outputPath, interactorOutputDest, interactorOutputMaxBytes)
	}

	emitCapturedLog(hooks, "stdout", contestantRes.Stdout, responseStdoutLimitBytes(req))
	emitCapturedLog(
		hooks,
		"stderr",
		firstNonEmptyBytes(interactorRes.Stderr, contestantRes.Stderr),
		responseStderrLimitBytes(req),
	)

	var participantStdout []byte
	if captureParticipantStdout {
		participantStdout = append([]byte(nil), contestantRes.Stdout...)
	}
	return interactiveRunResult{
		response:              resp,
		participantStdout:     participantStdout,
		participantFileOutput: participantFileOutput,
		participantFileErr:    participantFileErr,
		interactorOutputBytes: interactorOutputBytes,
		interactorOutputErr:   interactorOutputErr,
	}
}

func pendingInteractiveRelay(res *execResult) bool {
	return res.ExitCode != nil && res.Status == model.RunStatusRE && res.VerdictSource == "stream_io" &&
		isExpectedPostExitStdinRelayError(res.streamRelayErr)
}

// reconcileInteractiveRelayResults preserves a completed interactor verdict
// when a terminal protocol reply arrives after the contestant has exited.
// Go's exec.Cmd.Wait returns the stdout copy goroutine's io.ErrClosedPipe even
// when the sender exited normally; that transport error is not a judge RE.
// Only an expected peer-close error, a zero-exit contestant and a finished
// interactor are sufficient to discount the relay failure. OS pipes can report
// EPIPE or os.ErrClosed where io.Pipe previously reported io.ErrClosedPipe.
// Other I/O errors, nonzero exits and timeouts retain their verdicts.
func reconcileInteractiveRelayResults(contestant, interactor *execResult, toInteractorErr, toContestantErr error) {
	finalVerdictAvailable := contestant.ExitCode != nil && *contestant.ExitCode == 0 && interactor.ExitCode != nil
	apply := func(res *execResult, relayErr error, label string) {
		if relayErr == nil {
			return
		}
		if finalVerdictAvailable && isExpectedPostExitStdinRelayError(relayErr) {
			// Preserve the interactor's exit-code verdict instead of promoting
			// a post-exit stdout copy error to RE. Do not hide unrelated errors.
			if res.Status == model.RunStatusRE && res.VerdictSource == "stream_io" &&
				isExpectedPostExitStdinRelayError(res.streamRelayErr) {
				res.Status = "OK"
				res.Reason = ""
				res.VerdictSource = ""
			}
			return
		}
		if res.Status == "OK" {
			res.Status = model.RunStatusRE
			res.Reason = label + ": " + relayErr.Error()
			res.VerdictSource = "stream_io"
		}
	}
	apply(contestant, toInteractorErr, "interactive relay to interactor failed")
	apply(interactor, toContestantErr, "interactive relay to contestant failed")
}

func captureInteractorOutput(path string, dest io.Writer, maxBytes int64) (int64, error) {
	if dest == nil {
		return 0, fmt.Errorf("interactor_output destination is unavailable")
	}
	info, err := os.Lstat(path)
	if err != nil {
		return 0, fmt.Errorf("required interactor_output was not produced")
	}
	if !info.Mode().IsRegular() {
		return 0, fmt.Errorf("interactor_output is not a regular file")
	}
	if stat, ok := info.Sys().(*syscall.Stat_t); ok && stat.Nlink != 1 {
		return 0, fmt.Errorf("interactor_output must not be a hard link")
	}
	if info.Size() > maxBytes {
		return 0, fmt.Errorf("interactor_output exceeded max_bytes")
	}
	file, err := os.Open(path)
	if err != nil {
		return 0, fmt.Errorf("interactor_output open failed")
	}
	defer file.Close()
	openedInfo, err := file.Stat()
	if err != nil || !openedInfo.Mode().IsRegular() || !os.SameFile(info, openedInfo) {
		return 0, fmt.Errorf("interactor_output changed during capture")
	}
	written, err := io.Copy(dest, io.LimitReader(file, maxBytes+1))
	if err != nil {
		return 0, fmt.Errorf("interactor_output copy failed")
	}
	if written > maxBytes {
		return 0, fmt.Errorf("interactor_output exceeded max_bytes")
	}
	return written, nil
}

func validateInteractivePeerRuntimeIsolation(contestantLang, interactorLang string) error {
	dotnetPeers := 0
	for _, lang := range []string{contestantLang, interactorLang} {
		switch profiles.NormalizeRunLang(lang) {
		case "csharp", "fsharp", "vbnet":
			dotnetPeers++
		}
	}
	if dotnetPeers > 1 {
		return fmt.Errorf("concurrent .NET contestant and interactor runtimes are unsupported: CoreCLR shared state cannot cross the isolated peer identities")
	}
	return nil
}

func prepareInteractiveCommand(req *model.RunRequest, tuning config.RuntimeTuningConfig, label string) (string, Workspace, []string, *model.RunResponse) {
	workDir, err := createRunWorkDir()
	if err != nil {
		slog.Warn("interactive execute work directory creation failed", "label", label, "err", err)
		resp := model.RunResponse{Status: model.RunStatusInitFail, Reason: label + " work directory creation failed"}
		return "", Workspace{}, nil, &resp
	}

	ws, err := prepareWorkspaceDirs(workDir)
	if err != nil {
		_ = os.RemoveAll(workDir)
		slog.Warn("interactive execute workspace preparation failed", "label", label, "err", err)
		resp := model.RunResponse{Status: model.RunStatusInitFail, Reason: label + " workspace preparation failed"}
		return "", Workspace{}, nil, &resp
	}

	primaryPath, runLang, err := materializeFiles(ws, req)
	if err != nil {
		_ = os.RemoveAll(workDir)
		slog.Warn("interactive execute file materialization failed", "label", label, "err", err)
		resp := model.RunResponse{Status: model.RunStatusInitFail, Reason: label + " file materialization failed"}
		return "", Workspace{}, nil, &resp
	}

	cmdArgs := buildCommandWithRuntimeTuning(primaryPath, runLang, req, tuning)
	if len(cmdArgs) == 0 {
		_ = os.RemoveAll(workDir)
		resp := model.RunResponse{Status: model.RunStatusInitFail, Reason: label + " command is empty"}
		return "", Workspace{}, nil, &resp
	}
	return workDir, ws, cmdArgs, nil
}

func interactorRunRequest(req *model.RunRequest) *model.RunRequest {
	limits := req.Limits
	if limits.TimeMs <= 0 {
		limits.TimeMs = defaultSPJTimeMs
	}
	if limits.MemoryMB <= 0 {
		limits.MemoryMB = defaultSPJMemoryMB
	}
	if limits.WorkspaceBytes <= 0 {
		limits.WorkspaceBytes = defaultWorkspaceBytes
	}
	if req.Interactor.Limits != nil {
		limits = *req.Interactor.Limits
		if limits.WallTimeMs <= 0 {
			limits.WallTimeMs = req.Limits.WallTimeMs
		}
		if limits.TimeMs <= 0 {
			limits.TimeMs = req.Limits.TimeMs
			if limits.TimeMs <= 0 {
				limits.TimeMs = defaultSPJTimeMs
			}
		}
		if limits.MemoryMB <= 0 {
			limits.MemoryMB = defaultSPJMemoryMB
		}
		if limits.OutputBytes <= 0 {
			limits.OutputBytes = req.Limits.OutputBytes
		}
		if limits.WorkspaceBytes <= 0 {
			limits.WorkspaceBytes = defaultWorkspaceBytes
		}
	}
	return &model.RunRequest{
		Lang:              req.Interactor.Lang,
		Binaries:          req.Interactor.Binaries,
		Limits:            limits,
		CaptureLimits:     req.CaptureLimits,
		RuntimeProfile:    req.RuntimeProfile,
		PythonLibraryMode: req.PythonLibraryMode,
		EntryPoint:        req.Interactor.EntryPoint,
	}
}

func interactiveResponse(req, interactorReq *model.RunRequest, contestantRes, interactorRes execResult, wallMs int64, deadlineExceeded, contestantCanceledByInteractor bool) model.RunResponse {
	status := model.RunStatusRE
	reason := ""
	source := "interactive"
	scoreVal := 0.0
	stderrResponseLimit := responseStderrLimitBytes(req)

	contestantStatus, contestantReason, contestantSource := classifyRunStatusWithoutOutput(req, contestantRes)
	contestantStatus, contestantReason, contestantSource = applyStdoutLimitVerdict(
		contestantStatus, contestantReason, contestantSource, contestantRes.StdoutTruncated,
	)
	if contestantStatus == "OK" {
		contestantStatus = model.RunStatusAccepted
	}
	interactorStatus, interactorReason, interactorSource := classifyInteractorStatus(interactorReq, interactorRes)
	ignoreContestantStatus := contestantCanceledByInteractor && (contestantRes.Status == model.RunStatusTLE && contestantRes.VerdictSource == "wall_time" ||
		contestantRes.Status == model.RunStatusInitFail && strings.Contains(strings.ToLower(contestantRes.Reason), "context canceled"))

	switch {
	case contestantRes.Status == model.RunStatusInitFail && !ignoreContestantStatus:
		status = model.RunStatusInitFail
		reason = firstNonEmptyString(contestantRes.Reason, "contestant initialization failed")
		source = prefixInteractiveSource("contestant", contestantRes.VerdictSource)
	case interactorRes.Status == model.RunStatusInitFail:
		status = model.RunStatusInitFail
		reason = firstNonEmptyString(interactorRes.Reason, "interactor initialization failed")
		source = prefixInteractiveSource("interactor", interactorRes.VerdictSource)
	case deadlineExceeded:
		status = model.RunStatusTLE
		reason = "wall time limit exceeded"
		source = "interactive:wall_time"
	case !ignoreContestantStatus && contestantStatus != model.RunStatusAccepted:
		status = contestantStatus
		reason = firstNonEmptyString(contestantReason, contestantRes.Reason)
		source = prefixInteractiveSource("contestant", contestantSource)
	case interactorStatus == model.RunStatusAccepted:
		status = model.RunStatusAccepted
		source = "interactor"
		scoreVal = 1
	case interactorStatus == model.RunStatusRE:
		status = model.RunStatusRE
		reason = firstNonEmptyString(interactorReason, interactiveFailureMessage(contestantRes, interactorRes, stderrResponseLimit), "interactor failed")
		source = prefixInteractiveSource("interactor", interactorSource)
	case interactorStatus != model.RunStatusAccepted:
		status = interactorStatus
		reason = firstNonEmptyString(interactorReason, interactiveFailureMessage(contestantRes, interactorRes, stderrResponseLimit))
		source = prefixInteractiveSource("interactor", interactorSource)
	default:
		status = model.RunStatusRE
		reason = "interactive execution failed"
		source = "interactive"
	}

	if status == model.RunStatusWA && strings.TrimSpace(reason) == "" {
		reason = "wrong answer"
	}
	if status == model.RunStatusRE && strings.TrimSpace(reason) == "" {
		reason = interactiveFailureMessage(contestantRes, interactorRes, stderrResponseLimit)
		if strings.TrimSpace(reason) == "" {
			reason = "interactive execution failed"
		}
	}

	stdout := ""
	stderr := ""
	stdoutResponseTruncated := false
	stderrResponseTruncated := false
	if status != model.RunStatusAccepted {
		stdout, stdoutResponseTruncated = capturedOutputValue(
			contestantRes.Stdout,
			responseStdoutLimitBytes(req),
		)
		stderr, stderrResponseTruncated = capturedOutputValue(
			firstNonEmptyBytes(interactorRes.Stderr, contestantRes.Stderr),
			responseStderrLimitBytes(req),
		)
	}
	score := &scoreVal
	contestant := interactiveContestantStepResult(req, contestantRes)
	interactor := interactiveInteractorStepResult(interactorReq, interactorRes)
	var cpuNs uint64
	if total := sumStepNanoseconds(contestant.CPUTimeNs, interactor.CPUTimeNs); total != nil {
		cpuNs = *total
	}
	return model.RunResponse{
		Status:           status,
		TimeMs:           wallMs,
		WallTimeMs:       wallMs,
		CPUTimeMs:        contestantRes.CPUTimeMs + interactorRes.CPUTimeMs,
		CPUTimeNs:        cpuNs,
		RawCPUTimeNs:     sumStepNanoseconds(contestant.RawCPUTimeNs, interactor.RawCPUTimeNs),
		RawCPUTimeMs:     sumRawCPUTime(contestantRes.RawCPUTimeMs, interactorRes.RawCPUTimeMs),
		ProcessCPUTimeMs: contestantRes.ProcessCPUTimeMs + interactorRes.ProcessCPUTimeMs,
		MemoryKB:         max(contestantRes.MemoryKB, interactorRes.MemoryKB),
		ExitCode:         contestantRes.ExitCode,
		Stdout:           stdout,
		Stderr:           stderr,
		StdoutTruncated:  contestantRes.StdoutTruncated || stdoutResponseTruncated,
		StderrTruncated:  contestantRes.StderrTruncated || interactorRes.StderrTruncated || stderrResponseTruncated,
		Reason:           reason,
		VerdictSource:    source,
		Score:            score,
		Steps:            []model.StepResult{contestant, interactor},
	}
}

func classifyInteractorStatus(req *model.RunRequest, res execResult) (string, string, string) {
	status := res.Status
	reason := res.Reason
	source := res.VerdictSource
	status, reason, source = applyFinalCPUTimeStatus(status, reason, source, res.CPUTimeMs, req.Limits.TimeMs, strings.HasPrefix(source, "cpu_time_cgroup"))
	if status != "OK" {
		if status == model.RunStatusTLE || status == model.RunStatusMLE || status == model.RunStatusWLE {
			return model.RunStatusRE, firstNonEmptyString(reason, "interactor failed: "+status), source
		}
		return status, reason, source
	}
	if res.ExitCode == nil {
		return model.RunStatusRE, "interactor did not report an exit code", "interactor"
	}
	switch *res.ExitCode {
	case 0:
		return applyStdoutLimitVerdict(model.RunStatusAccepted, "", "exit_code", res.StdoutTruncated)
	case 3:
		return model.RunStatusRE, firstNonEmptyString(clipUTF8(res.Stderr, responseStderrLimitBytes(req)), "interactor failed"), "exit_code"
	default:
		return model.RunStatusWA, clipUTF8(res.Stderr, responseStderrLimitBytes(req)), "exit_code"
	}
}

// A peer killed after a nominal acceptance or rejection cannot confirm an
// exchange. Keep both automatic replay paths aligned with classifyInteractorStatus.
func completedInteractorVerdict(status, source, interactorStatus string, exit *int) bool {
	if exit == nil || interactorStatus != status {
		return false
	}
	if status == model.RunStatusAccepted {
		return source == "interactor" && *exit == 0
	}
	return status == model.RunStatusWA && source == "interactor:exit_code" && *exit > 0 && *exit != 3
}

func interactiveContestantStepResult(req *model.RunRequest, res execResult) model.StepResult {
	status, reason, source := classifyRunStatusWithoutOutput(req, res)
	status, reason, source = applyStdoutLimitVerdict(status, reason, source, res.StdoutTruncated)
	if status == "OK" {
		status = model.RunStatusAccepted
	}
	stdout, stdoutResponseTruncated := capturedOutputValue(
		res.Stdout,
		responseStdoutLimitBytes(req),
	)
	stderr, stderrResponseTruncated := capturedOutputValue(
		res.Stderr,
		responseStderrLimitBytes(req),
	)
	return model.StepResult{
		ID:               "contestant",
		ProgramID:        "contestant",
		Status:           status,
		TimeMs:           res.WallTimeMs,
		WallTimeMs:       res.WallTimeMs,
		CPUTimeMs:        res.CPUTimeMs,
		CPUTimeNs:        measuredStepCPUTime(res.CPUTimeNs, res.CPUAccounting),
		RawCPUTimeNs:     res.RawCPUTimeNs,
		RawCPUTimeMs:     res.RawCPUTimeMs,
		ProcessCPUTimeMs: res.ProcessCPUTimeMs,
		MemoryKB:         res.MemoryKB,
		ExitCode:         res.ExitCode,
		Stdout:           stdout,
		Stderr:           stderr,
		StdoutTruncated:  res.StdoutTruncated || stdoutResponseTruncated,
		StderrTruncated:  res.StderrTruncated || stderrResponseTruncated,
		Reason:           firstNonEmptyString(reason, res.Reason),
		VerdictSource:    prefixInteractiveSource("contestant", source),
	}
}

func interactiveInteractorStepResult(req *model.RunRequest, res execResult) model.StepResult {
	status, reason, source := classifyInteractorStatus(req, res)
	stderr, stderrResponseTruncated := capturedOutputValue(
		res.Stderr,
		responseStderrLimitBytes(req),
	)
	return model.StepResult{
		ID:               "interactor",
		ProgramID:        "interactor",
		Status:           status,
		TimeMs:           res.WallTimeMs,
		WallTimeMs:       res.WallTimeMs,
		CPUTimeMs:        res.CPUTimeMs,
		CPUTimeNs:        measuredStepCPUTime(res.CPUTimeNs, res.CPUAccounting),
		RawCPUTimeNs:     res.RawCPUTimeNs,
		RawCPUTimeMs:     res.RawCPUTimeMs,
		ProcessCPUTimeMs: res.ProcessCPUTimeMs,
		MemoryKB:         res.MemoryKB,
		ExitCode:         res.ExitCode,
		Stderr:           stderr,
		StdoutTruncated:  res.StdoutTruncated,
		StderrTruncated:  res.StderrTruncated || stderrResponseTruncated,
		Reason:           firstNonEmptyString(reason, res.Reason),
		VerdictSource:    prefixInteractiveSource("interactor", source),
	}
}

func interactiveFailureMessage(contestantRes, interactorRes execResult, outputLimit int) string {
	return firstNonEmptyString(
		clipUTF8(interactorRes.Stderr, outputLimit),
		clipUTF8(contestantRes.Stderr, outputLimit),
		interactorRes.Reason,
		contestantRes.Reason,
	)
}

func prefixInteractiveSource(prefix, source string) string {
	if strings.TrimSpace(source) == "" {
		return prefix
	}
	return prefix + ":" + source
}

func firstNonEmptyBytes(values ...[]byte) []byte {
	for _, value := range values {
		if len(value) > 0 {
			return value
		}
	}
	return nil
}

func firstNonEmptyString(values ...string) string {
	for _, value := range values {
		if strings.TrimSpace(value) != "" {
			return value
		}
	}
	return ""
}
