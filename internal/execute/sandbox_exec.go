package execute

import (
	"bufio"
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"log/slog"
	"os"
	"os/exec"
	"path/filepath"
	"strconv"
	"strings"
	"syscall"
	"time"

	"aonohako/internal/config"
	"aonohako/internal/durante"
	"aonohako/internal/isolation/cgroup"
	"aonohako/internal/model"
	"aonohako/internal/profiles"
	"aonohako/internal/pythonpolicy"
	"aonohako/internal/runvalidation"
	"aonohako/internal/sandbox"
	"aonohako/internal/security"
	"aonohako/internal/timing"
	"aonohako/internal/util"
	"aonohako/internal/workspacequota"
)

type execResult struct {
	WorkMeasurement   *durante.Report
	workClockProgress *durante.WorkClockProgress
	targetPID         int
	Status            string
	ExitCode          *int
	Stdout            []byte
	Stderr            []byte
	StdoutTruncated   bool
	StderrTruncated   bool
	MemoryKB          int64
	WallTimeMs        int64
	CPUTimeMs         int64
	CPUTimeNs         uint64
	RawCPUTimeMs      *int64
	RawCPUTimeNs      *uint64
	CPUAccounting     *model.CPUAccounting
	ProcessCPUTimeMs  int64
	Reason            string
	VerdictSource     string
	// The typed stdout/stderr copy error from cmd.Wait, if any. Only interactive
	// verdict reconciliation may discount an expected peer shutdown.
	streamRelayErr error

	workClockReceipt   *durante.WorkClockReceipt
	peerClockUsage     *model.PeerClockUsage
	peerClockRawSource string
}

func cpuTimeAfterBaseline(usageNs, baselineNs uint64, baselineSet bool) (uint64, bool) {
	if !baselineSet || usageNs < baselineNs {
		return 0, false
	}
	return usageNs - baselineNs, true
}

// A poll is only a lower bound: the final wait sample must account for the
// unsampled tail before a no-cgroup execution can be considered successful.
func finalizeWaitCPUTime(result *execResult, usageNs uint64, available bool) {
	finalCPUNs, ok := cpuTimeAfterBaseline(usageNs, result.CPUAccounting.RusageBaselineNs, available)
	if !ok {
		if result.ExitCode != nil && *result.ExitCode != 0 {
			return // Higher-level classification retains the contestant's RE.
		}
		if result.Status == "OK" || result.Status == model.RunStatusAccepted {
			result.Status = model.RunStatusInitFail
			result.Reason = "sandbox final CPU accounting unavailable or below baseline"
			result.VerdictSource = "cpu_accounting"
		}
		return
	}
	result.CPUAccounting.WaitTargetNs = finalCPUNs
	if finalCPUNs > result.CPUTimeNs {
		result.CPUTimeNs = finalCPUNs
		result.CPUAccounting.SelectedSource = "wait_rusage"
	}
}

func normalizeExecResultCPU(result *execResult, normalizer timing.CPUNormalizer) {
	if result == nil || !normalizer.Enabled() {
		return
	}
	rawCPUTimeMs := result.CPUTimeMs
	result.RawCPUTimeMs = &rawCPUTimeMs
	if result.CPUAccounting == nil {
		// Compatibility for synthetic results that carry only legacy ms.
		result.CPUTimeMs = normalizer.NormalizeMillis(rawCPUTimeMs)
		return
	}
	rawCPUTimeNs := result.CPUTimeNs
	result.RawCPUTimeNs = &rawCPUTimeNs
	result.CPUTimeNs = normalizer.NormalizeNanoseconds(rawCPUTimeNs)
	result.CPUTimeMs = ceilCPUMilliseconds(result.CPUTimeNs)
}

func ceilCPUMilliseconds(ns uint64) int64 {
	ms := ns / uint64(time.Millisecond)
	if ns%uint64(time.Millisecond) != 0 {
		ms++
	}
	return int64(ms)
}

type sandboxStreamConfig struct {
	workMeasurement           *durante.Session
	stdin                     io.Reader
	stdinMaxBytes             int64
	liveStdin                 bool
	stdinFile                 *os.File
	stdout                    io.Writer
	stdoutFile                *os.File
	onStdoutDone              func()
	stderr                    io.Writer
	onStderrDone              func()
	identity                  sandboxIdentity
	extraFiles                []*os.File
	closeExtraFilesAfterStart bool
	onTargetReady             func()
	onTargetStarted           func()
	startWallTimer            func() bool
	targetRelease             <-chan struct{}
	communicationRestricted   bool
	finalCgroupStats          *cgroup.Stats
	cpuNormalizer             timing.CPUNormalizer
}

type sandboxIdentity struct {
	uid uint32
	gid uint32
}

func sandboxSupplementaryGroups(identity sandboxIdentity, runLang string, mode pythonpolicy.LibraryMode) []uint32 {
	groups := []uint32{identity.gid}
	normalizedLang := profiles.NormalizeRunLang(runLang)
	if (normalizedLang == "python" || normalizedLang == "pypy") &&
		pythonpolicy.EffectiveLibraryMode(mode) == pythonpolicy.LibraryModeInstalled {
		groups = append(groups, pythonpolicy.ExternalLibraryGID)
	}
	return groups
}

const (
	defaultSandboxUID          uint32 = 65532
	defaultSandboxGID          uint32 = 65532
	interactiveJudgeSandboxUID uint32 = security.CommunicationManagerUID
	interactiveJudgeSandboxGID uint32 = security.CommunicationManagerGID
)

type sandboxPreparedStdin struct {
	file *os.File
	// Shared frozen inputs live outside the scanned workspace, but still
	// consume this run's workspace quota just as materialized stdin does.
	outsideWorkspaceBytes int64
}

func (s *sandboxPreparedStdin) Read(p []byte) (int, error) {
	if s == nil || s.file == nil {
		return 0, io.EOF
	}
	return s.file.Read(p)
}

func (s *sandboxPreparedStdin) Close() error {
	return s.file.Close()
}

type teeCaptureWriter struct {
	capture *cappedBuffer
	forward io.Writer
}

func hardenWorkspaceRootForIdentity(rootDir string, identity sandboxIdentity) error {
	if err := os.Chown(rootDir, os.Geteuid(), int(identity.gid)); err != nil {
		return fmt.Errorf("workspace chown failed: %w", err)
	}
	if err := os.Chmod(rootDir, 0o710); err != nil {
		return fmt.Errorf("workspace chmod failed: %w", err)
	}
	return nil
}

func hardenWorkspaceForIdentity(ws Workspace, runtimeBase string, identity sandboxIdentity) error {
	if err := hardenWorkspaceRootForIdentity(ws.RootDir, identity); err != nil {
		return err
	}
	for _, dir := range security.WorkspaceScopedDirs(ws.RootDir) {
		if err := os.Chown(dir, int(identity.uid), int(identity.gid)); err != nil {
			return fmt.Errorf("workspace chown failed: %w", err)
		}
	}
	if err := os.Chmod(ws.BoxDir, 0o777|os.ModeSticky); err != nil {
		return fmt.Errorf("workspace chmod failed: %w", err)
	}
	if runtimeBase == "aonohako-gleam-run" {
		if err := filepath.WalkDir(ws.BoxDir, func(path string, entry os.DirEntry, walkErr error) error {
			if walkErr != nil {
				return walkErr
			}
			if entry.Type()&os.ModeSymlink != 0 {
				return fmt.Errorf("workspace path contains a symlink: %s", path)
			}
			return os.Chown(path, int(identity.uid), int(identity.gid))
		}); err != nil {
			return fmt.Errorf("workspace chown failed: %w", err)
		}
	}
	for _, dir := range security.WorkspaceScopedDirs(ws.RootDir) {
		if err := os.Chmod(dir, 0o700); err != nil {
			return fmt.Errorf("workspace chmod failed: %w", err)
		}
	}
	return nil
}

func (w teeCaptureWriter) Write(p []byte) (int, error) {
	if w.capture != nil {
		if _, err := w.capture.Write(p); err != nil {
			return 0, err
		}
	}
	if w.forward != nil {
		n, err := w.forward.Write(p)
		if err != nil {
			return n, err
		}
		if n != len(p) {
			return n, io.ErrShortWrite
		}
	}
	return len(p), nil
}

func runCommandWithSandbox(parent context.Context, ws Workspace, command []string, req *model.RunRequest, stdinReader io.Reader, stdinMaxBytes int64, hooks Hooks, outputLimitBytes int, tuning config.RuntimeTuningConfig, cgroupParentDir string, cpuNormalizer timing.CPUNormalizer, meters ...*durante.Session) execResult {
	ctx, startTimer, cancel := sandboxRequestContext(parent, req, cpuNormalizer)
	defer cancel()
	var meter *durante.Session
	if len(meters) > 0 {
		meter = meters[0]
	}
	streams := sandboxStreamConfig{stdin: stdinReader, stdinMaxBytes: stdinMaxBytes,
		startWallTimer: startTimer, cpuNormalizer: cpuNormalizer, workMeasurement: meter}
	return runCommandWithSandboxStreams(ctx, cancel, ws, command, req, streams, hooks, outputLimitBytes, tuning, cgroupParentDir)
}

