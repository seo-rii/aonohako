package execute

import (
	"context"
	"encoding/base64"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"log/slog"
	"math"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"sync"
	"sync/atomic"
	"syscall"
	"time"

	"aonohako/internal/config"
	"aonohako/internal/durante"
	"aonohako/internal/isolation/cgroup"
	"aonohako/internal/model"
	"aonohako/internal/platform"
	"aonohako/internal/runvalidation"
	"aonohako/internal/security"
	"aonohako/internal/timing"
	"aonohako/internal/workspacequota"
)

const (
	communicationManagerMemoryMB                 = 512
	communicationResultMaxBytes                  = 64 << 10
	communicationMessageMaxBytes                 = 8 << 10
	communicationDiagnosticBytes                 = 8 << 10
	communicationStartupTimeout                  = 10 * time.Second
	communicationExitGrace                       = 100 * time.Millisecond
	communicationParticipantWorkspaceBytes int64 = 8 << 20
	communicationManagerWorkspaceBytes     int64 = 128 << 20
	communicationWorkspaceReserveDivisor         = 5
	communicationWallSlackPercent                = 15
	communicationWallMinimumSlackMs        int64 = 1000
	communicationSandboxRuntimeBase              = "aonohako-communication-native"
)

type communicationManagerResult struct {
	Verdict string   `json:"verdict"`
	Score   *float64 `json:"score"`
	Message string   `json:"message"`
	match   *communicationMatchManagerResult
}

type communicationProcessResult struct {
	started          bool
	entryPoint       string
	manager          bool
	participant      int
	request          *model.RunRequest
	result           execResult
	completedAt      time.Time
	wallDeadlineAt   time.Time
	resultProtocolAt time.Time
	meter            *durante.Session
	interrupted      bool
}

type communicationManagerProtocol struct {
	result      communicationManagerResult
	err         error
	completedAt time.Time
}

type communicationPreparedProcess struct {
	entryPoint string
	workDir    string
	ws         Workspace
	args       []string
	request    *model.RunRequest
	meter      *durante.Session
}

type communicationOutputWriter struct {
	target    io.Writer
	remaining int64
	onLimit   func()
	once      sync.Once
	exceeded  atomic.Bool
}

// Communication streams have a separate forwarding budget from captured diagnostics.
func communicationOutputLimitBytes(req *model.RunRequest) int {
	if req == nil || req.Limits.OutputBytes <= 0 {
		return defaultMaxOutputBytes
	}
	return min(req.Limits.OutputBytes, runvalidation.MaxCommunicationOutputBytes)
}

func (w *communicationOutputWriter) Write(p []byte) (int, error) {
	originalLength := len(p)
	allowed := originalLength
	if int64(allowed) > w.remaining {
		allowed = int(w.remaining)
	}
	if allowed > 0 {
		n, err := w.target.Write(p[:allowed])
		w.remaining -= int64(n)
		if err != nil {
			return n, err
		}
		if n != allowed {
			return n, io.ErrShortWrite
		}
	}
	if allowed < originalLength {
		w.exceeded.Store(true)
		if w.onLimit != nil {
			w.once.Do(w.onLimit)
		}
	}
	return originalLength, nil
}

func (s *Service) supportsCommunicationV1() bool {
	return platform.SupportsCommunicationV1(platform.RuntimeOptions{
		DeploymentTarget:   s.deploymentTarget,
		ExecutionTransport: platform.ExecutionTransportEmbedded,
		SandboxBackend:     platform.SandboxBackendHelper,
	}, s.cgroupParentDir, s.communicationEnabled)
}

