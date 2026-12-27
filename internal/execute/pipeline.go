package execute

import (
	"bytes"
	"context"
	"encoding/base64"
	"fmt"
	"io"
	"log/slog"
	"os"
	"slices"
	"strings"
	"time"

	"aonohako/internal/config"
	"aonohako/internal/durante"
	"aonohako/internal/model"
	"aonohako/internal/runvalidation"
)

type pipelineResourceStore map[string][]byte

type pipelineArtifactStore struct {
	dir          string
	paths        map[string]string
	storedBytes  int64
	countedPaths map[string]struct{}
}

// executionPlan is the canonical, resolved representation consumed by the
// Pipeline V1 executor. Wire-level ids and resources are validated and bound
// once before any step starts.
type executionPlan struct {
	resources  pipelineResourceStore
	steps      []executionPlanStep
	finalJudge executionPlanFinalJudge
}

type executionPlanStep struct {
	id                  string
	kind                string
	program             model.RunProgram
	interactor          model.RunProgram
	interactorLimits    *model.Limits
	interactorAnswer    []byte
	hasInteractorAnswer bool
	stdin               []executionPlanInput
	outputs             []model.PipelineOutput
	limits              model.Limits
}

type executionPlanInput struct {
	resource   []byte
	artifactID string
}

type executionPlanFinalJudge struct {
	spec         model.PipelineFinalJudge
	input        []byte
	expected     []byte
	actualStepID string
	stepLimits   model.Limits
}

func newPipelineArtifactStore() (*pipelineArtifactStore, error) {
	dir, err := createRunWorkDir()
	if err != nil {
		return nil, err
	}
	if err := os.Chmod(dir, 0o700); err != nil {
		_ = os.RemoveAll(dir)
		return nil, err
	}
	return &pipelineArtifactStore{
		dir:          dir,
		paths:        map[string]string{},
		countedPaths: map[string]struct{}{},
	}, nil
}

func (s *pipelineArtifactStore) close() {
	if s != nil {
		_ = os.RemoveAll(s.dir)
	}
}

func (s *pipelineArtifactStore) put(id string, data []byte, maxBytes int64) error {
	if int64(len(data)) > maxBytes {
		return fmt.Errorf("artifact %s exceeded max_bytes", id)
	}
	if s.storedBytes+int64(len(data)) > runvalidation.MaxPipelineArtifactTotalBytes {
		return fmt.Errorf("pipeline artifacts exceeded total byte limit")
	}
	file, err := os.CreateTemp(s.dir, "artifact-*")
	if err != nil {
		return err
	}
	path := file.Name()
	ok := false
	defer func() {
		_ = file.Close()
		if !ok {
			_ = os.Remove(path)
		}
	}()
	if _, err := file.Write(data); err != nil {
		return err
	}
	if err := file.Sync(); err != nil {
		return err
	}
	if err := file.Chmod(0o400); err != nil {
		return err
	}
	if err := file.Close(); err != nil {
		return err
	}
	s.paths[id] = path
	s.countedPaths[path] = struct{}{}
	s.storedBytes += int64(len(data))
	ok = true
	return nil
}

func (s *pipelineArtifactStore) putPath(id, path string, maxBytes int64) (int64, error) {
	info, err := os.Lstat(path)
	if err != nil {
		return 0, err
	}
	if !info.Mode().IsRegular() {
		return 0, fmt.Errorf("artifact %s is not a regular file", id)
	}
	if info.Size() > maxBytes {
		return 0, fmt.Errorf("artifact %s exceeded max_bytes", id)
	}
	if _, counted := s.countedPaths[path]; !counted {
		if s.storedBytes+info.Size() > runvalidation.MaxPipelineArtifactTotalBytes {
			return 0, fmt.Errorf("pipeline artifacts exceeded total byte limit")
		}
		s.countedPaths[path] = struct{}{}
		s.storedBytes += info.Size()
	}
	s.paths[id] = path
	return info.Size(), nil
}