func sandboxRequestContext(parent context.Context, req *model.RunRequest, normalizer timing.CPUNormalizer) (context.Context, func() bool, context.CancelFunc) {
	wall := time.Duration(executionWallTimeMs(req.Limits, false, normalizer.WallLimitMillis)) * time.Millisecond
	return sandboxExecutionContext(parent, max(stdinURLDownloadTimeout, wall), wall)
}

// Both ordinary and live replay contestants use the same instrumentation and
// CPU-feature lifecycle after the sandbox has stopped.
func runCommandWithSandboxStreams(ctx context.Context, cancel context.CancelFunc, ws Workspace, command []string, req *model.RunRequest, streams sandboxStreamConfig, hooks Hooks, outputLimitBytes int, tuning config.RuntimeTuningConfig, cgroupParentDir string) execResult {
	result := executeSandboxCommandWithStreams(ctx, ws, command, req, streams, hooks, outputLimitBytes, tuning, cgroupParentDir)
	if result.VerdictSource == "durante_work_clock_cleanup" {
		// The lifecycle collector requires a stopped tree.
		cancel()
		return result
	}

	meter := streams.workMeasurement
	if meter != nil {
		if len(req.DisallowedCPUFeatures) == 0 {
			result = collectCompletedSandboxWorkMeasurement(ctx, cancel, result, meter.Collect)
		} else {
			// Stop the completed target's budget before bounded report parsing
			// and installation hashing. Policy-only runs publish no work totals.
			interrupted := ctx.Err() != nil
			cancel()
			report := collectCPUFeatureResult(req.DisallowedCPUFeatures, &result, meter)
			if req.WorkMeasurement {
				result.WorkMeasurement = report
				discardIncompleteWorkMeasurement(interrupted, &result)
			}
		}
	}
	return result
}

// Ordinary runs have separate initialization and target-execution budgets. The
// same context owns the helper throughout, so parent cancellation is never
// detached. A startup timer that has already fired cannot be revived at release.
func sandboxExecutionContext(parent context.Context, startup, execution time.Duration) (context.Context, func() bool, context.CancelFunc) {
	ctx, cancel := context.WithCancelCause(parent)
	timer := time.AfterFunc(startup, func() { cancel(context.DeadlineExceeded) })
	start := func() bool {
		if !timer.Stop() {
			cancel(context.DeadlineExceeded)
			return false
		}
		if ctx.Err() != nil {
			return false
		}
		timer.Reset(execution)
		return true
	}
	return ctx, start, func() {
		timer.Stop()
		cancel(context.Canceled)
	}
}

// The helper may stop reading before a large request fits in its pipe. Closing
// the write end interrupts that write; join it before the caller kills/reaps
// the helper so no request goroutine outlives sandbox initialization.
func writeSandboxRequest(ctx context.Context, writer *os.File, request []byte) error {
	if ctx.Err() != nil {
		_ = writer.Close()
		return context.Cause(ctx)
	}
	done := make(chan error, 1)
	go func() {
		n, err := writer.Write(request)
		if err == nil && n != len(request) {
			err = io.ErrShortWrite
		}
		if closeErr := writer.Close(); err == nil {
			err = closeErr
		}
		done <- err
	}()
	select {
	case err := <-done:
		return err
	case <-ctx.Done():
		_ = writer.Close()
		<-done
		return context.Cause(ctx)
	}
}

func executeSandboxCommand(ctx context.Context, ws Workspace, command []string, req *model.RunRequest, stdinReader io.Reader, hooks Hooks, outputLimitBytes int, tuning config.RuntimeTuningConfig, cgroupParentDir string) execResult {
	return executeSandboxCommandWithStdinLimit(ctx, ws, command, req, stdinReader, 0, hooks, outputLimitBytes, tuning, cgroupParentDir)
}

func executeSandboxCommandWithStdinLimit(ctx context.Context, ws Workspace, command []string, req *model.RunRequest, stdinReader io.Reader, stdinMaxBytes int64, hooks Hooks, outputLimitBytes int, tuning config.RuntimeTuningConfig, cgroupParentDir string) execResult {
	return executeSandboxCommandWithStreams(ctx, ws, command, req, sandboxStreamConfig{stdin: stdinReader, stdinMaxBytes: stdinMaxBytes}, hooks, outputLimitBytes, tuning, cgroupParentDir)
}