func (s *Service) runCommunication(ctx context.Context, req *model.RunRequest, hooks Hooks, tuning config.RuntimeTuningConfig, plans map[peerTimeIdentity]peerTimePlan) (response model.RunResponse) {
	startedAt := timing.MonotonicNow()
	competitive := req.Communication != nil && req.Communication.Version == 2
	functionGrader := runvalidation.IsFunctionGrader(req)
	if functionGrader {
		hooks = Hooks{}
		defer func() { response = RedactFunctionGraderResponse(response) }()
	}
	online := req.WorkMeasurementPeerTime != nil && req.WorkMeasurementPeerTime.Version == 2
	defer func() {
		if online && (response.StartedParticipants == 0 || (response.Match != nil && response.Match.Outcome == "judge_error")) {
			response.Status, response.Score = model.RunStatusInitFail, nil
		}
		if req.WorkMeasurement && len(response.WorkMeasurements) == 0 && response.StartedParticipants == 0 {
			if roles, err := workMeasurementRequestRoles(req); err == nil {
				for _, role := range roles {
					response.WorkMeasurements = append(response.WorkMeasurements, model.WorkMeasurementProcess{
						Role: role.role, ProgramID: role.programID, ParticipantIndex: role.participantIndex,
						ExecutionStatus: model.RunStatusInitFail, TerminationSource: response.VerdictSource,
					})
				}
			}
		}
		if !competitive {
			return
		}
		if response.Match == nil {
			response.Match = communicationMatchFailure(req, response.Reason)
		}
		response.Score = nil
		response.Match.RuntimeFingerprint = s.competitiveRuntimeIdentity.RuntimeFingerprint
		response.Match.RunnerSHA256 = s.competitiveRuntimeIdentity.RunnerSHA256
		response.Match.ImageDigest = s.competitiveRuntimeIdentity.ImageDigest
		for _, code := range []string{"input_integrity", "runtime_fingerprint"} {
			if response.VerdictSource == "communication:"+code {
				response.Match.Retriable = false
				response.Match.ErrorCode = code
			}
		}
	}()
	if !s.supportsCommunicationV1() {
		return communicationFailure("CommunicationJudge unsupported: communication-v1 requires an explicitly enabled Cloud Run embedded helper or a self-hosted cgroup runner", "communication:capability", 0)
	}
	if err := runvalidation.ValidateCommunication(req); err != nil {
		return communicationFailure("invalid communication request: "+err.Error(), "communication:request", 0)
	}
	if competitive && (s.competitiveRuntimeIdentity.RuntimeFingerprint == "" || req.Communication.RuntimeFingerprint != s.competitiveRuntimeIdentity.RuntimeFingerprint) {
		return communicationFailure("competitive runtime fingerprint is unavailable or does not match the pinned runner", "communication:runtime_fingerprint", 0)
	}
	if req.Communication.ParticipantCount > s.communicationMaxParticipants {
		return communicationFailure(
			fmt.Sprintf(
				"communication participant count %d exceeds runner limit %d",
				req.Communication.ParticipantCount,
				s.communicationMaxParticipants,
			),
			"communication:admission",
			0,
		)
	}
	participantProgram, managerProgram := communicationPrograms(req)
	participantPrograms := communicationParticipantPrograms(req)
	participantProgram = participantPrograms[0]
	participantLimits := req.Limits
	if participantLimits.WorkspaceBytes <= 0 || participantLimits.WorkspaceBytes > communicationParticipantWorkspaceBytes {
		participantLimits.WorkspaceBytes = communicationParticipantWorkspaceBytes
	}
	managerLimits := communicationManagerLimits(req.Limits)
	participantReq := communicationProgramRequest(req, participantProgram, participantLimits)
	managerReq := communicationProgramRequest(req, managerProgram, managerLimits)
	participantWallMs := int64(participantReq.Limits.TimeMs)
	managerWallMs := int64(managerReq.Limits.TimeMs)
	if s.deploymentTarget == platform.DeploymentTargetCloudRun {
		declaredMemoryMB, admitted := communicationMemoryWithinBudget(
			req.Communication.ParticipantCount,
			req.Limits.MemoryMB,
			s.communicationMemoryBudgetMB,
		)
		if !admitted {
			return communicationFailure(
				fmt.Sprintf("communication declared memory %d MiB exceeds runner budget %d MiB", declaredMemoryMB, s.communicationMemoryBudgetMB),
				"communication:admission",
				0,
			)
		}
		declaredWorkspaceBytes, admitted := communicationWorkspaceWithinBudget(
			req.Communication.ParticipantCount,
			participantReq.Limits.WorkspaceBytes,
			managerReq.Limits.WorkspaceBytes,
			int64(s.workRootMaxBytes),
		)
		if !admitted {
			return communicationFailure(
				fmt.Sprintf("communication declared workspace %d bytes exceeds runner budget %d bytes", declaredWorkspaceBytes, s.workRootMaxBytes),
				"communication:admission",
				0,
			)
		}
		for _, program := range participantPrograms {
			participantArtifactBytes, err := communicationProgramDecodedBytes(program)
			if err != nil || participantArtifactBytes > participantReq.Limits.WorkspaceBytes {
				return communicationFailure("communication participant artifacts exceed workspace policy", "communication:admission", 0)
			}
		}
		managerArtifactBytes, err := communicationProgramDecodedBytes(managerProgram)
		if err != nil || managerArtifactBytes > managerReq.Limits.WorkspaceBytes {
			return communicationFailure("communication manager artifacts exceed workspace policy", "communication:admission", 0)
		}
		participantWallMs, admitted = communicationWallAllowanceMs(
			s.deploymentTarget,
			s.cgroupParentDir,
			req.Communication.ParticipantCount,
			s.communicationCPUCount,
			max(participantReq.Limits.TimeMs, s.cpuNormalizer.RawLimitMillis(participantReq.Limits.TimeMs)),
		)
		if !admitted || participantWallMs > int64(s.communicationWallBudgetMs) {
			return communicationFailure("communication participant wall allowance exceeds runner budget", "communication:admission", 0)
		}
		managerWallMs, admitted = communicationWallAllowanceMs(
			s.deploymentTarget,
			s.cgroupParentDir,
			req.Communication.ParticipantCount,
			s.communicationCPUCount,
			max(managerReq.Limits.TimeMs, s.cpuNormalizer.RawLimitMillis(managerReq.Limits.TimeMs)),
		)
		if !admitted || managerWallMs > int64(s.communicationWallBudgetMs) {
			return communicationFailure("communication manager wall allowance exceeds runner budget", "communication:admission", 0)
		}
	}

	if online {
		firstSeat := 0
		seatWall := int64(plans[peerTimeKey("participant", participantProgram.ID, &firstSeat)].rawLimits.WallTimeMs)
		managerWall := int64(plans[peerTimeKey("manager", managerProgram.ID, nil)].rawLimits.WallTimeMs)
		if seatWall <= 0 || managerWall <= 0 || seatWall > participantWallMs || managerWall > managerWallMs {
			return communicationFailure("peer work clock wall allowance exceeds runner budget", "communication:admission", 0)
		}
		participantWallMs, managerWallMs = seatWall, managerWall
	}
	participantTemplate, initFailure := prepareCommunicationProcess(participantReq, tuning, "participant")
	if initFailure != nil {
		return communicationFailure(initFailure.Reason, "communication:participant:init", 0)
	}
	prepared := []communicationPreparedProcess{participantTemplate}
	defer func() {
		for _, process := range prepared {
			_ = os.RemoveAll(process.workDir)
		}
	}()

	participants := make([]communicationPreparedProcess, req.Communication.ParticipantCount)
	participants[0] = participantTemplate
	for i := 1; i < len(participants); i++ {
		var process communicationPreparedProcess
		if competitive {
			seatReq := communicationProgramRequest(req, participantPrograms[i], participantLimits)
			var failure *model.RunResponse
			process, failure = prepareCommunicationProcess(seatReq, tuning, "participant")
			if failure != nil {
				return communicationFailure("participant workspace preparation failed", "communication:participant:init", 0)
			}
		} else {
			var err error
			process, err = cloneCommunicationProcess(participantTemplate, participantReq)
			if err != nil {
				return communicationFailure("participant workspace preparation failed", "communication:participant:init", 0)
			}
		}
		participants[i] = process
		prepared = append(prepared, process)
	}

	manager, managerInit := prepareCommunicationProcess(managerReq, tuning, "manager")
	if managerInit != nil {
		return communicationFailure(managerInit.Reason, "communication:manager:init", 0)
	}
	prepared = append(prepared, manager)
	if req.WorkMeasurement {
		for i := range participants {
			identity := communicationParticipantIdentity(i)
			if online {
				id := participantProgram.ID
				if competitive {
					id = participantPrograms[i].ID
				}
				// Legacy communication clones a program and request, but each
				// seat must own its request, clock file and allowance.
				seatReq := *participants[i].request
				applyPeerWorkClock(&seatReq, plans[peerTimeKey("participant", id, &i)])
				participants[i].request = &seatReq
			}
			meter, err := durante.Prepare(ctx, participants[i].ws.RootDir, s.workMeasurement, participants[i].request.Lang, int(identity.uid), int(identity.gid))
			if err != nil {
				return communicationFailure("participant durante preparation failed: "+err.Error(), "communication:participant:durante", 0)
			}
			participants[i].meter = meter
		}
		if online {
			applyPeerWorkClock(manager.request, plans[peerTimeKey("manager", managerProgram.ID, nil)])
		}
		meter, err := durante.Prepare(ctx, manager.ws.RootDir, s.workMeasurement, manager.request.Lang, int(security.CommunicationManagerUID), int(security.CommunicationManagerGID))
		if err != nil {
			return communicationFailure("manager durante preparation failed: "+err.Error(), "communication:manager:durante", 0)
		}
		manager.meter = meter
	}

	managerRemaining, err := communicationWorkspaceRemaining(manager.ws.RootDir, managerReq.Limits.WorkspaceBytes)
	if err != nil {
		return communicationFailure("communication manager workspace admission failed", "communication:admission", 0)
	}
	inputPath, err := writeCommunicationDataFile(ctx, filepath.Join(manager.ws.RootDir, ".tmp"), "communication-input-*", req.Communication.Input, req.Communication.InputURL, managerRemaining)
	if err != nil {
		return communicationFailure("communication input materialization failed", "communication:input", 0)
	}
	if competitive {
		valid, err := communicationFileMatchesSHA256(inputPath, req.Communication.InputSHA256)
		if err != nil {
			return communicationFailure("communication input integrity check failed", "communication:input", 0)
		}
		if !valid {
			return communicationFailure("communication input does not match immutable fixture sha256", "communication:input_integrity", 0)
		}
	}
	managerRemaining, err = communicationWorkspaceRemaining(manager.ws.RootDir, managerReq.Limits.WorkspaceBytes)
	if err != nil {
		return communicationFailure("communication manager workspace admission failed", "communication:admission", 0)
	}
	answerPath, err := writeCommunicationDataFile(ctx, filepath.Join(manager.ws.RootDir, ".tmp"), "communication-answer-*", req.Communication.Answer, req.Communication.AnswerURL, managerRemaining)
	if err != nil {
		return communicationFailure("communication answer materialization failed", "communication:answer", 0)
	}
	if s.deploymentTarget == platform.DeploymentTargetCloudRun {
		reserveBytes := int64(s.workRootMaxBytes) / communicationWorkspaceReserveDivisor
		if ok, freeBytes := communicationWorkRootHasReserve(participantTemplate.workDir, reserveBytes); !ok {
			return communicationFailure(
				fmt.Sprintf("communication work root has %d bytes free; %d bytes reserved", freeBytes, reserveBytes),
				"communication:admission",
				0,
			)
		}
	}

	aggregate, err := createCommunicationCgroup(s.cgroupParentDir, req.Communication.ParticipantCount, req.Limits)
	if err != nil {
		slog.Warn("communication cgroup creation failed", "err", err)
		return communicationFailure("communication aggregate cgroup setup failed", "communication:cgroup", 0)
	}
	defer func() {
		if err := cleanupSandboxCgroup("communication", aggregate); err != nil && (online || functionGrader) {
			response.Status, response.Score = model.RunStatusInitFail, nil
			response.Reason, response.VerdictSource = "communication process group cleanup failed", "communication:aggregate_cleanup"
			if competitive {
				response.Match = communicationMatchFailure(req, response.Reason)
			}
		}
	}()

	communicationCtx, cancelCommunication := context.WithCancel(ctx)
	killDone := make(chan struct{})
	go func() {
		defer close(killDone)
		<-communicationCtx.Done()
		if err := aggregate.Kill(); err != nil {
			slog.Warn("communication aggregate cgroup kill failed", "path", aggregate.Path, "err", err)
		}
	}()
	defer func() {
		cancelCommunication()
		<-killDone
	}()

	type participantPipe struct {
		stdinRead    *os.File
		managerWrite *os.File
		managerRead  *os.File
		stdoutWrite  *os.File
	}
	pipes := make([]participantPipe, len(participants))
	managerFiles := make([]*os.File, 0, len(participants)*2+1)
	managerFilesClosed := make(chan struct{})
	var managerFilesCloseOnce sync.Once
	closeManagerFiles := func() {
		managerFilesCloseOnce.Do(func() {
			for _, file := range managerFiles {
				if file != nil {
					_ = file.Close()
				}
			}
			close(managerFilesClosed)
		})
	}
	closePipes := func() {
		for _, pipe := range pipes {
			for _, file := range []*os.File{pipe.stdinRead, pipe.stdoutWrite} {
				if file != nil {
					_ = file.Close()
				}
			}
		}
		closeManagerFiles()
	}
	defer closePipes()

	for i := range pipes {
		stdinRead, managerWrite, pipeErr := os.Pipe()
		if pipeErr != nil {
			return communicationFailure("communication pipe setup failed", "communication:pipe", 0)
		}
		managerRead, stdoutWrite, pipeErr := os.Pipe()
		if pipeErr != nil {
			_ = stdinRead.Close()
			_ = managerWrite.Close()
			return communicationFailure("communication pipe setup failed", "communication:pipe", 0)
		}
		for _, file := range []*os.File{stdinRead, managerWrite, managerRead, stdoutWrite} {
			if pipeErr = file.Chown(int(security.CommunicationManagerUID), int(security.CommunicationManagerGID)); pipeErr != nil {
				_ = stdinRead.Close()
				_ = managerWrite.Close()
				_ = managerRead.Close()
				_ = stdoutWrite.Close()
				return communicationFailure("communication pipe ownership setup failed", "communication:pipe", 0)
			}
		}
		pipes[i] = participantPipe{stdinRead: stdinRead, managerWrite: managerWrite, managerRead: managerRead, stdoutWrite: stdoutWrite}
		managerFiles = append(managerFiles, managerRead, managerWrite)
	}
	resultRead, resultWrite, err := os.Pipe()
	if err != nil {
		return communicationFailure("manager result pipe setup failed", "communication:result_protocol", 0)
	}
	if err := resultRead.Chown(int(security.CommunicationManagerUID), int(security.CommunicationManagerGID)); err != nil {
		_ = resultRead.Close()
		_ = resultWrite.Close()
		return communicationFailure("manager result pipe ownership setup failed", "communication:result_protocol", 0)
	}
	defer resultRead.Close()
	managerFiles = append(managerFiles, resultWrite)
	resultFD := 6 + len(managerFiles) - 1

	seedFD := -1
	if competitive {
		// Participants run beside the manager and can read its argv through
		// procfs, so the seed travels in a descriptor only the manager holds.
		seedFile, seedErr := newCommunicationSeedFile(req.Communication.MatchSeed, int(security.CommunicationManagerUID), int(security.CommunicationManagerGID))
		if seedErr != nil {
			slog.Warn("communication match seed setup failed", "err", seedErr)
			return communicationFailure("manager match seed setup failed", "communication:seed", 0)
		}
		managerFiles = append(managerFiles, seedFile)
		seedFD = 6 + len(managerFiles) - 1
	}

	manager.args = append(manager.args, inputPath, answerPath, "/proc/self/fd/"+strconv.Itoa(resultFD), strconv.Itoa(len(participants)))
	for i := range participants {
		readFD := 6 + i*2
		writeFD := readFD + 1
		manager.args = append(manager.args, "/proc/self/fd/"+strconv.Itoa(readFD), "/proc/self/fd/"+strconv.Itoa(writeFD))
	}
	if seedFD >= 0 {
		manager.args = append(manager.args, "/proc/self/fd/"+strconv.Itoa(seedFD))
	}

	managerResultCh := make(chan communicationManagerProtocol, 1)
	go func() {
		var managerResult communicationManagerResult
		var readErr error
		if functionGrader {
			managerResult, readErr = readFunctionGraderResult(resultRead)
		} else {
			managerResult, readErr = readCommunicationResult(resultRead, req.Communication.Version)
		}
		managerResultCh <- communicationManagerProtocol{result: managerResult, err: readErr, completedAt: time.Now()}
	}()

	totalProcesses := len(participants) + 1
	readyCh := make(chan bool, totalProcesses)
	releaseTargets := make(chan struct{})
	processCh := make(chan communicationProcessResult, totalProcesses)
	allParticipantsStarted := make(chan struct{})
	allTargetsStarted := make(chan struct{})
	var startedTargets atomic.Int32
	onTargetStarted := func() {
		if startedTargets.Add(1) == int32(totalProcesses) {
			close(allTargetsStarted)
		}
	}
	managerFilesMonitorDone := make(chan struct{})
	go func() {
		defer close(managerFilesMonitorDone)
		select {
		case <-allParticipantsStarted:
		case <-communicationCtx.Done():
		case <-managerFilesClosed:
		}
		closeManagerFiles()
	}()
	defer func() {
		cancelCommunication()
		<-managerFilesMonitorDone
	}()
	participantCancels := make([]context.CancelCauseFunc, len(participants))
	participantTimers := make([]*time.Timer, len(participants))
	participantDeadlineNano := make([]atomic.Int64, len(participants))
	var startedParticipants atomic.Int32
	var firstParticipantFailure *communicationProcessResult
	var managerCompletedAt time.Time
	cancellationTriggered := false
	var participantCancellationAt time.Time
	var participantCancellationNano atomic.Int64
	var functionGraderParticipantStats *cgroup.Stats
	if functionGrader && aggregate.Path != "" {
		// The function grader has exactly one participant. Collect its final
		// counters before the supervisor removes the child cgroup.
		functionGraderParticipantStats = &cgroup.Stats{}
	}

	for i := range participants {
		participantCtx, cancelParticipant := context.WithCancelCause(communicationCtx)
		participantCancels[i] = cancelParticipant
		process := participants[i]
		process.args = append(process.args, strconv.Itoa(i))
		pipe := pipes[i]
		participantOutput := &communicationOutputWriter{
			target:    pipe.stdoutWrite,
			remaining: int64(communicationOutputLimitBytes(process.request)),
			onLimit:   func() { cancelParticipant(context.Canceled) },
		}
		go func(index int, prepared communicationPreparedProcess) {
			started := false
			res := executeSandboxCommandWithStreams(
				participantCtx,
				prepared.ws,
				prepared.args,
				prepared.request,
				sandboxStreamConfig{
					workMeasurement: prepared.meter,
					stdin:           pipe.stdinRead,
					liveStdin:       true,
					stdout:          participantOutput,
					onStdoutDone:    func() { _ = pipe.stdoutWrite.Close() },
					identity:        communicationParticipantIdentity(index),
					onTargetReady:   func() { readyCh <- false },
					onTargetStarted: func() {
						started = true
						if startedParticipants.Add(1) == int32(len(participants)) {
							close(allParticipantsStarted)
						}
						onTargetStarted()
					},
					targetRelease:           releaseTargets,
					communicationRestricted: true,
					finalCgroupStats:        functionGraderParticipantStats,
					cpuNormalizer:           s.cpuNormalizer,
				},
				Hooks{},
				communicationDiagnosticBytes,
				tuning,
				aggregate.Path,
			)
			if participantOutput.exceeded.Load() {
				res.Status = model.RunStatusRE
				res.Reason = "participant output limit exceeded"
				res.VerdictSource = "output_limit"
			}
			completedAt := time.Now()
			interrupted := participantCtx.Err() != nil
			if online {
				finishPeerWorkClock(prepared.request, prepared.meter, &res, peerWorkClockCause(ctx, participantCtx), "participant")
			}
			process := communicationProcessResult{
				started:     started,
				entryPoint:  prepared.entryPoint,
				participant: index,
				request:     prepared.request,
				result:      res,
				completedAt: completedAt,
				meter:       prepared.meter,
				interrupted: interrupted,
			}
			if deadlineAt := participantDeadlineNano[index].Load(); deadlineAt != 0 {
				process.wallDeadlineAt = time.Unix(0, deadlineAt)
			}
			processCh <- process
		}(i, process)
	}

	var managerDeadlineNano atomic.Int64
	managerCtx, cancelManager := context.WithCancelCause(communicationCtx)
	defer cancelManager(context.Canceled)
	go func() {
		started := false
		res := executeSandboxCommandWithStreams(
			managerCtx,
			manager.ws,
			manager.args,
			manager.request,
			sandboxStreamConfig{
				workMeasurement: manager.meter,
				identity: sandboxIdentity{
					uid: security.CommunicationManagerUID,
					gid: security.CommunicationManagerGID,
				},
				extraFiles:    managerFiles,
				onTargetReady: func() { readyCh <- true },
				onTargetStarted: func() {
					started = true
					onTargetStarted()
				},
				targetRelease:           releaseTargets,
				communicationRestricted: true,
				cpuNormalizer:           s.cpuNormalizer,
			},
			Hooks{},
			communicationDiagnosticBytes,
			tuning,
			aggregate.Path,
		)
		completedAt := time.Now()
		interrupted := managerCtx.Err() != nil
		if online {
			finishPeerWorkClock(manager.request, manager.meter, &res, peerWorkClockCause(ctx, managerCtx), "manager")
		}
		process := communicationProcessResult{
			completedAt: completedAt,
			started:     started,
			entryPoint:  manager.entryPoint,
			manager:     true,
			participant: -1,
			request:     manager.request,
			result:      res,
			meter:       manager.meter,
			interrupted: interrupted,
		}
		if deadlineAt := managerDeadlineNano.Load(); deadlineAt != 0 {
			process.wallDeadlineAt = time.Unix(0, deadlineAt)
		}
		publishCommunicationManagerProcess(processCh, process, closeManagerFiles)
	}()

	readyProcesses := 0
	results := make([]communicationProcessResult, 0, totalProcesses)
	released := false
	startupTimer := time.NewTimer(communicationStartupTimeout)
	defer startupTimer.Stop()
	// A fast failing player must not prevent the other targets from starting.
	// Otherwise coordinator cancellation looks like a sandbox startup failure.
	cancelAfterParticipantFailure := func() {
		if !competitive && !functionGrader {
			participantCancellationAt = time.Now()
			cancelCommunication()
			return
		}
		go cancelCommunicationAfterStartupBoundary(func() {
			participantCancellationNano.CompareAndSwap(0, time.Now().UnixNano())
			if functionGrader {
				// Only the manager is left. Let its supervisor record the
				// cancellation before any aggregate cgroup kill can race it.
				cancelManager(context.Canceled)
				return
			}
			cancelCommunication()
		}, allTargetsStarted, startupTimer.C, communicationCtx.Done())
	}
	for readyProcesses < totalProcesses {
		select {
		case managerReady := <-readyCh:
			readyProcesses++
			_ = managerReady
		case process := <-processCh:
			results = append(results, process)
			if !process.manager && communicationProcessFailed(process) {
				failure := process
				firstParticipantFailure = &failure
				participantCancellationAt = time.Now()
			}
			cancellationTriggered = true
			cancelCommunication()
			if !released {
				close(releaseTargets)
				released = true
			}
			readyProcesses = totalProcesses
		case <-ctx.Done():
			cancellationTriggered = true
			cancelCommunication()
			if !released {
				close(releaseTargets)
				released = true
			}
			readyProcesses = totalProcesses
		case <-startupTimer.C:
			cancellationTriggered = true
			cancelCommunication()
			if !released {
				close(releaseTargets)
				released = true
			}
			readyProcesses = totalProcesses
		}
	}
	if !released {
		close(releaseTargets)
		released = true
		wallCause := context.Canceled
		if online || functionGrader {
			wallCause = context.DeadlineExceeded
		}
		for i := range participantTimers {
			cancel := participantCancels[i]
			participantTimers[i] = time.AfterFunc(time.Duration(participantWallMs)*time.Millisecond, func() {
				if competitive || online || functionGrader {
					participantDeadlineNano[i].CompareAndSwap(0, time.Now().UnixNano())
				}
				cancel(wallCause)
			})
		}
		managerTimer := time.AfterFunc(time.Duration(managerWallMs)*time.Millisecond, func() {
			if competitive || online || functionGrader {
				managerDeadlineNano.CompareAndSwap(0, time.Now().UnixNano())
			}
			cancelManager(wallCause)
		})
		defer managerTimer.Stop()
	}
	defer func() {
		for _, timer := range participantTimers {
			if timer != nil {
				timer.Stop()
			}
		}
		for _, cancel := range participantCancels {
			if cancel != nil {
				cancel(context.Canceled)
			}
		}
	}()

	var managerProtocol communicationManagerProtocol
	managerProtocolReceived := false
	var managerExitTimer *time.Timer
	var managerExitWaitDone chan struct{}
	for len(results) < totalProcesses {
		process := <-processCh
		results = append(results, process)
		if process.manager {
			managerCompletedAt = process.completedAt
			managerProtocol = <-managerResultCh
			managerProtocolReceived = true
			if communicationProcessFailed(process) || managerProtocol.err != nil {
				cancellationTriggered = true
				cancelCommunication()
			} else if !functionGrader {
				managerExitWaitDone = make(chan struct{})
				managerExitTimer = time.AfterFunc(communicationExitGrace, func() {
					defer close(managerExitWaitDone)
					cancelCommunicationAfterStartupBoundary(
						cancelCommunication,
						allParticipantsStarted,
						startupTimer.C,
						communicationCtx.Done(),
					)
				})
			}
			continue
		}
		if communicationProcessFailed(process) &&
			firstParticipantFailure == nil &&
			!cancellationTriggered &&
			ctx.Err() == nil &&
			((!functionGrader && communicationParticipantFailureOverridesManager(process, managerCompletedAt)) ||
				(functionGrader && communicationIndependentParticipantFault(process, time.Time{}))) {
			failure := process
			firstParticipantFailure = &failure
			cancellationTriggered = true
			cancelAfterParticipantFailure()
		}
	}
	if competitive && firstParticipantFailure != nil {
		participantCancellationNano.CompareAndSwap(0, time.Now().UnixNano())
	}
	cancelCommunication()
	if managerExitTimer != nil {
		if !managerExitTimer.Stop() {
			<-managerExitWaitDone
		}
	}
	if !managerProtocolReceived {
		managerProtocol = <-managerResultCh
	}

	if competitive || online || functionGrader {
		for i := range results {
			if results[i].manager {
				results[i].resultProtocolAt = managerProtocol.completedAt
			}
		}
		if canceledAt := participantCancellationNano.Load(); canceledAt != 0 {
			participantCancellationAt = time.Unix(0, canceledAt)
		}
	}
	if competitive {
		response = buildCommunicationMatchResponse(req, results, managerProtocol.result.match, managerProtocol.err,
			int(startedParticipants.Load()), timing.SinceMillis(startedAt), firstParticipantFailure, participantCancellationAt, ctx.Err())
	} else if functionGrader {
		response = buildFunctionGraderResponse(results, managerProtocol.result, managerProtocol.err,
			int(startedParticipants.Load()), timing.SinceMillis(startedAt), firstParticipantFailure, participantCancellationAt, ctx.Err())
	} else {
		response = buildCommunicationResponse(
			results, managerProtocol.result, managerProtocol.err, int(startedParticipants.Load()),
			timing.SinceMillis(startedAt), firstParticipantFailure,
		)
	}
	if online && !competitive {
		finalizeLegacyCommunicationClock(req, &response, results, managerProtocol, firstParticipantFailure, participantCancellationAt, ctx.Err())
	}
	if aggregate.Path != "" {
		stats, statErr := cgroup.ReadStats(aggregate.Path)
		if statErr != nil {
			slog.Warn("communication aggregate cgroup stats failed", "path", aggregate.Path, "err", statErr)
			if competitive || online || functionGrader {
				response.Status = model.RunStatusInitFail
				if competitive {
					response.Status = model.RunStatusRE
				}
				response.Reason = "communication aggregate resource accounting failed"
				response.VerdictSource = "communication:aggregate_accounting"
				if competitive {
					response.Match = communicationMatchFailure(req, response.Reason)
				}
				response.Score = nil
			}
		} else {
			if peakKB := (stats.MemoryPeakBytes + 1023) / 1024; peakKB > response.MemoryKB {
				response.MemoryKB = peakKB
			}
			if online || functionGrader || response.Status == model.RunStatusAccepted || response.Status == model.RunStatusWA {
				if (stats.MemoryLimitBreached(0) || stats.PidsLimitBreached()) &&
					!(functionGrader && functionGraderParticipantLimit(response, stats, functionGraderParticipantStats)) {
					response.Status = model.RunStatusRE
					response.Reason = "communication aggregate resource limit exceeded"
					response.VerdictSource = "communication:aggregate"
					zero := 0.0
					response.Score = &zero
					if online || functionGrader {
						response.Status, response.Score = model.RunStatusInitFail, nil
					}
					if competitive {
						response.Match = communicationMatchFailure(req, response.Reason)
						response.Score = nil
					}
				}
			}
		}
	}
	if !functionGrader && response.Status != model.RunStatusAccepted {
		for _, process := range results {
			if process.manager || len(process.result.Stderr) == 0 {
				continue
			}
			response.Stderr, response.StderrTruncated = capturedOutputValue(process.result.Stderr, responseStderrLimitBytes(req))
			break
		}
	}
	attachCommunicationRoleTiming(req, &response, results)
	emitCapturedLog(hooks, "stderr", []byte(response.Stderr), responseStderrLimitBytes(req))
	return response
}