func (s *pipelineArtifactStore) open(id string) (*os.File, error) {
	path := s.paths[id]
	if path == "" {
		return nil, fmt.Errorf("artifact %s not found", id)
	}
	file, err := os.Open(path)
	if err != nil {
		return nil, err
	}
	info, err := file.Stat()
	if err != nil || !info.Mode().IsRegular() {
		_ = file.Close()
		return nil, fmt.Errorf("artifact %s is not a regular file", id)
	}
	return file, nil
}

func materializePipelineResources(pipeline *model.PipelineV1) (pipelineResourceStore, error) {
	resources := make(pipelineResourceStore, len(pipeline.Resources))
	var total int
	for id, resource := range pipeline.Resources {
		if strings.TrimSpace(resource.DataURL) != "" {
			return nil, fmt.Errorf("pipeline resource %s data_url was not resolved", id)
		}
		data, err := base64.StdEncoding.DecodeString(resource.DataB64)
		if err != nil {
			return nil, fmt.Errorf("pipeline resource %s decode failed", id)
		}
		if len(data) > runvalidation.MaxTextFieldBytes {
			return nil, fmt.Errorf("pipeline resource %s too large", id)
		}
		total += len(data)
		if total > runvalidation.MaxPipelineResourceTotalBytes {
			return nil, fmt.Errorf("pipeline resources total size exceeded")
		}
		resources[id] = append([]byte(nil), data...)
	}
	return resources, nil
}

func compileExecutionPlan(req *model.RunRequest) (*executionPlan, error) {
	if err := runvalidation.ValidatePipelineV1(req); err != nil {
		return nil, err
	}
	resources, err := materializePipelineResources(req.Pipeline)
	if err != nil {
		return nil, err
	}
	programs := make(map[string]model.RunProgram, len(req.Pipeline.Programs))
	for _, program := range req.Pipeline.Programs {
		programs[program.ID] = program
	}
	steps := make([]executionPlanStep, 0, len(req.Pipeline.Steps))
	for _, step := range req.Pipeline.Steps {
		kind := strings.ToLower(strings.TrimSpace(step.Executor.Kind))
		planned := executionPlanStep{
			id:               step.ID,
			kind:             kind,
			interactorLimits: step.Executor.InteractorLimits,
			outputs:          append([]model.PipelineOutput(nil), step.Outputs...),
			limits:           step.Limits,
		}
		for _, ref := range step.Stdin {
			if strings.EqualFold(strings.TrimSpace(ref.Type), "resource") {
				planned.stdin = append(planned.stdin, executionPlanInput{
					resource: resources[strings.TrimSpace(ref.ID)],
				})
			} else {
				planned.stdin = append(planned.stdin, executionPlanInput{artifactID: strings.TrimSpace(ref.ID)})
			}
		}
		if kind == "interactive" {
			planned.program = programs[strings.TrimSpace(step.Executor.ParticipantProgramID)]
			planned.interactor = programs[strings.TrimSpace(step.Executor.InteractorProgramID)]
			if answer := step.Executor.InteractorAnswer; answer != nil {
				planned.interactorAnswer = resources[strings.TrimSpace(answer.ID)]
				planned.hasInteractorAnswer = true
			}
		} else {
			planned.program = programs[strings.TrimSpace(step.Executor.ProgramID)]
		}
		steps = append(steps, planned)
	}
	judge := req.Pipeline.FinalJudge
	return &executionPlan{
		resources: resources,
		steps:     steps,
		finalJudge: executionPlanFinalJudge{
			spec:         judge,
			input:        resources[strings.TrimSpace(judge.Input.ID)],
			expected:     resources[strings.TrimSpace(judge.Expected.ID)],
			actualStepID: strings.TrimSpace(judge.Actual.StepID),
			stepLimits:   steps[len(steps)-1].limits,
		},
	}, nil
}