func executeSandboxCommandWithStreams(ctx context.Context, ws Workspace, command []string, req *model.RunRequest, streams sandboxStreamConfig, hooks Hooks, outputLimitBytes int, tuning config.RuntimeTuningConfig, cgroupParentDir string) (finished execResult) {
	if len(command) == 0 {
		return execResult{Status: model.RunStatusInitFail, Reason: "sandbox command is empty"}
	}
	if len(req.DisallowedCPUFeatures) > 0 && streams.workMeasurement == nil {
		return execResult{
			Status:        model.RunStatusInitFail,
			Reason:        "CPU feature enforcement requires a prepared Durante session",
			VerdictSource: "cpu_feature_policy",
		}
	}
	tuning = tuning.WithSafeDefaults()
	if os.Geteuid() != 0 {
		return execResult{Status: model.RunStatusInitFail, Reason: "sandbox requires root"}
	}
	if streams.communicationRestricted {
		restricted := *req
		restricted.EnableNetwork = false
		req = &restricted
	}
	cpuNormalizer := streams.cpuNormalizer
	cpuTimeLimitNs := cpuNormalizer.RawLimitNanoseconds(max(1, req.Limits.TimeMs))
	// RLIMIT_CPU takes whole seconds; round its raw-ms input up, not down.
	helperCPUTimeLimitMs := int(ceilCPUMilliseconds(cpuTimeLimitNs))
	memoryLimitKB := int64(0)
	if req.Limits.MemoryMB > 0 {
		memoryLimitKB = int64(req.Limits.MemoryMB) * 1024
	}
	if cgroupParentDir != "" && memoryLimitKB <= 0 {
		return execResult{Status: model.RunStatusInitFail, Reason: "cgroup execution requires a positive memory limit"}
	}
	identity := streams.identity
	if identity.uid == 0 || identity.gid == 0 {
		identity = sandboxIdentity{uid: defaultSandboxUID, gid: defaultSandboxGID}
	}
	workspaceLimitBytes := req.Limits.WorkspaceBytes
	if workspaceLimitBytes <= 0 {
		workspaceLimitBytes = defaultWorkspaceBytes
	}
	if workspaceLimitBytes > hardMaxWorkspaceBytes {
		workspaceLimitBytes = hardMaxWorkspaceBytes
	}
	workspaceAvailableBytes := workspaceLimitBytes
	if prepared, ok := streams.stdin.(*sandboxPreparedStdin); ok && prepared.file != nil {
		workspaceAvailableBytes -= prepared.outsideWorkspaceBytes
	}
	innerEnv := sandboxBaseEnvironment(ws, req, tuning.NativeCPUProfile)
	imgPath := firstImagePath(req.SidecarOutputs)

	runLang := profiles.NormalizeRunLang(req.Lang)
	isC3 := runLang == "c3"
	isGoBinary := runLang == "go-binary"
	isMojoBinary := runLang == "mojo-binary"
	isPonyBinary := runLang == "pony-binary"
	isShellRunLang := runLang == "bash" || runLang == "posix-sh" || runLang == "zsh" || runLang == "fish"
	allowUnixSockets := false
	switch runLang {
	case "bash":
		innerEnv = append(innerEnv, "BASH_ENV=/dev/null", "ENV=/dev/null")
	case "posix-sh":
		innerEnv = append(innerEnv, "ENV=/dev/null")
	case "zsh":
		innerEnv = append(innerEnv, "ZDOTDIR=/var/empty")
	case "fish":
		innerEnv = append(innerEnv, "XDG_CONFIG_HOME=/var/empty/.config", "XDG_DATA_HOME=/var/empty/.local/share")
	case "powershell":
		for i := range innerEnv {
			if strings.HasPrefix(innerEnv[i], "HOME=") {
				innerEnv[i] = "HOME=/var/empty"
				break
			}
		}
		innerEnv = append(innerEnv,
			"XDG_CONFIG_HOME=/var/empty/.config",
			"XDG_DATA_HOME=/var/empty/.local/share",
			"PSModulePath=/opt/microsoft/powershell/7/Modules",
			"POWERSHELL_TELEMETRY_OPTOUT=1",
			"POWERSHELL_UPDATECHECK=Off",
			"TERM=dumb",
			"NO_COLOR=1",
		)
	case "ocaml":
		innerEnv = append(innerEnv, "OCAMLRUNPARAM="+ocamlRunParam)
	case "elixir":
		innerEnv = append(innerEnv, "ERL_AFLAGS="+erlangAFlags(tuning))
		allowUnixSockets = true
	case "erlang", "gleam", "wasm", "assemblyscript":
		allowUnixSockets = true
	case "uhmlang":
		innerEnv = append(innerEnv, fmt.Sprintf("GOMEMLIMIT=%dMiB", goMemoryLimitMB(req.Limits.MemoryMB, tuning)), fmt.Sprintf("GOGC=%d", tuning.GoGOGC))
	case "deno":
		innerEnv = append(innerEnv,
			"DENO_DIR="+filepath.Join(ws.RootDir, ".cache", "deno"),
			"DENO_NO_PROMPT=1",
			"DENO_NO_UPDATE_CHECK=1",
		)
		allowUnixSockets = true
	case "bun":
		innerEnv = append(innerEnv, "BUN_RUNTIME_TRANSPILER_CACHE_PATH=0", "BUN_OPTIONS=")
	}

	finalCommand := append([]string(nil), command...)
	if !filepath.IsAbs(finalCommand[0]) {
		path, err := util.ResolveCommandPath(finalCommand[0], innerEnv)
		if err != nil {
			return execResult{Status: model.RunStatusInitFail, Reason: "resolve command failed: " + err.Error()}
		}
		finalCommand[0] = path
	}
	if filepath.Base(finalCommand[0]) == "env" {
		for i := 1; i < len(finalCommand); i++ {
			if strings.Contains(finalCommand[i], "=") {
				continue
			}
			if filepath.IsAbs(finalCommand[i]) {
				break
			}
			path, err := util.ResolveCommandPath(finalCommand[i], innerEnv)
			if err != nil {
				return execResult{Status: model.RunStatusInitFail, Reason: "resolve env command failed: " + err.Error()}
			}
			finalCommand[i] = path
			break
		}
	}
	runtimeBase := sandboxCommandBase(finalCommand, ws.RootDir)
	if err := prepareCPUFeatureExecution(ws, finalCommand, req.DisallowedCPUFeatures, streams.workMeasurement); err != nil {
		return execResult{Status: model.RunStatusInitFail, Reason: err.Error(), VerdictSource: "cpu_feature_policy"}
	}
	if streams.communicationRestricted {
		// Communication-v1 accepts native binaries only. Never let a submitted
		// basename select a managed-runtime exception or shared runtime state.
		runLang = "binary"
		isC3 = false
		isGoBinary = false
		isMojoBinary = false
		isPonyBinary = false
		isShellRunLang = false
		runtimeBase = communicationSandboxRuntimeBase
	}
	if isJVMRunLang(runLang) && !isTrustedJVMRuntime(runLang, runtimeBase) {
		return execResult{
			Status: model.RunStatusInitFail,
			Reason: "JVM runtime executable is outside trusted system roots",
		}
	}
	isDotnet := runtimeBase == "dotnet"
	isPowerShell := runLang == "powershell" && runtimeBase == "pwsh"
	isFactor := runLang == "factor" && runtimeBase == "factor"
	isTLA := runtimeBase == "aonohako-tla-run"
	allowMemfdCreate := isDotnet || isTLA || runtimeBase == "wasmtime"
	trustedShellRuntime := false
	switch os.Getenv("AONOHAKO_IMAGE_NAME") {
	case "type-x", "ci-bash", "ci-posix-sh", "ci-zsh", "ci-fish":
		trustedShellRuntime = runLang == "bash" && runtimeBase == "bash" ||
			runLang == "posix-sh" && runtimeBase == "dash" ||
			runLang == "zsh" && runtimeBase == "zsh" ||
			runLang == "fish" && runtimeBase == "fish"
	}
	if isShellRunLang && !trustedShellRuntime {
		return execResult{
			Status: model.RunStatusInitFail,
			Reason: "shell runtime is outside the dedicated trusted image",
		}
	}
	threadLimit := sandboxThreadLimit
	if trustedShellRuntime {
		threadLimit = shellSandboxThreadLimit
	}
	allowProcesses := false
	allowFIFOs := false
	switch runtimeBase {
	case "aonohako-duckdb-run", "aonohako-gdl-run", "aonohako-gleam-run", "aonohako-tla-run", "aonohako-vhdl-run", "aonohako-why3-prove", "ghdl", "vvp":
		allowProcesses = true
	case "bash", "dash", "zsh", "fish":
		allowProcesses = trustedShellRuntime
	case "octave-cli":
		// Headless gnuplot needs child processes and FIFOs for capability queries.
		// Ordinary Octave keeps both denied; sockets remain denied by default.
		allowProcesses = runLang == "octave" && octaveImageCaptureEnabled(req)
		allowFIFOs = allowProcesses
	}
	if isDotnet || isPowerShell {
		if heapLimit := dotnetGCHeapHardLimitHex(req.Limits.MemoryMB, tuning); heapLimit != "" {
			innerEnv = append(innerEnv, "DOTNET_GCHeapHardLimit="+heapLimit)
		}
	}
	if streams.communicationRestricted {
		allowUnixSockets = false
		allowMemfdCreate = false
		allowProcesses = false
		allowFIFOs = false
	}
	runtimeState, err := security.AcquireRuntimeState(ws.RootDir, runtimeBase, int(identity.uid), int(identity.gid))
	if err != nil {
		return execResult{Status: model.RunStatusInitFail, Reason: "runtime state preparation failed: " + err.Error()}
	}
	defer func() {
		if releaseErr := runtimeState.Release(); releaseErr != nil {
			slog.Error("execute runtime state cleanup failed", "command", runtimeBase, "err", releaseErr)
		}
	}()
	// CoreCLR reserves a very large memfd-backed double-mapped region during
	// startup, so finite RLIMIT_AS values can fail before user code. Go binaries
	// likewise make large, ASLR-sensitive virtual reservations before main.
	// Pony binaries reserve a large MAP_NORESERVE arena before user code, so they
	// need the same virtual-address treatment without weakening physical limits.
	// Physical memory remains bounded by cgroup memory.max and the RSS watchdog.
	// The shared dotnet host also needs a high finite RLIMIT_FSIZE floor to start reliably.
	disableAddressSpaceLimit := isDotnet || isPowerShell || isC3 || isGoBinary || isMojoBinary || isPonyBinary || isTrustedJVMRuntime(runLang, runtimeBase) || runtimeBase == "java" || runtimeBase == "aonohako-tla-run"
	addressSpaceLimit := addressSpaceLimitBytes(runtimeBase, req.Limits.MemoryMB)
	if streams.communicationRestricted {
		// Native C++ communication targets do not need the broad managed-runtime
		// virtual-address allowance. Keep burst allocation close to the declared
		// RSS limit while leaving room for the loader and shared libraries.
		addressSpaceLimit = uint64(max(64, req.Limits.MemoryMB+64)) * 1024 * 1024
	}
	addressSpaceLimitKB := int64(addressSpaceLimit / 1024)
	openFileLimit := security.OpenFileLimitForCommand(runtimeBase)
	// A communication manager may open every /proc/self/fd/<n> argument as its
	// own stream while the inherited descriptors remain open. Leave additional
	// room for test data, the result stream, and runtime-library files.
	if required := 6 + len(streams.extraFiles)*2 + 32; openFileLimit < required {
		openFileLimit = required
	}

	if os.Geteuid() == 0 {
		if err := hardenWorkspaceForIdentity(ws, runtimeBase, identity); err != nil {
			return execResult{Status: model.RunStatusInitFail, Reason: err.Error()}
		}
	}

	// Select every sandbox permission and resource limit from the original
	// runtime before wrapping it. Instrumentation grants no extra capability.
	var clock *durante.WorkClock
	var clockPath string
	if req.WorkMeasurementClock != nil {
		if streams.workMeasurement == nil {
			return execResult{Status: model.RunStatusInitFail, Reason: "work clock requires a Durante session"}
		}
		clock, err = durante.OpenWorkClock(ws.RootDir, int(identity.gid))
		if err != nil {
			return execResult{Status: model.RunStatusInitFail, Reason: "prepare Durante work clock: " + err.Error()}
		}
		defer clock.Close()
		// Registered before cgroup cleanup, so the final publication is read
		// only after both the target and its owned execution scope have stopped.
		defer func() {
			if finished.targetPID <= 0 || finished.VerdictSource == "durante_work_clock_cleanup" {
				return
			}
			if !workClockGroupStopped(finished.targetPID) {
				rejectWorkClockCleanup(&finished)
				return
			}
			finished.workClockProgress = clock.Snapshot()
		}()
		clockPath = clock.Path()
	}
	if streams.workMeasurement != nil {
		var err error
		finalCommand, innerEnv, err = streams.workMeasurement.Runtime(runLang, finalCommand, innerEnv)
		if err != nil {
			return execResult{Status: model.RunStatusInitFail, Reason: "durante runtime options: " + err.Error()}
		}
		finalCommand = streams.workMeasurement.WrapWithWorkClock(finalCommand, clockPath, req.WorkMeasurementClock)
	}
	standardProfile := tuning.NativeCPUProfile == config.NativeCPUProfileStandardV1
	helperReq := sandbox.ExecRequest{
		Command:                  finalCommand,
		Dir:                      ws.BoxDir,
		Env:                      innerEnv,
		Limits:                   req.Limits,
		CPUTimeLimitMs:           helperCPUTimeLimitMs,
		ReportRusageComponents:   standardProfile,
		ThreadLimit:              threadLimit,
		OpenFileLimit:            openFileLimit,
		StackLimitBytes:          security.StackLimitForCommand(runtimeBase),
		AddressSpaceLimitBytes:   addressSpaceLimit,
		FileSizeLimitBytes:       security.FileSizeLimitForCommand(runtimeBase, workspaceLimitBytes),
		EnableNetwork:            req.EnableNetwork,
		AllowUnixSockets:         allowUnixSockets,
		AllowUnixSocketMessages:  false,
		AllowProcesses:           allowProcesses,
		AllowFIFOs:               allowFIFOs,
		DenyThreads:              streams.communicationRestricted,
		AllowPositiveKillProbe:   trustedShellRuntime && runLang == "zsh",
		AllowThreadSignals:       isFactor,
		AllowMemfdCreate:         allowMemfdCreate,
		AllowNumaPolicy:          isDotnet || isTLA,
		AllowChmod:               !streams.communicationRestricted && (isTLA || runtimeBase == "aonohako-gleam-run"),
		DisableAddressSpaceLimit: disableAddressSpaceLimit,
		DisableFileSizeLimit:     false,
	}
	for i := range streams.extraFiles {
		helperReq.PreserveFDs = append(helperReq.PreserveFDs, 6+i)
	}
	rawReq, err := json.Marshal(helperReq)
	if err != nil {
		return execResult{Status: model.RunStatusInitFail, Reason: "sandbox request failed: " + err.Error()}
	}

	requestRead, requestWrite, err := os.Pipe()
	if err != nil {
		return execResult{Status: model.RunStatusInitFail, Reason: "sandbox request pipe failed: " + err.Error()}
	}
	defer requestRead.Close()
	defer requestWrite.Close()

	targetReadyRead, targetReadyWrite, err := os.Pipe()
	if err != nil {
		return execResult{Status: model.RunStatusInitFail, Reason: "sandbox target ready pipe failed: " + err.Error()}
	}
	defer targetReadyRead.Close()
	defer targetReadyWrite.Close()
	targetReleaseRead, targetReleaseWrite, err := os.Pipe()
	if err != nil {
		return execResult{Status: model.RunStatusInitFail, Reason: "sandbox target release pipe failed: " + err.Error()}
	}
	defer targetReleaseRead.Close()
	defer targetReleaseWrite.Close()

	helperPath, err := os.Executable()
	if err != nil {
		return execResult{Status: model.RunStatusInitFail, Reason: "resolve helper failed: " + err.Error()}
	}

	cmd := exec.CommandContext(ctx, helperPath)
	// This supervisor owns process-group cancellation and its verdict source.
	// CommandContext still checks cancellation before Start, but its default
	// watcher would race our kill/wait paths and lose the shutdown reason.
	cmd.Cancel = nil
	cmd.Dir = ws.BoxDir
	var stdinLiveReader io.Reader
	var stdinLiveWrite *os.File
	var stdinCopyDone chan struct{}
	var stdinCopyErr chan error
	if streams.stdinFile != nil {
		// A real fd avoids os/exec's stdin copy goroutine.
		cmd.Stdin = streams.stdinFile
	} else if streams.liveStdin {
		stdinLiveReader = streams.stdin
		if stdinLiveReader == nil {
			stdinLiveReader = strings.NewReader("")
		}
		stdinRead, stdinWrite, err := os.Pipe()
		if err != nil {
			return execResult{Status: model.RunStatusInitFail, Reason: "stdin pipe failed: " + err.Error()}
		}
		stdinLiveWrite = stdinWrite
		stdinCopyDone = make(chan struct{})
		stdinCopyErr = make(chan error, 1)
		defer func() {
			_ = stdinRead.Close()
			_ = stdinWrite.Close()
			if closer, ok := stdinLiveReader.(io.Closer); ok {
				_ = closer.Close()
			}
			select {
			case <-stdinCopyDone:
			case <-time.After(100 * time.Millisecond):
			}
		}()
		cmd.Stdin = stdinRead
	} else {
		stdinReader := streams.stdin
		if stdinReader == nil {
			stdinReader = strings.NewReader(req.Stdin)
		}
		if prepared, ok := stdinReader.(*sandboxPreparedStdin); ok && prepared.file != nil {
			if _, err := prepared.file.Seek(0, io.SeekStart); err != nil {
				return execResult{Status: model.RunStatusInitFail, Reason: "stdin materialization failed: " + err.Error()}
			}
			cmd.Stdin = prepared.file
		} else {
			stdinMaxBytes := streams.stdinMaxBytes
			if stdinMaxBytes <= 0 {
				stdinMaxBytes = runvalidation.MaxTextFieldBytes
			}
			stdinTemp, err := os.CreateTemp(filepath.Join(ws.RootDir, ".tmp"), "stdin-*")
			if err != nil {
				return execResult{Status: model.RunStatusInitFail, Reason: "stdin materialization failed: " + err.Error()}
			}
			defer func() {
				_ = stdinTemp.Close()
				_ = os.Remove(stdinTemp.Name())
			}()
			written, err := io.Copy(stdinTemp, io.LimitReader(stdinReader, stdinMaxBytes+1))
			if err != nil {
				return execResult{Status: model.RunStatusInitFail, Reason: "stdin materialization failed: " + err.Error()}
			}
			if written > stdinMaxBytes {
				return execResult{Status: model.RunStatusInitFail, Reason: "stdin too large"}
			}
			if err := stdinTemp.Chown(int(identity.uid), int(identity.gid)); err != nil {
				return execResult{Status: model.RunStatusInitFail, Reason: "stdin materialization failed: " + err.Error()}
			}
			if err := stdinTemp.Chmod(0o400); err != nil {
				return execResult{Status: model.RunStatusInitFail, Reason: "stdin materialization failed: " + err.Error()}
			}
			// chmod does not revoke write access from the existing descriptor.
			// Reopen after materialization so the target receives only read access.
			if err := stdinTemp.Close(); err != nil {
				return execResult{Status: model.RunStatusInitFail, Reason: "stdin materialization failed: " + err.Error()}
			}
			readonlyStdin, err := os.Open(stdinTemp.Name())
			if err != nil {
				return execResult{Status: model.RunStatusInitFail, Reason: "stdin materialization failed: " + err.Error()}
			}
			defer readonlyStdin.Close()
			cmd.Stdin = readonlyStdin
		}
	}
	if runLang == "wren" && runtimeBase == "wren_cli" {
		if file, ok := cmd.Stdin.(*os.File); ok {
			info, err := file.Stat()
			if err != nil {
				return execResult{Status: model.RunStatusInitFail, Reason: "inspect Wren stdin failed: " + err.Error()}
			}
			if info.Mode().IsRegular() {
				// Wren CLI's libuv reader handles pipes and TTYs, not regular files.
				// Preserve the bounded, immutable input while os/exec feeds a pipe.
				cmd.Stdin = struct{ io.Reader }{file}
			}
		}
	}
	cmd.SysProcAttr = &syscall.SysProcAttr{
		Setpgid:   true,
		Pdeathsig: syscall.SIGKILL,
	}
	clockRootFD := -1
	if clock != nil {
		cmd.SysProcAttr.PidFD = &clockRootFD
	}
	if os.Geteuid() == 0 {
		cmd.SysProcAttr.Credential = &syscall.Credential{
			Uid:    identity.uid,
			Gid:    identity.gid,
			Groups: sandboxSupplementaryGroups(identity, runLang, req.PythonLibraryMode),
		}
	}
	cmd.ExtraFiles = append([]*os.File{requestRead, targetReadyWrite, targetReleaseRead}, streams.extraFiles...)
	cmd.Env = append(
		util.BaseEnv(),
		sandbox.HelperModeEnv+"="+sandbox.HelperModeExec,
		sandbox.RequestFDEnv+"=3",
		sandbox.TargetReadyFDEnv+"=4",
		sandbox.TargetReleaseFDEnv+"=5",
	)

	stdoutBuf := cappedBuffer{limit: outputLimitBytes}
	stderrBuf := cappedBuffer{limit: outputLimitBytes}
	stdoutWriter := interface{ Write([]byte) (int, error) }(&stdoutBuf)
	if streams.stdout != nil {
		stdoutWriter = teeCaptureWriter{capture: &stdoutBuf, forward: streams.stdout}
	}
	stderrWriter := interface{ Write([]byte) (int, error) }(&stderrBuf)
	if streams.stderr != nil {
		stderrWriter = teeCaptureWriter{capture: &stderrBuf, forward: streams.stderr}
	}
	cmd.Stdout = stdoutWriter
	if streams.stdoutFile != nil {
		cmd.Stdout = streams.stdoutFile
	}
	cmd.Stderr = stderrWriter
	sandbox.TrimParentMemoryBeforeSandbox()
	if err := cmd.Start(); err != nil {
		return execResult{Status: model.RunStatusInitFail, Reason: "start failed: " + err.Error()}
	}
	if clock != nil {
		if clockRootFD < 0 {
			_ = cmd.Process.Kill()
			_ = cmd.Wait()
			return execResult{Status: model.RunStatusInitFail, Reason: "work clock requires a kernel pidfd for its target"}
		}
		defer syscall.Close(clockRootFD)
	}
	if streams.stdinFile != nil {
		// Child owns its copy. Holding this read end would suppress EPIPE
		// after the receiving peer exits.
		_ = streams.stdinFile.Close()
	}
	if streams.stdoutFile != nil {
		// The replay peer reads the target pipe directly and needs its EOF.
		_ = streams.stdoutFile.Close()
	}
	if streams.closeExtraFilesAfterStart {
		for _, file := range streams.extraFiles {
			if file != nil {
				_ = file.Close()
			}
		}
	}
	_ = targetReadyWrite.Close()
	_ = targetReleaseRead.Close()
	if streams.liveStdin {
		_ = cmd.Stdin.(*os.File).Close()
		go func() {
			defer close(stdinCopyDone)
			_, copyErr := ioCopy(stdinLiveWrite, stdinLiveReader)
			if closeErr := stdinLiveWrite.Close(); copyErr == nil {
				copyErr = closeErr
			}
			stdinCopyErr <- copyErr
		}()
	}
	var runGroup cgroup.Group
	cgroupCPUBaselineMicros := int64(0)
	var cgroupLimitBaseline cgroup.Stats
	cgroupLimitBaselineSet := false
	cpuBaselineNs := uint64(0)
	cpuBaselineSet := false
	if cgroupParentDir != "" {
		if err := cgroup.EnableControllers(cgroupParentDir, []string{"cpu", "memory", "pids"}); err != nil {
			_ = syscall.Kill(-cmd.Process.Pid, syscall.SIGKILL)
			_ = cmd.Wait()
			return execResult{Status: model.RunStatusInitFail, Reason: "cgroup controller setup failed: " + err.Error()}
		}
		pidsMax := threadLimit + 16
		group, err := cgroup.CreateRunGroup(cgroupParentDir, cgroup.RunName("execute"), cgroup.Limits{
			MemoryMaxBytes:  memoryLimitKB * 1024,
			PidsMax:         pidsMax,
			CPUQuotaMicros:  cgroup.SingleCPUQuotaMicros,
			CPUPeriodMicros: cgroup.DefaultCPUPeriodMicros,
		})
		if err != nil {
			_ = syscall.Kill(-cmd.Process.Pid, syscall.SIGKILL)
			_ = cmd.Wait()
			return execResult{Status: model.RunStatusInitFail, Reason: "cgroup create failed: " + err.Error()}
		}
		runGroup = group
		if err := runGroup.AddProc(cmd.Process.Pid); err != nil {
			_ = syscall.Kill(-cmd.Process.Pid, syscall.SIGKILL)
			_ = cmd.Wait()
			cleanupSandboxCgroup("execute", runGroup)
			return execResult{Status: model.RunStatusInitFail, Reason: "cgroup add process failed: " + err.Error()}
		}
		if stats, err := cgroup.ReadStats(runGroup.Path); err == nil {
			cgroupCPUBaselineMicros = stats.CPUUsageMicros
			cgroupLimitBaseline = stats
			cgroupLimitBaselineSet = true
		}
		defer func() {
			if err := cleanupSandboxCgroup("execute", runGroup); err != nil && clock != nil {
				rejectWorkClockCleanup(&finished)
			}
		}()
	}
	_ = os.WriteFile(fmt.Sprintf("/proc/%d/oom_score_adj", cmd.Process.Pid), []byte("1000\n"), 0o644)
	_ = requestRead.Close()
	if err := writeSandboxRequest(ctx, requestWrite, rawReq); err != nil {
		_ = syscall.Kill(-cmd.Process.Pid, syscall.SIGKILL)
		_ = cmd.Wait()
		return execResult{Status: model.RunStatusInitFail, Reason: "sandbox request write failed: " + err.Error()}
	}

	waitCh := make(chan error, 1)
	go func() {
		waitCh <- cmd.Wait()
	}()
	readyCh := make(chan error, 1)
	var ready sandbox.TargetReady
	go func() {
		var readErr error
		ready, readErr = sandbox.ReadTargetReady(targetReadyRead, standardProfile)
		readyCh <- readErr
	}()
	select {
	case err := <-readyCh:
		if err != nil {
			_ = syscall.Kill(-cmd.Process.Pid, syscall.SIGKILL)
			<-waitCh
			return execResult{
				Status: model.RunStatusInitFail,
				Reason: "sandbox target synchronization failed: " + err.Error(),
				Stderr: stderrBuf.Bytes(),
			}
		}
	case waitErr := <-waitCh:
		reason := "sandbox helper exited before target synchronization"
		if waitErr != nil {
			reason += ": " + waitErr.Error()
		}
		return execResult{
			Status: model.RunStatusInitFail,
			Reason: reason,
			Stderr: stderrBuf.Bytes(),
		}
	case <-ctx.Done():
		_ = syscall.Kill(-cmd.Process.Pid, syscall.SIGKILL)
		<-waitCh
		return execResult{
			Status: model.RunStatusInitFail,
			Reason: "sandbox target synchronization timed out",
			Stderr: stderrBuf.Bytes(),
		}
	}
	if baselineNs, err := timing.ProcessCPUTimeNs(cmd.Process.Pid); err == nil {
		cpuBaselineNs = baselineNs
		cpuBaselineSet = true
	} else if runGroup.Path == "" {
		_ = syscall.Kill(-cmd.Process.Pid, syscall.SIGKILL)
		<-waitCh
		return execResult{
			Status: model.RunStatusInitFail,
			Reason: "sandbox CPU baseline capture failed: " + err.Error(),
			Stderr: stderrBuf.Bytes(),
		}
	}
	var minorFaultsBaseline *uint64
	if standardProfile {
		// The helper has reported ready and cannot exec until we release it.
		if raw, err := os.ReadFile(fmt.Sprintf("/proc/%d/stat", cmd.Process.Pid)); err == nil {
			minorFaultsBaseline = procStatMinorFaults(raw)
		}
	}
	if runGroup.Path != "" {
		if stats, err := cgroup.ReadStats(runGroup.Path); err == nil {
			cgroupLimitBaseline = stats
			cgroupLimitBaselineSet = true
			cgroupCPUBaselineMicros = stats.CPUUsageMicros
		}
	}
	if streams.onTargetReady != nil {
		streams.onTargetReady()
	}
	if streams.targetRelease != nil {
		select {
		case <-streams.targetRelease:
		case <-ctx.Done():
			_ = syscall.Kill(-cmd.Process.Pid, syscall.SIGKILL)
			<-waitCh
			return execResult{
				Status: model.RunStatusInitFail,
				Reason: "sandbox target release canceled",
				Stderr: stderrBuf.Bytes(),
			}
		}
	}
	targetExecCh := make(chan error, 1)
	go func() {
		var unexpected [1]byte
		n, err := targetReadyRead.Read(unexpected[:])
		switch {
		case n != 0:
			err = fmt.Errorf("unexpected target synchronization data")
		case errors.Is(err, io.EOF):
			err = nil
		case err == nil:
			err = io.ErrNoProgress
		}
		targetExecCh <- err
	}()
	wallStart := timing.MonotonicNow()
	if streams.startWallTimer != nil && !streams.startWallTimer() {
		_ = syscall.Kill(-cmd.Process.Pid, syscall.SIGKILL)
		<-waitCh
		return execResult{
			Status: model.RunStatusInitFail,
			Reason: "sandbox initialization canceled before target release",
			Stderr: stderrBuf.Bytes(),
		}
	}
	if n, err := targetReleaseWrite.Write([]byte{1}); err != nil || n != 1 {
		_ = syscall.Kill(-cmd.Process.Pid, syscall.SIGKILL)
		<-waitCh
		if err == nil {
			err = io.ErrShortWrite
		}
		return execResult{
			Status: model.RunStatusInitFail,
			Reason: "sandbox target release failed: " + err.Error(),
			Stderr: stderrBuf.Bytes(),
		}
	}
	_ = targetReleaseWrite.Close()
	select {
	case err := <-targetExecCh:
		if err != nil {
			_ = syscall.Kill(-cmd.Process.Pid, syscall.SIGKILL)
			<-waitCh
			return execResult{
				Status: model.RunStatusInitFail,
				Reason: "sandbox target exec synchronization failed: " + err.Error(),
				Stderr: stderrBuf.Bytes(),
			}
		}
	case <-ctx.Done():
		_ = syscall.Kill(-cmd.Process.Pid, syscall.SIGKILL)
		<-waitCh
		return execResult{
			Status: model.RunStatusInitFail,
			Reason: "sandbox target exec synchronization timed out",
			Stderr: stderrBuf.Bytes(),
		}
	}
	_ = targetReadyRead.Close()
	targetStarted := true
	if streams.onTargetStarted != nil {
		streams.onTargetStarted()
	}

	imageDone := make(chan struct{})
	stopImageStream := func() {}
	if imgPath != "" {
		imageCtx, cancelImage := context.WithCancel(ctx)
		stopImageStream = cancelImage
		go func() {
			streamImageEvents(imageCtx, ws, imgPath, hooks.OnImage)
			close(imageDone)
		}()
	} else {
		close(imageDone)
	}

	watchdog := time.NewTicker(1 * time.Millisecond)
	defer watchdog.Stop()
	lastWorkspaceScan := time.Time{}
	maxCPUTimeNs := uint64(0)
	processClockPeakNs := uint64(0)
	var anonRSSPeakKB *int64
	maxRSSKB := int64(0)
	maxVmSizeKB := int64(0)
	var waitErr error

	result := execResult{Status: "OK"}
	parentKillReason := ""
	killTarget := func(reason string) {
		if reason != "" && parentKillReason == "" {
			parentKillReason = reason
		}
		_ = syscall.Kill(-cmd.Process.Pid, syscall.SIGKILL)
	}
	for {
		select {
		case <-ctx.Done():
			killTarget("wall_time")
			<-waitCh
			if result.Status == "OK" {
				result.Status = model.RunStatusTLE
				result.Reason = "wall time limit exceeded"
				result.VerdictSource = "wall_time"
			}
			goto done
		case err := <-waitCh:
			waitErr = err
			goto done
		case <-watchdog.C:
			if targetStarted {
				if raw, err := os.ReadFile(fmt.Sprintf("/proc/%d/statm", cmd.Process.Pid)); err == nil {
					fields := strings.Fields(string(raw))
					if len(fields) >= 2 {
						pageKB := int64(os.Getpagesize() / 1024)
						vmPages, vmErr := strconv.ParseInt(fields[0], 10, 64)
						if vmErr == nil {
							v := vmPages * pageKB
							if v > maxVmSizeKB {
								maxVmSizeKB = v
							}
						}
						if residentPages, err := strconv.ParseInt(fields[1], 10, 64); err == nil {
							if standardProfile && vmErr == nil && len(fields) >= 3 {
								anonRSSPeakKB = updateAnonRSSPeak(anonRSSPeakKB, vmPages, residentPages, fields[2], pageKB)
							}
							v := residentPages * pageKB
							if v > maxRSSKB {
								maxRSSKB = v
							}
						}
					}
					if memoryLimitKB > 0 && (disableAddressSpaceLimit || maxRSSKB*10 >= memoryLimitKB*8) {
						if raw, err := os.ReadFile(fmt.Sprintf("/proc/%d/smaps_rollup", cmd.Process.Pid)); err == nil {
							scanner := bufio.NewScanner(bytes.NewReader(raw))
							for scanner.Scan() {
								fields := strings.Fields(scanner.Text())
								if len(fields) >= 2 && fields[0] == "Rss:" {
									if v, err := strconv.ParseInt(fields[1], 10, 64); err == nil && v > maxRSSKB {
										maxRSSKB = v
									}
									break
								}
							}
						}
					}
					if result.Status == "OK" && memoryLimitKB > 0 && maxRSSKB > memoryLimitKB {
						result.Status = model.RunStatusMLE
						result.Reason = "memory limit exceeded"
						result.VerdictSource = "memory_rss"
						killTarget(result.VerdictSource)
					}
				}
			}
			if runGroup.Path != "" {
				if stats, err := cgroup.ReadStats(runGroup.Path); err == nil {
					if stats.CPUUsageMicros > 0 {
						cpuUsageMicros := stats.CPUUsageMicros
						if cgroupCPUBaselineMicros > 0 && cpuUsageMicros > cgroupCPUBaselineMicros {
							cpuUsageMicros -= cgroupCPUBaselineMicros
						}
						cpuNs := uint64(max(0, cpuUsageMicros)) * 1000
						if cpuNs > maxCPUTimeNs {
							maxCPUTimeNs = cpuNs
						}
						if targetStarted && result.Status == "OK" && cpuNs > cpuTimeLimitNs {
							result.Status = model.RunStatusTLE
							result.Reason = "cpu time limit exceeded"
							result.VerdictSource = "cpu_time_cgroup"
							killTarget(result.VerdictSource)
						}
					}
					if targetStarted && result.Status == "OK" {
						switch cgroupLimitBreachSince(stats, cgroupLimitBaseline, cgroupLimitBaselineSet) {
						case cgroup.LimitBreachMemory:
							result.Status = model.RunStatusMLE
							result.Reason = "memory limit exceeded"
							result.VerdictSource = "memory_cgroup"
							if memoryLimitKB > maxRSSKB {
								maxRSSKB = memoryLimitKB
							}
							killTarget(result.VerdictSource)
						case cgroup.LimitBreachPids:
							result.Status = model.RunStatusRE
							result.Reason = "process limit exceeded"
							result.VerdictSource = "pids_cgroup"
							killTarget(result.VerdictSource)
						}
					}
				}
			}

			if targetStarted {
				if cpuNs, err := timing.ProcessCPUTimeNs(cmd.Process.Pid); err == nil {
					cpuTimeAvailable := true
					if cpuBaselineSet && cpuNs >= cpuBaselineNs {
						cpuNs -= cpuBaselineNs
					} else if cpuBaselineSet {
						cpuTimeAvailable = false
					}
					if cpuTimeAvailable && cpuNs > processClockPeakNs {
						processClockPeakNs = cpuNs
					}
					if cpuTimeAvailable && cpuNs > maxCPUTimeNs {
						maxCPUTimeNs = cpuNs
					}
					if cpuTimeAvailable && result.Status == "OK" && cpuNs > cpuTimeLimitNs {
						result.Status = model.RunStatusTLE
						result.Reason = "cpu time limit exceeded"
						result.VerdictSource = "cpu_time"
						killTarget(result.VerdictSource)
					}
				}
			}

			if targetStarted && result.Status == "OK" && (lastWorkspaceScan.IsZero() || time.Since(lastWorkspaceScan) >= 25*time.Millisecond) {
				lastWorkspaceScan = time.Now()
				usage, err := workspacequota.Scan(ws.RootDir)
				if errors.Is(err, workspacequota.ErrEntryLimitExceeded) {
					result.Status = model.RunStatusWLE
					result.Reason = "workspace entry limit exceeded"
					result.VerdictSource = "workspace_entries"
					killTarget(result.VerdictSource)
					continue
				}
				if errors.Is(err, workspacequota.ErrDepthExceeded) {
					result.Status = model.RunStatusWLE
					result.Reason = "workspace depth exceeded"
					result.VerdictSource = "workspace_depth"
					killTarget(result.VerdictSource)
					continue
				}
				if err != nil {
					result.Status = model.RunStatusWLE
					result.Reason = "workspace scan failed"
					result.VerdictSource = "workspace_scan"
					killTarget(result.VerdictSource)
					continue
				}
				if usage.Bytes > workspaceAvailableBytes {
					result.Status = model.RunStatusWLE
					result.Reason = "workspace quota exceeded"
					result.VerdictSource = "workspace_bytes"
					killTarget(result.VerdictSource)
				}
			}
			if clock != nil && targetStarted && result.Status == "OK" && parentKillReason == "" && ctx.Err() == nil {
				if progress := clock.Snapshot(); progress != nil && req.WorkMeasurementClock.Exceeds(*progress) {
					select {
					case err := <-waitCh:
						waitErr = err
						goto done
					default:
					}
					delivered, err := signalWorkClockRoot(clockRootFD)
					if err != nil {
						result.Status, result.Reason, result.VerdictSource = model.RunStatusInitFail, "could not deliver Durante work clock stop", "durante_work_clock_signal"
						killTarget(result.VerdictSource)
					} else if delivered {
						// The kernel accepted the signal for this root lifetime. Also
						// stop every peer in the sandbox's process group.
						killTarget("durante_work_clock")
					}
				}
			}
		}
	}
done:
	killTarget("")
	stopImageStream()
	var stdinRelayErr error
	if streams.liveStdin {
		if closer, ok := stdinLiveReader.(io.Closer); ok {
			if err := closer.Close(); err != nil && !errors.Is(err, io.ErrClosedPipe) && !errors.Is(err, os.ErrClosed) {
				stdinRelayErr = err
			}
		}
		select {
		case <-stdinCopyDone:
			if err := <-stdinCopyErr; err != nil && !isExpectedPostExitStdinRelayError(err) {
				stdinRelayErr = err
			}
		case <-time.After(100 * time.Millisecond):
			stdinRelayErr = fmt.Errorf("stdin relay did not stop")
		}
	}

	if streams.onStdoutDone != nil {
		streams.onStdoutDone()
	}
	if streams.onStderrDone != nil {
		streams.onStderrDone()
	}
	<-imageDone
	if stdinRelayErr != nil && result.Status == "OK" {
		result.Status = model.RunStatusRE
		result.Reason = "sandbox stdin relay failed: " + stdinRelayErr.Error()
		result.VerdictSource = "stream_io"
	}

	result.WallTimeMs = timing.SinceMillis(wallStart)
	result.CPUTimeNs = maxCPUTimeNs
	result.CPUAccounting = &model.CPUAccounting{
		ProcessClockBaselineNs: cpuBaselineNs,
		RusageBaselineNs:       ready.TotalNs,
		RusageBaselineUserNs:   ready.UserNs,
		RusageBaselineSystemNs: ready.SystemNs,
		ProcessClockPeakNs:     processClockPeakNs,
		SelectedSource:         "process_clock",
		SampledAnonRSSPeakKB:   anonRSSPeakKB,
		MinorFaultsBaseline:    minorFaultsBaseline,
	}
	result.Stdout = stdoutBuf.Bytes()
	result.Stderr = stderrBuf.Bytes()
	result.StdoutTruncated = stdoutBuf.Truncated()
	result.StderrTruncated = stderrBuf.Truncated()
	result.MemoryKB = maxRSSKB

	if runGroup.Path != "" {
		if maxCPUTimeNs > processClockPeakNs {
			result.CPUAccounting.SelectedSource = "cgroup"
		}
		if stats, err := cgroup.ReadStats(runGroup.Path); err == nil {
			if streams.finalCgroupStats != nil {
				*streams.finalCgroupStats = stats
			}
			if stats.MemoryPeakBytes > 0 {
				peakKB := stats.MemoryPeakBytes / 1024
				if stats.MemoryPeakBytes%1024 != 0 {
					peakKB++
				}
				if peakKB > result.MemoryKB {
					result.MemoryKB = peakKB
				}
			}
			if stats.CPUUsageMicros > 0 {
				cpuUsageMicros := stats.CPUUsageMicros
				if cgroupCPUBaselineMicros > 0 && cpuUsageMicros > cgroupCPUBaselineMicros {
					cpuUsageMicros -= cgroupCPUBaselineMicros
				}
				if cpuNs := uint64(max(0, cpuUsageMicros)) * 1000; cpuNs > result.CPUTimeNs {
					result.CPUTimeNs = cpuNs
					result.CPUAccounting.SelectedSource = "cgroup"
				}
			}
			if result.Status == "OK" {
				switch cgroupLimitBreachSince(stats, cgroupLimitBaseline, cgroupLimitBaselineSet) {
				case cgroup.LimitBreachMemory:
					result.Status = model.RunStatusMLE
					result.Reason = "memory limit exceeded"
					result.VerdictSource = "memory_cgroup_final"
					if memoryLimitKB > result.MemoryKB {
						result.MemoryKB = memoryLimitKB
					}
				case cgroup.LimitBreachPids:
					result.Status = model.RunStatusRE
					result.Reason = "process limit exceeded"
					result.VerdictSource = "pids_cgroup_final"
				}
			}
		}
	}

	if result.Status == "OK" {
		usage, err := workspacequota.Scan(ws.RootDir)
		switch {
		case errors.Is(err, workspacequota.ErrEntryLimitExceeded):
			result.Status = model.RunStatusWLE
			result.Reason = "workspace entry limit exceeded"
			result.VerdictSource = "workspace_entries_final"
		case errors.Is(err, workspacequota.ErrDepthExceeded):
			result.Status = model.RunStatusWLE
			result.Reason = "workspace depth exceeded"
			result.VerdictSource = "workspace_depth_final"
		case err != nil:
			result.Status = model.RunStatusWLE
			result.Reason = "workspace scan failed"
			result.VerdictSource = "workspace_scan_final"
		case usage.Bytes > workspaceAvailableBytes:
			result.Status = model.RunStatusWLE
			result.Reason = "workspace quota exceeded"
			result.VerdictSource = "workspace_bytes_final"
		}
	}

	clockKilledTarget := false
	if ps := cmd.ProcessState; ps != nil {
		if standardProfile {
			if usage, ok := ps.SysUsage().(*syscall.Rusage); ok && usage != nil {
				recordWaitMinorFaults(result.CPUAccounting, int64(usage.Minflt))
				if rss := int64(usage.Maxrss); rss >= 0 {
					result.CPUAccounting.WaitMaxRSSKB = &rss
				}
			}
		}
		if ws, ok := ps.Sys().(syscall.WaitStatus); ok {
			if ws.Exited() {
				c := ws.ExitStatus()
				result.ExitCode = &c
			}
			if ws.Signaled() && ws.Signal() == syscall.SIGKILL && parentKillReason == "durante_work_clock" && result.Status == "OK" {
				clockKilledTarget = true
			} else if ws.Signaled() {
				result.Status, result.Reason, result.VerdictSource = classifySandboxSignal(
					result.Status,
					result.Reason,
					result.VerdictSource,
					ws.Signal(),
					context.Cause(ctx),
					parentKillReason,
				)
			}
		}
		if result.Status == "OK" && waitErr != nil && !waitErrorIsProcessExit(waitErr) {
			result.Status = model.RunStatusRE
			if streams.stdout != nil || streams.stderr != nil {
				result.Reason = "sandbox stream relay failed: " + waitErr.Error()
				result.VerdictSource = "stream_io"
				result.streamRelayErr = waitErr
			} else {
				result.Reason = "sandbox process wait failed: " + waitErr.Error()
				result.VerdictSource = "wait_status"
			}
		}
		if processCPU := ps.UserTime() + ps.SystemTime(); processCPU > 0 {
			result.ProcessCPUTimeMs = timing.MilliFromDuration(processCPU)
			result.CPUAccounting.WaitUserNs = uint64(max(0, ps.UserTime().Nanoseconds()))
			result.CPUAccounting.WaitSystemNs = uint64(max(0, ps.SystemTime().Nanoseconds()))
			if targetStarted && runGroup.Path == "" {
				usageCPUNs := uint64(processCPU.Nanoseconds())
				finalizeWaitCPUTime(&result, usageCPUNs, true)
			}
			if !targetStarted && result.CPUTimeNs == 0 {
				result.CPUTimeNs = uint64(processCPU.Nanoseconds())
			}
		} else if targetStarted && runGroup.Path == "" {
			finalizeWaitCPUTime(&result, 0, ps.UserTime() >= 0 && ps.SystemTime() >= 0)
		}
	} else if targetStarted && runGroup.Path == "" {
		finalizeWaitCPUTime(&result, 0, false)
	}
	helperRuntimeOOM := bytes.Contains(result.Stderr, []byte("fatal error: runtime: out of memory"))
	helperPageSummaryOOM := bytes.Contains(result.Stderr, []byte("fatal error: failed to reserve page summary memory"))
	if !targetStarted && result.Status != model.RunStatusTLE && bytes.Contains(result.Stderr, []byte("runtime stack:")) && (helperRuntimeOOM || helperPageSummaryOOM) {
		result.Status = model.RunStatusInitFail
		result.Reason = "sandbox helper failed before target start: out of memory"
		result.VerdictSource = "sandbox_helper_oom"
	}
	if targetStarted && runtimeBase == "qjs" && result.Status != model.RunStatusTLE && result.Status != model.RunStatusInitFail && bytes.Contains(result.Stderr, []byte("InternalError: out of memory")) {
		result.Status = model.RunStatusMLE
		result.Reason = "memory limit exceeded"
		result.VerdictSource = "runtime_memory"
	}
	if addressSpaceProximityCanClassifyMLE(runtimeBase, runLang) && !disableAddressSpaceLimit && result.Status != model.RunStatusTLE && result.Status != model.RunStatusInitFail && memoryLimitKB > 0 && maxVmSizeKB > 0 && maxVmSizeKB+addressSpaceSlackKB >= addressSpaceLimitKB {
		result.Status = model.RunStatusMLE
		result.Reason = "memory limit exceeded"
		result.VerdictSource = "address_space"
	}
	result.CPUTimeMs = ceilCPUMilliseconds(result.CPUTimeNs)
	result.Status, result.Reason, result.VerdictSource = applyFinalCPUTimeStatusNs(result.Status, result.Reason, result.VerdictSource, result.CPUTimeNs, cpuTimeLimitNs, runGroup.Path != "")
	if result.ExitCode != nil && *result.ExitCode == 120 && bytes.Contains(result.Stderr, []byte("sandbox-init:")) {
		result.Status = model.RunStatusInitFail
		result.Reason = clipUTF8(result.Stderr, responseStderrLimitBytes(req))
		if strings.TrimSpace(result.Reason) == "" {
			result.Reason = "sandbox initialization failed"
		}
		result.VerdictSource = "sandbox_init"
	}
	if result.Status == "OK" && errors.Is(context.Cause(ctx), context.DeadlineExceeded) {
		result.Status = model.RunStatusTLE
		result.VerdictSource = "wall_time"
	}
	if clock != nil && result.Status == "OK" {
		switch {
		case memoryLimitKB > 0 && result.MemoryKB > memoryLimitKB:
			result.Status, result.Reason, result.VerdictSource = model.RunStatusMLE, "memory limit exceeded", "memory_reported"
		case result.WallTimeMs > int64(req.Limits.WallTimeMs):
			result.Status, result.Reason, result.VerdictSource = model.RunStatusTLE, "wall time limit exceeded", "wall_time"
		case clockKilledTarget:
			result.Status, result.Reason, result.VerdictSource = model.RunStatusTLE, "Durante work budget exceeded", "durante_work_clock"
		}
	}
	result.targetPID = cmd.Process.Pid
	normalizeExecResultCPU(&result, cpuNormalizer)
	return result
}