// The coordinator calls this after every process result and pipe close that
// selects a verdict. Neither precise accounting nor Durante report collection
// belongs on the path that determines whether a seat forfeited.
func attachCommunicationRoleTiming(req *model.RunRequest, response *model.RunResponse, processes []communicationProcessResult) {
	spec := req.Communication
	response.CommunicationCPUByRole = make([]model.CommunicationRoleCPU, spec.ParticipantCount+1)
	if req.WorkMeasurement {
		response.WorkMeasurements = make([]model.WorkMeasurementProcess, len(response.CommunicationCPUByRole))
	}
	totalNs, totalRawNs := new(uint64), new(uint64)
	anyStarted := false
	for _, process := range processes {
		index := spec.ParticipantCount
		row := model.CommunicationRoleCPU{
			Role: "manager", ProgramID: spec.ManagerProgramID,
			Started: process.started, Interrupted: process.interrupted,
			ExecutionStatus: process.result.Status, ExitCode: process.result.ExitCode,
			CPULimitMs: process.request.Limits.TimeMs, CPUTimeMs: process.result.CPUTimeMs,
		}
		if !process.manager {
			seat := process.participant
			index = seat
			row.Role, row.ProgramID, row.ParticipantIndex = "participant", spec.ParticipantProgramID, &seat
			if spec.Version == 2 {
				row.ProgramID = spec.ParticipantProgramIDs[seat]
			}
		}
		if process.started {
			anyStarted = true
			row.CPUTimeNs = measuredStepCPUTime(process.result.CPUTimeNs, process.result.CPUAccounting)
			row.RawCPUTimeMs, row.RawCPUTimeNs = process.result.RawCPUTimeMs, process.result.RawCPUTimeNs
			totalNs = sumStepNanoseconds(totalNs, row.CPUTimeNs)
			totalRawNs = sumStepNanoseconds(totalRawNs, row.RawCPUTimeNs)
		}
		response.CommunicationCPUByRole[index] = row
		if req.WorkMeasurement {
			status, _, _ := communicationFinalProcessStatus(process)
			interrupted := row.Interrupted || status == model.RunStatusTLE || status == model.RunStatusMLE || status == model.RunStatusWLE
			response.WorkMeasurements[index] = collectPeerWorkMeasurement(process.meter, process.result, interrupted, row.Role, row.ProgramID, row.ParticipantIndex)
		}
	}
	if anyStarted {
		if totalNs != nil {
			response.CPUTimeNs = *totalNs
		}
		response.RawCPUTimeNs = totalRawNs
	}
}