func preparePipelineStdin(step executionPlanStep, artifacts *pipelineArtifactStore) (*os.File, int64, error) {
	file, err := os.CreateTemp(artifacts.dir, "stdin-*")
	if err != nil {
		return nil, 0, err
	}
	removeOnError := true
	defer func() {
		if removeOnError {
			_ = file.Close()
			_ = os.Remove(file.Name())
		}
	}()
	maxBytes := stdinURLMaxBytes(step.limits)
	written := int64(0)
	for _, ref := range step.stdin {
		var reader io.Reader
		var closeReader func() error
		if ref.artifactID == "" {
			reader = bytes.NewReader(ref.resource)
		} else {
			artifact, err := artifacts.open(ref.artifactID)
			if err != nil {
				return nil, 0, err
			}
			reader = artifact
			closeReader = artifact.Close
		}
		remaining := maxBytes - written
		if remaining < 0 {
			remaining = 0
		}
		n, copyErr := io.Copy(file, io.LimitReader(reader, remaining+1))
		if closeReader != nil {
			_ = closeReader()
		}
		if copyErr != nil {
			return nil, 0, copyErr
		}
		written += n
		if written > maxBytes {
			return nil, 0, fmt.Errorf("stdin exceeded max bytes")
		}
	}
	if _, err := file.Seek(0, io.SeekStart); err != nil {
		return nil, 0, err
	}
	removeOnError = false
	return file, maxBytes, nil
}

// Each replay needs a bounded startup and execution allowance.
const (
	maxStepReplayBudget             = max(stdinURLDownloadTimeout, durante.MaxResourceTimeMs*time.Millisecond) + durante.MaxResourceTimeMs*time.Millisecond
	MaxPipelineObservationBudget    = runvalidation.MaxPipelineSteps * maxStepReplayBudget
	MaxLegacyObservationBudget      = runvalidation.MaxSteps * maxStepReplayBudget
	MaxInteractiveObservationBudget = maxStepReplayBudget
)

type pipelineObservationBudgetKey struct{}

type stepObservationBudget struct {
	maximum time.Duration
	bounded bool
}

// WithPipelineObservationBudget records a diagnostic ceiling for an observed
// execution. The worker starts this clock only after native judging finishes.
func WithPipelineObservationBudget(ctx context.Context, budget time.Duration) context.Context {
	return context.WithValue(ctx, pipelineObservationBudgetKey{}, stepObservationBudget{maximum: budget, bounded: true})
}

func stepObservationBudgetFromContext(ctx context.Context) stepObservationBudget {
	budget, _ := ctx.Value(pipelineObservationBudgetKey{}).(stepObservationBudget)
	return budget
}

func (b stepObservationBudget) allowsReplay() bool { return !b.bounded || b.maximum > 0 }

func (b stepObservationBudget) start(ctx context.Context) (context.Context, context.CancelFunc) {
	if b.bounded && b.maximum > 0 {
		return context.WithTimeout(ctx, b.maximum)
	}
	return context.WithCancel(ctx)
}

func (s *Service) runPipelineV1(ctx context.Context, req *model.RunRequest, _ Hooks, tuning config.RuntimeTuningConfig, clocks *stagedWorkClocks) model.RunResponse {
	return RedactPipelineResponse(s.runPipelineV1Private(ctx, req, tuning, clocks))
}