// The sandbox deliberately closes live stdin after the target exits, waking
// its copy goroutine with ErrClosedPipe or a write to the exited target with
// EPIPE. These are shutdown signals, not contestant runtime errors. They must
// not override the interactor's final verdict. Unexpected read/write errors
// are still reported as stream_io failures.
func isExpectedPostExitStdinRelayError(err error) bool {
	return errors.Is(err, io.ErrClosedPipe) || errors.Is(err, os.ErrClosed) || errors.Is(err, syscall.EPIPE)
}

// waitErrorIsProcessExit reports whether cmd.Wait returned the target's normal
// non-zero exit status. The caller must preserve this for the higher-level
// contestant, SPJ, or interactor verdict classifier instead of treating it as
// a sandbox transport failure.
func waitErrorIsProcessExit(err error) bool {
	var exitErr *exec.ExitError
	return errors.As(err, &exitErr)
}

func classifySandboxSignal(status, reason, source string, signal syscall.Signal, ctxErr error, parentKillReason string) (string, string, string) {
	if status != "OK" {
		return status, reason, source
	}
	if signal == syscall.SIGXCPU {
		return model.RunStatusTLE, "cpu time limit exceeded", "cpu_rlimit"
	}
	if signal != syscall.SIGKILL {
		return model.RunStatusRE, reason, "signal"
	}
	switch parentKillReason {
	case "wall_time":
		return model.RunStatusTLE, "wall time limit exceeded", "wall_time"
	case "cpu_time", "cpu_time_cgroup":
		return model.RunStatusTLE, "cpu time limit exceeded", parentKillReason
	case "memory_rss", "memory_cgroup":
		return model.RunStatusMLE, "memory limit exceeded", parentKillReason
	case "workspace_bytes", "workspace_entries", "workspace_depth", "workspace_scan":
		return model.RunStatusWLE, reason, parentKillReason
	case "pids_cgroup":
		return model.RunStatusRE, "process limit exceeded", parentKillReason
	}
	if errors.Is(ctxErr, context.DeadlineExceeded) {
		return model.RunStatusTLE, "wall time limit exceeded", "wall_time"
	}
	return model.RunStatusRE, "process received SIGKILL without a recorded sandbox limit", "signal_unattributed"
}