func communicationWallAllowanceMs(deploymentTarget platform.DeploymentTarget, cgroupParent string, participantCount, availableCPUs, timeLimitMs int) (int64, bool) {
	if timeLimitMs <= 0 {
		return 0, false
	}
	if deploymentTarget != platform.DeploymentTargetCloudRun || strings.TrimSpace(cgroupParent) != "" {
		return int64(timeLimitMs), true
	}
	if participantCount < 1 || availableCPUs <= 0 {
		return 0, false
	}
	effectiveTargetCPUs := max(1, availableCPUs-1)
	totalTargets := participantCount + 1
	waves := int64((totalTargets + effectiveTargetCPUs - 1) / effectiveTargetCPUs)
	if int64(timeLimitMs) > math.MaxInt64/waves {
		return math.MaxInt64, false
	}
	base := int64(timeLimitMs) * waves
	if base > (math.MaxInt64-99)/communicationWallSlackPercent {
		return math.MaxInt64, false
	}
	slack := max(communicationWallMinimumSlackMs, (base*communicationWallSlackPercent+99)/100)
	if base > math.MaxInt64-slack {
		return math.MaxInt64, false
	}
	return base + slack, true
}

func communicationMemoryWithinBudget(participantCount, participantMemoryMB, budgetMB int) (int64, bool) {
	if participantCount < 1 || participantMemoryMB <= 0 || budgetMB <= 0 {
		return 0, false
	}
	count := int64(participantCount)
	perParticipant := int64(participantMemoryMB)
	if count > 0 && perParticipant > (math.MaxInt64-communicationManagerMemoryMB)/count {
		return math.MaxInt64, false
	}
	declared := count*perParticipant + communicationManagerMemoryMB
	return declared, declared <= int64(budgetMB)
}