func (s *Service) runPipelineV1Private(ctx context.Context, req *model.RunRequest, tuning config.RuntimeTuningConfig, clocks *stagedWorkClocks) (response model.RunResponse) {
	defer func() { applyParticipantTotals(req.Pipeline, &response) }()
	var artifacts *pipelineArtifactStore
	defer func() { artifacts.close() }()

	// Keep references to immutable native resources and artifacts. Rebuild each
	// replay input only after the entire native judgment has finished.
	var replays map[string]pipelineStepReplay
	if automaticObservationRequested(req, s.workMeasurement) {
		budget := stepObservationBudgetFromContext(ctx)
		if budget.allowsReplay() {
			replays = make(map[string]pipelineStepReplay)
		}
		defer func() {
			replayCtx, cancel := budget.start(ctx)
			defer cancel()
			response.WorkMeasurementObservation = s.observePipelineSteps(replayCtx, req, response.Steps, replays, artifacts, tuning)
		}()
	}

	plan, err := compileExecutionPlan(req)
	if err != nil {
		return model.RunResponse{Status: model.RunStatusInitFail, Reason: err.Error(), VerdictSource: "pipeline:resource"}
	}
	artifacts, err = newPipelineArtifactStore()
	if err != nil {
		slog.Warn("pipeline artifact store creation failed", "err", err)
		return model.RunResponse{Status: model.RunStatusInitFail, Reason: "pipeline artifact store creation failed", VerdictSource: "pipeline:artifact"}
	}

	stepResults := make([]model.StepResult, 0, len(plan.steps))
	stepStdout := make(map[string][]byte, len(plan.steps))

	for index, step := range plan.steps {
		stdin, stdinMaxBytes, err := preparePipelineStdin(step, artifacts)
		if err != nil {
			return aggregateStepResponse(model.RunResponse{
				Status:        model.RunStatusInitFail,
				Reason:        fmt.Sprintf("step %s stdin preparation failed", step.id),
				VerdictSource: "step:" + step.id + ":stdin",
			}, stepResults)
		}

		var measurement *model.RunRequest
		if replays != nil && s.workMeasurementPolicyError == nil {
			single := pipelineObservationRequest(req, req.Pipeline.Steps[index])
			if single != nil && observationEligible(single, s.workMeasurement) == "" {
				measurement = single
			}
		}
		var transcript *interactiveTranscript
		var resp model.RunResponse
		var stdout []byte
		var participantFileOutput []byte
		var interactorOutputPath string
		var interactorOutputErr error
		participantFileOK := true
		if step.kind == "batch" {
			stepReq := pipelineBatchRequest(req, step.program, step.limits, step.outputs)
			captureRawStdout := len(stepReq.FileOutputs) > 0
			run := s.runClockedStage(ctx, stepReq, stdin, stdinMaxBytes, Hooks{}, tuning, false, captureRawStdout, clocks, step.id, step.program.ID)
			resp = run.response
			stdout = run.judgeOut
			if captureRawStdout {
				stdout = run.stdoutOut
			}
			resp.Status, resp.Reason, resp.VerdictSource = applyStdoutLimitVerdict(
				resp.Status, resp.Reason, resp.VerdictSource, run.stdoutLimitExceeded,
			)
			if len(stepReq.FileOutputs) > 0 {
				participantFileOutput = run.judgeOut
			}
		} else {
			stepReq := pipelineClockInteractiveRequest(req, step.program, step.interactor, req.Pipeline.Steps[index])
			if step.hasInteractorAnswer {
				stepReq.ExpectedStdout = string(step.interactorAnswer)
			}
			interactorOutputMax := int64(0)
			for _, output := range step.outputs {
				if strings.EqualFold(strings.TrimSpace(output.Source.Kind), "interactor_output") {
					interactorOutputMax = max(interactorOutputMax, output.MaxBytes)
				}
			}
			var interactorOutputFile *os.File
			if interactorOutputMax > 0 {
				interactorOutputFile, err = os.CreateTemp(artifacts.dir, "interactor-output-*")
				if err != nil {
					_ = stdin.Close()
					_ = os.Remove(stdin.Name())
					return aggregateStepResponse(model.RunResponse{Status: model.RunStatusInitFail, Reason: "interactor_output artifact creation failed", VerdictSource: "step:" + step.id + ":artifact"}, stepResults)
				}
				interactorOutputPath = interactorOutputFile.Name()
			}
			nativeCtx := ctx
			if measurement != nil && ctx.Value(skipInteractiveReplayKey{}) != true {
				transcript = &interactiveTranscript{}
				nativeCtx = context.WithValue(ctx, interactiveTranscriptKey{}, transcript)
			}
			plans := clocks.interactivePlans(stepReq, step.id, step.program.ID, step.interactor.ID)
			run := s.runInteractiveExecution(nativeCtx, stepReq, stdin, stdinMaxBytes, interactorOutputFile, interactorOutputMax, true, Hooks{}, tuning, plans)
			for _, row := range run.response.WorkMeasurements {
				switch row.Role {
				case "contestant":
					clocks.record(step.id, row.Role, step.program.ID, row)
				case "interactor":
					clocks.record(step.id, row.Role, step.interactor.ID, row)
				}
			}
			run.response.WorkMeasurements = nil
			if interactorOutputFile != nil {
				if closeErr := interactorOutputFile.Close(); closeErr != nil && run.interactorOutputErr == nil {
					run.interactorOutputErr = closeErr
				}
				if run.interactorOutputErr == nil {
					if chmodErr := os.Chmod(interactorOutputPath, 0o400); chmodErr != nil {
						run.interactorOutputErr = chmodErr
					}
				}
			}
			resp = run.response
			stdout = run.participantStdout
			participantFileOutput = run.participantFileOutput
			interactorOutputErr = run.interactorOutputErr
			if run.participantFileErr != nil {
				participantFileOK = false
				interactorOutputErr = run.participantFileErr
			}
		}
		_ = stdin.Close()
		_ = os.Remove(stdin.Name())

		resp.Stdout = "" // Pipeline artifacts and interactive transcripts are private.
		stepResult := stepResultFromResponse(step.id, step.program.ID, resp)
		stepResult.Stdout = ""
		if step.kind == "interactive" && len(resp.Steps) == 2 {
			roles := &model.PipelineRoleTimes{
				Contestant: pipelineRoleCPU(step.program.ID, resp.Steps[0]),
				Interactor: pipelineRoleCPU(step.interactor.ID, resp.Steps[1]),
			}
			stepResult.CPUTimeByRole = roles
			stepResult.CPUTimeNs = sumStepNanoseconds(roles.Contestant.CPUTimeNs, roles.Interactor.CPUTimeNs)
		}
		stepResults = append(stepResults, stepResult)
		var replay *pipelineStepReplay
		if measurement != nil && resp.ExitCode != nil && *resp.ExitCode == 0 && !resp.StdoutTruncated &&
			((step.kind == "batch" && stepResult.Status == model.RunStatusAccepted) ||
				(participantFileOK && transcript.ready() && completedInteractiveExchange(stepResult))) {
			replay = &pipelineStepReplay{request: measurement, inputs: step, transcript: transcript,
				outputs: pipelineOutputDigests(stdout, participantFileOutput)}
		}
		if resp.Status != "OK" && resp.Status != model.RunStatusAccepted {
			if clocks != nil {
				// Only the pipeline final judge can award a score.
				resp.Score = nil
			}
			// A cleanly rejected dialogue still supplies a complete transcript.
			if replay != nil {
				replays[step.id] = *replay
			}
			return aggregateStepResponse(failedStepResponse(resp, step.id), stepResults)
		}
		if interactorOutputErr != nil {
			if interactorOutputPath != "" {
				_ = os.Remove(interactorOutputPath)
			}
			return aggregateStepResponse(model.RunResponse{
				Status:        model.RunStatusRE,
				Reason:        fmt.Sprintf("step %s artifact capture failed: %s", step.id, interactorOutputErr.Error()),
				VerdictSource: "step:" + step.id + ":artifact",
			}, stepResults)
		}

		var artifactBytes int64
		for _, output := range step.outputs {
			var data []byte
			sourceKind := strings.ToLower(strings.TrimSpace(output.Source.Kind))
			switch sourceKind {
			case "participant_stdout":
				data = stdout
			case "participant_file":
				data = participantFileOutput
			case "interactor_output":
				bytes, err := artifacts.putPath(output.ID, interactorOutputPath, output.MaxBytes)
				if err != nil {
					return aggregateStepResponse(model.RunResponse{
						Status:        model.RunStatusRE,
						Reason:        fmt.Sprintf("step %s artifact %s exceeded or could not be stored", step.id, output.ID),
						VerdictSource: "step:" + step.id + ":artifact",
					}, stepResults)
				}
				artifactBytes += bytes
				continue
			}
			if err := artifacts.put(output.ID, data, output.MaxBytes); err != nil {
				return aggregateStepResponse(model.RunResponse{
					Status:        model.RunStatusRE,
					Reason:        fmt.Sprintf("step %s artifact %s exceeded or could not be stored", step.id, output.ID),
					VerdictSource: "step:" + step.id + ":artifact",
				}, stepResults)
			}
			artifactBytes += int64(len(data))
		}
		if replay != nil {
			replays[step.id] = *replay
		}
		stepResults[len(stepResults)-1].HandoffBytes = artifactBytes
		stepStdout[step.id] = append([]byte(nil), stdout...)
	}

	if status := participantTotalLimitStatus(req.Pipeline, stepResults); status != "" {
		return aggregateStepResponse(model.RunResponse{Status: status, VerdictSource: "pipeline:participant_total_limits"}, stepResults)
	}
	actual := stepStdout[plan.finalJudge.actualStepID]
	if strings.EqualFold(strings.TrimSpace(req.Pipeline.FinalJudge.Actual.Type), "artifact") {
		f, err := artifacts.open(req.Pipeline.FinalJudge.Actual.ID)
		if err != nil {
			return aggregateStepResponse(model.RunResponse{Status: model.RunStatusInitFail, VerdictSource: "pipeline:artifact"}, stepResults)
		}
		actual, err = io.ReadAll(f)
		_ = f.Close()
		if err != nil {
			return aggregateStepResponse(model.RunResponse{Status: model.RunStatusInitFail, VerdictSource: "pipeline:artifact"}, stepResults)
		}
	}
	final := s.runPipelineFinalJudge(ctx, req, plan.finalJudge, actual, tuning, clocks)
	return aggregateStepResponse(final, stepResults)
}