func cgroupLimitBreachSince(stats, baseline cgroup.Stats, hasBaseline bool) cgroup.LimitBreach {
	baseOOM := int64(0)
	baseMemoryMax := int64(0)
	basePidsMax := int64(0)
	if hasBaseline {
		baseOOM = baseline.OOMEvents()
		baseMemoryMax = baseline.MemoryMaxEvents()
		basePidsMax = baseline.PidsMaxEvents()
	}
	if stats.OOMEvents() > baseOOM || stats.MemoryMaxEvents() > baseMemoryMax {
		return cgroup.LimitBreachMemory
	}
	if stats.PidsMaxEvents() > basePidsMax {
		return cgroup.LimitBreachPids
	}
	return cgroup.LimitBreachNone
}

func cleanupSandboxCgroup(scope string, group cgroup.Group) error {
	if strings.TrimSpace(group.Path) == "" {
		return nil
	}
	err := group.KillAndRemoveWithRetry(250 * time.Millisecond)
	if err != nil {
		slog.Warn("sandbox cgroup cleanup failed", "scope", scope, "path", group.Path, "err", err)
	}
	return err
}

func ioCopy(dst interface{ Write([]byte) (int, error) }, src any) (int64, error) {
	r, ok := src.(interface{ Read([]byte) (int, error) })
	if !ok {
		return 0, nil
	}
	var n int64
	buf := make([]byte, 16*1024)
	for {
		k, readErr := r.Read(buf)
		if k > 0 {
			nn, writeErr := dst.Write(buf[:k])
			n += int64(nn)
			if writeErr != nil {
				return n, writeErr
			}
			if nn != k {
				return n, io.ErrShortWrite
			}
		}
		if readErr != nil {
			if errors.Is(readErr, io.EOF) || errors.Is(readErr, io.ErrClosedPipe) || errors.Is(readErr, os.ErrClosed) || errors.Is(readErr, context.Canceled) || strings.Contains(readErr.Error(), "file already closed") {
				return n, nil
			}
			return n, readErr
		}
	}
}