func communicationWorkspaceWithinBudget(participantCount int, participantWorkspaceBytes, managerWorkspaceBytes, workRootBytes int64) (int64, bool) {
	if participantCount < 1 || participantWorkspaceBytes <= 0 || managerWorkspaceBytes <= 0 || workRootBytes <= 0 {
		return 0, false
	}
	count := int64(participantCount)
	reserve := workRootBytes / communicationWorkspaceReserveDivisor
	if managerWorkspaceBytes > math.MaxInt64-reserve {
		return math.MaxInt64, false
	}
	if participantWorkspaceBytes > (math.MaxInt64-managerWorkspaceBytes-reserve)/count {
		return math.MaxInt64, false
	}
	declared := count*participantWorkspaceBytes + managerWorkspaceBytes + reserve
	return declared, declared <= workRootBytes
}

func communicationProgramDecodedBytes(program model.RunProgram) (int64, error) {
	var total int64
	for _, binary := range program.Binaries {
		decoded, err := io.Copy(io.Discard, base64.NewDecoder(base64.StdEncoding, strings.NewReader(binary.DataB64)))
		if err != nil {
			return 0, err
		}
		if decoded > math.MaxInt64-total {
			return math.MaxInt64, fmt.Errorf("communication artifact size overflow")
		}
		total += decoded
	}
	return total, nil
}