// Change public aggregate accounting only for the opt-in two-stage contract.
func applyParticipantTotals(plan *model.PipelineV1, resp *model.RunResponse) {
	if plan.ParticipantTotalLimits == nil || len(resp.Steps) == 0 {
		return
	}
	var cpu, raw uint64
	var mem int64
	rawOK := true
	for _, step := range resp.Steps {
		if step.CPUTimeByRole == nil {
			return
		}
		role := step.CPUTimeByRole.Contestant
		if role.CPUTimeNs == nil || role.MemoryKB == nil || *role.MemoryKB < 0 || *role.CPUTimeNs > ^uint64(0)-cpu {
			return
		}
		cpu += *role.CPUTimeNs
		if role.RawCPUTimeNs == nil || *role.RawCPUTimeNs > ^uint64(0)-raw {
			rawOK = false
		} else {
			raw += *role.RawCPUTimeNs
		}
		if *role.MemoryKB > int64(^uint64(0)>>1)-mem {
			return
		}
		mem += *role.MemoryKB
	}
	resp.CPUTimeNs = cpu
	resp.CPUTimeMs = ceilCPUMilliseconds(cpu)
	resp.MemoryKB = mem
	resp.RawCPUTimeNs = nil
	resp.RawCPUTimeMs = nil
	if rawOK {
		resp.RawCPUTimeNs = &raw
		ms := ceilCPUMilliseconds(raw)
		resp.RawCPUTimeMs = &ms
	}
}
func participantTotalLimitStatus(plan *model.PipelineV1, steps []model.StepResult) string {
	if plan.ParticipantTotalLimits == nil {
		return ""
	}
	var cpuNs uint64
	var memory int64
	for _, step := range steps {
		if step.CPUTimeByRole == nil {
			return model.RunStatusInitFail
		}
		role := step.CPUTimeByRole.Contestant
		if role.CPUTimeNs == nil || role.MemoryKB == nil || *role.MemoryKB < 0 {
			return model.RunStatusInitFail
		}
		if *role.CPUTimeNs > ^uint64(0)-cpuNs {
			return model.RunStatusTLE
		}
		cpuNs += *role.CPUTimeNs
		if *role.MemoryKB > int64(plan.ParticipantTotalLimits.MemoryMB)*1024-memory {
			return model.RunStatusMLE
		}
		memory += *role.MemoryKB
	}
	if cpuNs > uint64(plan.ParticipantTotalLimits.TimeMs)*1000000 {
		return model.RunStatusTLE
	}
	return ""
}
func pipelineRoleCPU(programID string, role model.StepResult) model.PipelineRoleCPU {
	return model.PipelineRoleCPU{ProgramID: programID, Status: role.Status, ExitCode: role.ExitCode,
		CPUTimeMs: role.CPUTimeMs, CPUTimeNs: role.CPUTimeNs, RawCPUTimeNs: role.RawCPUTimeNs, MemoryKB: &role.MemoryKB}
}