func outputLimitBytes(req *model.RunRequest) int {
	if req == nil || req.Limits.OutputBytes <= 0 {
		return defaultMaxOutputBytes
	}
	if req.Limits.OutputBytes > hardMaxOutputBytes {
		return hardMaxOutputBytes
	}
	return req.Limits.OutputBytes
}

// effectiveStepLimits includes the capture space needed for a legacy handoff.
// Both the local runner and remote transport must budget the same output.
func effectiveStepLimits(step model.RunStep) model.Limits {
	limits := step.Limits
	if step.Handoff != nil && step.Handoff.MaxBytes > 0 {
		limits.OutputBytes = max(limits.OutputBytes, int(min(step.Handoff.MaxBytes, int64(hardMaxOutputBytes))))
	}
	return limits
}

func responseOutputLimitBytes(req *model.RunRequest) int {
	return min(outputLimitBytes(req), maxResponseOutputBytes)
}

func responseStdoutLimitBytes(req *model.RunRequest) int {
	if req == nil || req.CaptureLimits == nil {
		return responseOutputLimitBytes(req)
	}
	return responseCaptureLimitBytes(req.CaptureLimits.StdoutBytes, outputLimitBytes(req))
}

func responseStderrLimitBytes(req *model.RunRequest) int {
	if req == nil || req.CaptureLimits == nil {
		return responseOutputLimitBytes(req)
	}
	return responseCaptureLimitBytes(req.CaptureLimits.StderrBytes, outputLimitBytes(req))
}