func communicationPrograms(req *model.RunRequest) (model.RunProgram, model.RunProgram) {
	var participant model.RunProgram
	var manager model.RunProgram
	for _, program := range req.Programs {
		switch program.ID {
		case req.Communication.ParticipantProgramID:
			participant = program
		case req.Communication.ManagerProgramID:
			manager = program
		}
	}
	return participant, manager
}

func communicationProgramRequest(req *model.RunRequest, program model.RunProgram, limits model.Limits) *model.RunRequest {
	return &model.RunRequest{
		WorkMeasurement: req.WorkMeasurement,
		Lang:            program.Lang,
		Binaries:        program.Binaries,
		EntryPoint:      program.EntryPoint,
		Limits:          limits,
		CaptureLimits:   req.CaptureLimits,
		ProblemID:       req.ProblemID,
		RuntimeProfile:  req.RuntimeProfile,
	}
}

func communicationManagerLimits(participant model.Limits) model.Limits {
	managerTime := participant.TimeMs + 1000
	if managerTime < defaultSPJTimeMs {
		managerTime = defaultSPJTimeMs
	}
	if managerTime > runvalidation.MaxTimeMs {
		managerTime = runvalidation.MaxTimeMs
	}
	return model.Limits{
		TimeMs:         managerTime,
		MemoryMB:       communicationManagerMemoryMB,
		OutputBytes:    participant.OutputBytes,
		WorkspaceBytes: communicationManagerWorkspaceBytes,
	}
}

func prepareCommunicationProcess(req *model.RunRequest, tuning config.RuntimeTuningConfig, label string) (communicationPreparedProcess, *model.RunResponse) {
	workDir, ws, args, failure := prepareInteractiveCommand(req, tuning, label)
	if failure != nil {
		return communicationPreparedProcess{}, failure
	}
	entryPoint := ""
	if len(args) > 0 {
		entryPoint, _ = filepath.Rel(ws.BoxDir, args[0])
	}
	args, err := canonicalizeCommunicationExecutable(ws, args, label)
	if err != nil {
		_ = os.RemoveAll(workDir)
		return communicationPreparedProcess{}, &model.RunResponse{Status: model.RunStatusInitFail, Reason: label + " executable canonicalization failed"}
	}
	return communicationPreparedProcess{workDir: workDir, ws: ws, args: args, request: req, entryPoint: entryPoint}, nil
}