func completedInteractiveExchange(step model.StepResult) bool {
	roles := step.CPUTimeByRole
	return roles != nil && roles.Contestant.Status == model.RunStatusAccepted &&
		roles.Contestant.ExitCode != nil && *roles.Contestant.ExitCode == 0 &&
		completedInteractorVerdict(step.Status, step.VerdictSource, roles.Interactor.Status, roles.Interactor.ExitCode)
}

// RedactPipelineResponse applies the public Pipeline V1 diagnostic boundary.
// Callers that expose a pipeline response over another transport should apply
// it defensively even when the underlying runner already enforces the contract.
func RedactPipelineResponse(resp model.RunResponse) model.RunResponse {
	resp.Stdout = ""
	resp.Stderr = ""
	resp.SidecarOutputs = nil
	resp.SidecarErrors = nil
	resp.Reason = pipelinePublicReason(resp.Status, resp.VerdictSource)
	redactStagedClockRows(resp.WorkMeasurements)
	for i := range resp.Steps {
		step := &resp.Steps[i]
		step.Stdout = ""
		step.Stderr = ""
		step.Reason = pipelinePublicReason(step.Status, step.VerdictSource)
	}
	return resp
}

func pipelinePublicReason(status, source string) string {
	switch status {
	case "", "OK", model.RunStatusAccepted:
		return ""
	case model.RunStatusWA:
		return "wrong answer"
	case model.RunStatusTLE:
		return "time limit exceeded"
	case model.RunStatusMLE:
		return "memory limit exceeded"
	case model.RunStatusWLE:
		return "workspace limit exceeded"
	case model.RunStatusInitFail:
		return "pipeline initialization failed"
	case model.RunStatusRE:
		if strings.Contains(source, ":artifact") || source == "pipeline:artifact" {
			return "pipeline artifact processing failed"
		}
		if strings.HasPrefix(source, "final:") {
			return "final judge failed"
		}
		return "runtime error"
	default:
		return "pipeline execution failed"
	}
}