func responseCaptureLimitBytes(configured *int, executionLimit int) int {
	if configured == nil {
		return min(executionLimit, maxResponseOutputBytes)
	}
	if *configured <= 0 {
		return 0
	}
	return min(*configured, executionLimit, maxResponseCaptureBytes)
}

func firstImagePath(paths []model.OutputFile) string {
	for _, p := range paths {
		clean := filepath.ToSlash(strings.ToLower(strings.TrimSpace(p.Path)))
		if !strings.HasPrefix(clean, "__img__/") {
			continue
		}
		base := filepath.Base(clean)
		ext := filepath.Ext(base)
		if ext != ".jsonl" && ext != ".ndjson" {
			continue
		}
		name := strings.TrimSuffix(base, ext)
		if name == "image" || name == "images" || name == "img" || strings.HasPrefix(name, "image-") || strings.HasPrefix(name, "img-") || strings.HasPrefix(name, "frame-") {
			return p.Path
		}
	}
	return ""
}

func streamImageEvents(ctx context.Context, ws Workspace, relPath string, emit func(mime, b64 string, ts int64)) {
	if emit == nil {
		return
	}
	clean, err := util.ValidateRelativePath(relPath)
	if err != nil {
		return
	}
	ticker := time.NewTicker(80 * time.Millisecond)
	defer ticker.Stop()
	var offset int64
	var carry string
	var streamBytes int64
	var pendingLines []string

	readNew := func(final bool) bool {
		hasUnread := false
		if len(pendingLines) == 0 && streamBytes < maxImageStreamBytes {
			output, err := openWorkspaceReadOnly(ws, clean)
			if err == nil {
				if output.info.Size() > offset {
					if _, err := output.file.Seek(offset, 0); err == nil {
						remaining := maxImageStreamBytes - streamBytes
						available := output.info.Size() - offset
						if available > remaining {
							available = remaining
						}
						if available > maxImageReadChunkBytes {
							available = maxImageReadChunkBytes
						}
						if available > 0 {
							chunk := make([]byte, available)
							n, _ := output.file.Read(chunk)
							if n > 0 {
								chunk = chunk[:n]
								offset += int64(n)
								streamBytes += int64(n)
								text := carry + string(chunk)
								lines := strings.Split(text, "\n")
								if !strings.HasSuffix(text, "\n") {
									carry = lines[len(lines)-1]
									lines = lines[:len(lines)-1]
									if len(carry) > maxImageEventBytes {
										carry = ""
									}
								} else {
									carry = ""
								}
								pendingLines = append(pendingLines, lines...)
							}
						}
					}
				}
				hasUnread = output.info.Size() > offset && streamBytes < maxImageStreamBytes
				output.cleanup()
			}
		}
		if final && !hasUnread && carry != "" {
			pendingLines = append(pendingLines, carry)
			carry = ""
		}

		emitted := 0
		consumed := 0
		for consumed < len(pendingLines) {
			if emitted >= maxImageEventsPerRead {
				break
			}
			line := pendingLines[consumed]
			consumed++
			line = strings.TrimSpace(line)
			if line == "" {
				continue
			}
			if len(line) > maxImageEventBytes {
				continue
			}
			var payload struct {
				Mime string `json:"mime"`
				B64  string `json:"b64"`
				TS   int64  `json:"ts"`
			}
			if err := json.Unmarshal([]byte(line), &payload); err != nil {
				continue
			}
			if payload.Mime == "" || payload.B64 == "" {
				continue
			}
			if len(payload.B64) > maxImageEventBytes {
				continue
			}
			ts := payload.TS
			if ts == 0 {
				ts = time.Now().UnixMilli()
			}
			emit(payload.Mime, payload.B64, ts)
			emitted++
		}
		pendingLines = pendingLines[consumed:]
		if !final {
			return false
		}
		return len(pendingLines) > 0 || hasUnread || carry != "" || consumed > 0
	}

	for {
		select {
		case <-ctx.Done():
			for readNew(true) {
			}
			return
		case <-ticker.C:
			readNew(false)
		}
	}
}

func ioReadAll(r *bufio.Reader) ([]byte, error) {
	var out bytes.Buffer
	for {
		chunk, err := r.ReadBytes('\n')
		if len(chunk) > 0 {
			_, _ = out.Write(chunk)
		}
		if err != nil {
			if errors.Is(err, io.EOF) {
				return out.Bytes(), nil
			}
			return out.Bytes(), err
		}
	}
}