func canonicalizeCommunicationExecutable(ws Workspace, args []string, label string) ([]string, error) {
	if len(args) == 0 {
		return nil, fmt.Errorf("communication command is empty")
	}
	source, err := filepath.Abs(args[0])
	if err != nil {
		return nil, err
	}
	boxRoot, err := filepath.Abs(ws.BoxDir)
	if err != nil {
		return nil, err
	}
	if source != boxRoot && !strings.HasPrefix(source, boxRoot+string(os.PathSeparator)) {
		return nil, fmt.Errorf("communication executable is outside workspace")
	}
	info, err := os.Lstat(source)
	if err != nil {
		return nil, err
	}
	if !info.Mode().IsRegular() || info.Mode().Perm()&0o111 == 0 {
		return nil, fmt.Errorf("communication executable is not a regular executable")
	}
	destination := filepath.Join(filepath.Dir(source), ".aonohako-communication-"+label)
	if destination != source {
		if _, err := os.Lstat(destination); err == nil {
			return nil, fmt.Errorf("reserved communication executable path already exists")
		} else if !os.IsNotExist(err) {
			return nil, err
		}
		if err := os.Rename(source, destination); err != nil {
			return nil, err
		}
	}
	canonical := append([]string(nil), args...)
	canonical[0] = destination
	return canonical, nil
}

func cloneCommunicationProcess(template communicationPreparedProcess, req *model.RunRequest) (communicationPreparedProcess, error) {
	workDir, err := createRunWorkDir()
	if err != nil {
		return communicationPreparedProcess{}, err
	}
	ws, err := prepareWorkspaceDirs(workDir)
	if err != nil {
		_ = os.RemoveAll(workDir)
		return communicationPreparedProcess{}, err
	}
	if err := copyReadOnlyArtifacts(template.ws.BoxDir, ws.BoxDir); err != nil {
		_ = os.RemoveAll(workDir)
		return communicationPreparedProcess{}, err
	}
	args := make([]string, len(template.args))
	for i, arg := range template.args {
		args[i] = strings.Replace(arg, template.ws.RootDir, ws.RootDir, 1)
	}
	return communicationPreparedProcess{workDir: workDir, ws: ws, args: args, request: req, entryPoint: template.entryPoint}, nil
}

func copyReadOnlyArtifacts(sourceRoot, destinationRoot string) error {
	return filepath.WalkDir(sourceRoot, func(path string, entry os.DirEntry, walkErr error) error {
		if walkErr != nil {
			return walkErr
		}
		relative, err := filepath.Rel(sourceRoot, path)
		if err != nil || relative == "." {
			return err
		}
		destination := filepath.Join(destinationRoot, relative)
		if entry.Type()&os.ModeSymlink != 0 {
			return fmt.Errorf("participant artifact contains a symlink: %s", relative)
		}
		if entry.IsDir() {
			return os.MkdirAll(destination, 0o777|os.ModeSticky)
		}
		info, err := entry.Info()
		if err != nil {
			return err
		}
		if !info.Mode().IsRegular() || info.Mode().Perm()&0o222 != 0 {
			return fmt.Errorf("participant artifact is not a read-only regular file: %s", relative)
		}
		stat, ok := info.Sys().(*syscall.Stat_t)
		if !ok || stat.Uid != uint32(os.Geteuid()) {
			return fmt.Errorf("participant artifact is not owned by executor uid %d: %s", os.Geteuid(), relative)
		}
		source, err := os.Open(path)
		if err != nil {
			return err
		}
		destinationFile, err := os.OpenFile(destination, os.O_CREATE|os.O_EXCL|os.O_WRONLY, 0o600)
		if err != nil {
			_ = source.Close()
			return err
		}
		_, copyErr := io.Copy(destinationFile, source)
		closeDestinationErr := destinationFile.Close()
		closeSourceErr := source.Close()
		if copyErr != nil {
			_ = os.Remove(destination)
			return copyErr
		}
		if closeDestinationErr != nil {
			_ = os.Remove(destination)
			return closeDestinationErr
		}
		if closeSourceErr != nil {
			_ = os.Remove(destination)
			return closeSourceErr
		}
		if err := os.Chmod(destination, info.Mode().Perm()); err != nil {
			_ = os.Remove(destination)
			return err
		}
		copiedInfo, err := os.Stat(destination)
		if err != nil {
			return err
		}
		copiedStat, ok := copiedInfo.Sys().(*syscall.Stat_t)
		if !ok || copiedStat.Uid != uint32(os.Geteuid()) || copiedInfo.Mode().Perm()&0o222 != 0 {
			return fmt.Errorf("copied participant artifact failed ownership or mode validation: %s", relative)
		}
		return nil
	})
}

func writeCommunicationDataFile(ctx context.Context, dir, pattern, inline, rawURL string, maxBytes int64) (string, error) {
	if strings.TrimSpace(rawURL) == "" {
		if int64(len(inline)) > maxBytes {
			return "", fmt.Errorf("communication data exceeds remaining manager workspace")
		}
		return writeTempFile(dir, pattern, inline)
	}
	if maxBytes <= 0 {
		return "", fmt.Errorf("communication manager workspace is full")
	}
	reader, err := openStdinURL(ctx, rawURL, maxBytes, nil)
	if err != nil {
		return "", err
	}
	defer reader.Close()
	return writeTempFileFromReader(dir, pattern, reader, maxBytes)
}

func communicationWorkspaceRemaining(root string, limit int64) (int64, error) {
	usage, err := workspacequota.Scan(root)
	if err != nil {
		return 0, err
	}
	if usage.Bytes > limit {
		return 0, fmt.Errorf("communication workspace exceeds %d bytes", limit)
	}
	return limit - usage.Bytes, nil
}

func communicationWorkRootHasReserve(path string, reserveBytes int64) (bool, int64) {
	if reserveBytes < 0 {
		return false, 0
	}
	var stats syscall.Statfs_t
	if err := syscall.Statfs(path, &stats); err != nil || stats.Bsize <= 0 {
		return false, 0
	}
	if uint64(stats.Bavail) > uint64(math.MaxInt64)/uint64(stats.Bsize) {
		return true, math.MaxInt64
	}
	freeBytes := int64(stats.Bavail) * int64(stats.Bsize)
	return freeBytes >= reserveBytes, freeBytes
}

func createCommunicationCgroup(parent string, participantCount int, limits model.Limits) (cgroup.Group, error) {
	if strings.TrimSpace(parent) == "" {
		return cgroup.Group{}, nil
	}
	if err := cgroup.EnableControllers(parent, []string{"cpu", "memory", "pids"}); err != nil {
		return cgroup.Group{}, err
	}
	memoryBytes := (int64(participantCount)*int64(limits.MemoryMB) + communicationManagerMemoryMB) * 1024 * 1024
	pids := (participantCount + 1) * (sandboxThreadLimit + 16)
	group, err := cgroup.CreateRunGroup(parent, cgroup.RunName("communication"), cgroup.Limits{
		MemoryMaxBytes:  memoryBytes,
		PidsMax:         pids,
		CPUQuotaMicros:  int64(participantCount+1) * cgroup.SingleCPUQuotaMicros,
		CPUPeriodMicros: cgroup.DefaultCPUPeriodMicros,
	})
	if err != nil {
		return cgroup.Group{}, err
	}
	if err := cgroup.EnableControllers(group.Path, []string{"cpu", "memory", "pids"}); err != nil {
		cleanupSandboxCgroup("communication-setup", group)
		return cgroup.Group{}, err
	}
	return group, nil
}