func pipelineBatchRequest(req *model.RunRequest, program model.RunProgram, limits model.Limits, outputs []model.PipelineOutput) *model.RunRequest {
	single := pipelineProgramRequest(req, program, limits)
	for _, output := range outputs {
		switch strings.ToLower(strings.TrimSpace(output.Source.Kind)) {
		case "participant_file":
			single.FileOutputs = []model.OutputFile{{Path: output.Source.Path}}
		case "participant_stdout":
			single.Limits.OutputBytes = max(single.Limits.OutputBytes, int(output.MaxBytes))
		}
	}
	return single
}

func pipelineProgramRequest(req *model.RunRequest, program model.RunProgram, limits model.Limits) *model.RunRequest {
	single := &model.RunRequest{
		Lang:                  program.Lang,
		Binaries:              program.Binaries,
		Limits:                limits,
		CaptureLimits:         req.CaptureLimits,
		ProblemID:             req.ProblemID,
		RuntimeProfile:        req.RuntimeProfile,
		PythonLibraryMode:     req.PythonLibraryMode,
		DisallowedCPUFeatures: slices.Clone(req.DisallowedCPUFeatures),
		EnableNetwork:         program.EnableNetwork,
		EntryPoint:            program.EntryPoint,
	}
	if req.PythonModuleName != "" && runvalidation.IsPythonLanguage(program.Lang) {
		single.PythonModuleName = req.PythonModuleName
		single.PythonModuleTarget = req.PythonModuleTarget
	}
	return single
}