func communicationParticipantIdentity(index int) sandboxIdentity {
	id, ok := security.CommunicationParticipantUIDForIndex(index)
	if !ok {
		panic("communication participant identity index is out of range")
	}
	return sandboxIdentity{uid: id, gid: id}
}

func readCommunicationManagerResult(reader io.Reader) (communicationManagerResult, error) {
	data, err := io.ReadAll(io.LimitReader(reader, communicationResultMaxBytes+1))
	if err != nil {
		return communicationManagerResult{}, err
	}
	if len(data) > communicationResultMaxBytes {
		return communicationManagerResult{}, fmt.Errorf("manager result exceeds %d bytes", communicationResultMaxBytes)
	}
	decoder := json.NewDecoder(strings.NewReader(string(data)))
	decoder.DisallowUnknownFields()
	var result communicationManagerResult
	if err := decoder.Decode(&result); err != nil {
		return communicationManagerResult{}, fmt.Errorf("invalid manager result: %w", err)
	}
	var trailing any
	if err := decoder.Decode(&trailing); !errors.Is(err, io.EOF) {
		return communicationManagerResult{}, fmt.Errorf("manager result must contain exactly one JSON object")
	}
	if result.Verdict != "accepted" && result.Verdict != "wrong_answer" {
		return communicationManagerResult{}, fmt.Errorf("invalid manager verdict")
	}
	if result.Score == nil || math.IsNaN(*result.Score) || math.IsInf(*result.Score, 0) || *result.Score < 0 || *result.Score > 1 {
		return communicationManagerResult{}, fmt.Errorf("manager score must be between 0 and 1")
	}
	if len(result.Message) > communicationMessageMaxBytes {
		return communicationManagerResult{}, fmt.Errorf("manager message exceeds %d bytes", communicationMessageMaxBytes)
	}
	return result, nil
}

func communicationProcessFailed(process communicationProcessResult) bool {
	status, _, _ := classifyRunStatusWithoutOutput(process.request, process.result)
	if status != "OK" {
		return true
	}
	return process.result.ExitCode == nil || *process.result.ExitCode != 0
}

func publishCommunicationManagerProcess(processCh chan<- communicationProcessResult, process communicationProcessResult, closeManagerFiles func()) {
	if process.completedAt.IsZero() {
		process.completedAt = time.Now()
	}
	processCh <- process
	closeManagerFiles()
}

func cancelCommunicationAfterStartupBoundary(cancel context.CancelFunc, allParticipantsStarted <-chan struct{}, startupTimeout <-chan time.Time, communicationDone <-chan struct{}) {
	select {
	case <-allParticipantsStarted:
	case <-startupTimeout:
	case <-communicationDone:
	}
	cancel()
}

func communicationParticipantFailureOverridesManager(process communicationProcessResult, managerCompletedAt time.Time) bool {
	if process.request != nil && process.request.WorkMeasurementClock != nil {
		return process.result.VerdictSource != "durante_peer_cancelled"
	}
	if process.result.VerdictSource == "sandbox_helper_oom" || process.result.VerdictSource == "sandbox_init" {
		return true
	}
	return managerCompletedAt.IsZero() || process.completedAt.Before(managerCompletedAt)
}

func addCommunicationProcessUsage(response *model.RunResponse, result execResult) {
	response.CPUTimeMs += result.CPUTimeMs
	response.RawCPUTimeMs = sumRawCPUTime(response.RawCPUTimeMs, result.RawCPUTimeMs)
	response.ProcessCPUTimeMs += result.ProcessCPUTimeMs
	response.MemoryKB += result.MemoryKB
}

func buildCommunicationResponse(processes []communicationProcessResult, managerResult communicationManagerResult, managerResultErr error, startedParticipants int, wallTimeMs int64, firstParticipantFailure *communicationProcessResult) model.RunResponse {
	response := model.RunResponse{
		Status:              model.RunStatusRE,
		TimeMs:              wallTimeMs,
		WallTimeMs:          wallTimeMs,
		VerdictSource:       "communication",
		StartedParticipants: startedParticipants,
	}
	zero := 0.0
	response.Score = &zero
	var manager *communicationProcessResult
	for i := range processes {
		process := processes[i]
		addCommunicationProcessUsage(&response, process.result)
		if process.manager {
			manager = &process
		}
	}

	if firstParticipantFailure != nil {
		process := *firstParticipantFailure
		status, reason, source := classifyRunStatusWithoutOutput(process.request, process.result)
		if status == "OK" && (process.result.ExitCode == nil || *process.result.ExitCode != 0) {
			status = model.RunStatusRE
			source = "exit_code"
		}
		if status == model.RunStatusInitFail || status == "OK" {
			status = model.RunStatusRE
		}
		response.Status = status
		response.Reason = firstNonEmptyString(
			reason,
			process.result.Reason,
			fmt.Sprintf("participant %d failed", process.participant),
		)
		response.VerdictSource = fmt.Sprintf(
			"participant:%d:%s",
			process.participant,
			firstNonEmptyString(source, "runtime"),
		)
		return response
	}

	if manager == nil {
		response.Reason = "communication manager did not start"
		response.VerdictSource = "manager:init"
		return response
	}
	managerStatus, managerReason, managerSource := classifyRunStatusWithoutOutput(manager.request, manager.result)
	if managerStatus != "OK" || manager.result.ExitCode == nil || *manager.result.ExitCode != 0 {
		exitCode := -1
		if manager.result.ExitCode != nil {
			exitCode = *manager.result.ExitCode
		}
		slog.Warn(
			"communication manager process failed",
			"status", managerStatus,
			"source", managerSource,
			"exit_code", exitCode,
			"stderr", string(manager.result.Stderr),
		)
		response.Reason = firstNonEmptyString(managerReason, manager.result.Reason, "communication manager failed")
		response.VerdictSource = "manager:" + firstNonEmptyString(managerSource, "runtime")
		return response
	}
	if managerResultErr != nil {
		slog.Warn("communication manager result protocol failed", "err", managerResultErr)
		response.Reason = "communication manager did not produce a valid manager-result-v1 result"
		response.VerdictSource = "manager:result_protocol"
		return response
	}
	response.Score = managerResult.Score
	response.Reason = managerResult.Message
	response.VerdictSource = "manager"
	if managerResult.Verdict == "accepted" {
		response.Status = model.RunStatusAccepted
	} else {
		response.Status = model.RunStatusWA
		if strings.TrimSpace(response.Reason) == "" {
			response.Reason = "wrong answer"
		}
	}
	return response
}

func communicationFailure(reason, source string, startedParticipants int) model.RunResponse {
	zero := 0.0
	return model.RunResponse{
		Status:              model.RunStatusRE,
		Reason:              reason,
		VerdictSource:       source,
		Score:               &zero,
		StartedParticipants: startedParticipants,
	}
}