func (s *Service) runPipelineFinalJudge(ctx context.Context, req *model.RunRequest, judge executionPlanFinalJudge, actual []byte, tuning config.RuntimeTuningConfig, clocks *stagedWorkClocks) model.RunResponse {
	if strings.EqualFold(strings.TrimSpace(judge.spec.Kind), "diff") {
		status := model.RunStatusWA
		if compareOutputs(judge.expected, actual) {
			status = model.RunStatusAccepted
		}
		return model.RunResponse{Status: status, VerdictSource: "final:diff"}
	}

	checker := clocks.checkerClocks()
	setupSource := "final:spj"
	if checker != nil {
		setupSource = "final:checker:spj"
	}
	workDir, err := createRunWorkDir()
	if err != nil {
		return model.RunResponse{Status: model.RunStatusInitFail, Reason: "final judge workspace creation failed", VerdictSource: setupSource}
	}
	defer os.RemoveAll(workDir)
	ws, err := prepareWorkspaceDirs(workDir)
	if err != nil {
		return model.RunResponse{Status: model.RunStatusInitFail, Reason: "final judge workspace preparation failed", VerdictSource: setupSource}
	}
	if os.Geteuid() == 0 {
		identity := sandboxIdentity{uid: defaultSandboxUID, gid: defaultSandboxGID}
		if err := hardenWorkspaceRootForIdentity(ws.RootDir, identity); err != nil {
			return model.RunResponse{Status: model.RunStatusInitFail, Reason: "final judge workspace preparation failed", VerdictSource: setupSource}
		}
	}
	judgeReq := &model.RunRequest{
		Stdin:             string(judge.input),
		ExpectedStdout:    string(judge.expected),
		Limits:            judge.stepLimits,
		SPJ:               judge.spec.SPJ,
		PythonLibraryMode: req.PythonLibraryMode,
		RuntimeProfile:    req.RuntimeProfile,
	}
	ok, score, judgeErr := runSPJ(ctx, ws, judgeReq, string(actual), "", nil, tuning, s.cgroupParentDir, s.cpuNormalizer, checker)
	if checker != nil {
		clocks.record("", "checker", "checker", checker.checker)
		if judgeErr != nil {
			source := setupSource
			switch checker.checker.TerminationSource {
			case "durante_work_clock", "durante_work_clock_final", "durante_peer_clock_error":
				source = "final:checker:" + checker.checker.TerminationSource
			}
			return model.RunResponse{Status: model.RunStatusInitFail, Reason: judgeErr.Error(), VerdictSource: source}
		}
	}
	if judgeErr != nil {
		return model.RunResponse{Status: model.RunStatusRE, Reason: judgeErr.Error(), VerdictSource: "final:spj", Score: score}
	}
	status := model.RunStatusWA
	if ok {
		status = model.RunStatusAccepted
	}
	return model.RunResponse{Status: status, VerdictSource: "final:spj", Score: score}
}
