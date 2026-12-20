package execute

import (
	"context"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"strings"
	"sync"
	"testing"
	"time"

	"aonohako/internal/config"
	"aonohako/internal/model"
	"aonohako/internal/profiles"
	"aonohako/internal/security"
	"aonohako/internal/timing"
)

func TestCPUTimeAfterBaseline(t *testing.T) {
	tests := []struct {
		name        string
		usageNs     uint64
		baselineNs  uint64
		baselineSet bool
		wantNs      uint64
		wantOK      bool
	}{
		{name: "zero baseline is valid", usageNs: 3_500_001, baselineSet: true, wantNs: 3_500_001, wantOK: true},
		{name: "subtracts helper CPU", usageNs: 8_500_001, baselineNs: 3_000_000, baselineSet: true, wantNs: 5_500_001, wantOK: true},
		{name: "equal usage is zero target CPU", usageNs: 3_000_000, baselineNs: 3_000_000, baselineSet: true, wantOK: true},
		{name: "missing baseline", usageNs: 3_500_000, wantOK: false},
		{name: "rejects underflow", usageNs: 2_000_000, baselineNs: 3_000_000, baselineSet: true, wantOK: false},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			gotNs, gotOK := cpuTimeAfterBaseline(tt.usageNs, tt.baselineNs, tt.baselineSet)
			if gotNs != tt.wantNs || gotOK != tt.wantOK {
				t.Fatalf("cpuTimeAfterBaseline() = (%d, %v), want (%d, %v)", gotNs, gotOK, tt.wantNs, tt.wantOK)
			}
		})
	}
}

func TestMissingFinalCPUTimePreservesIndependentVerdicts(t *testing.T) {
	for _, tc := range []struct {
		status, source string
		exitCode       int
	}{
		{"OK", "", 0},
		{model.RunStatusAccepted, "stdout", 0},
		{"OK", "", 1},
		{model.RunStatusRE, "signal", 0},
		{model.RunStatusMLE, "memory_cgroup_final", 0},
		{model.RunStatusTLE, "wall_time", 0},
		{model.RunStatusTLE, "cpu_time_cgroup", 0},
		{model.RunStatusTLE, "durante_work_clock", 0},
	} {
		t.Run(tc.status+"/"+tc.source+fmt.Sprint(tc.exitCode), func(t *testing.T) {
			result := execResult{Status: tc.status, VerdictSource: tc.source, ExitCode: &tc.exitCode,
				Reason: "original", CPUTimeNs: 6_000_000}
			rejectMissingFinalCPUTime(&result)
			if tc.exitCode == 0 && (tc.status == "OK" || tc.status == model.RunStatusAccepted) {
				if result.Status != model.RunStatusInitFail || result.VerdictSource != "cpu_accounting" {
					t.Fatalf("accepted a poll without a final CPU sample: %+v", result)
				}
			} else if result.Status != tc.status || result.VerdictSource != tc.source || result.Reason != "original" {
				t.Fatalf("overrode the original verdict: %+v", result)
			}
		})
	}
}

func TestSandboxCommandBaseRejectsWorkspaceTrustedNameSpoof(t *testing.T) {
	workspaceRoot := "/tmp/aonohako-work/run-1"
	for _, name := range []string{
		"aonohako-gdl-run",
		"aonohako-gleam-run",
		"aonohako-tla-run",
		"dotnet",
		"ghdl",
		"vvp",
		"wasmtime",
		"octave-cli",
	} {
		command := []string{filepath.Join(workspaceRoot, "box", name)}
		if got := sandboxCommandBase(command); got != "" {
			t.Errorf("sandboxCommandBase(%q) = %q, want untrusted empty base", command[0], got)
		}
	}

	if got := sandboxCommandBase([]string{"/usr/bin/true"}); got != "true" {
		t.Fatalf("trusted runtime base = %q, want true", got)
	}
	optWorkspaceRoot := "/opt/aonohako-work/run-1"
	if got := sandboxCommandBase([]string{filepath.Join(optWorkspaceRoot, "box", "dotnet")}, optWorkspaceRoot); got != "" {
		t.Fatalf("workspace runtime under trusted root = %q, want untrusted empty base", got)
	}
}

func TestOctavePlotProcessesRequireImageOptIn(t *testing.T) {
	body, err := os.ReadFile("sandbox_exec.go")
	if err != nil {
		t.Fatal(err)
	}
	source := string(body)
	if !strings.Contains(source, `allowProcesses = runLang == "octave" && octaveImageCaptureEnabled(req)`) {
		t.Fatal("Octave child processes must require both the runtime and image sidecar opt-in")
	}
	for _, marker := range []string{"allowFIFOs := false", "allowFIFOs = allowProcesses", "allowFIFOs = false", "AllowFIFOs:               allowFIFOs"} {
		if !strings.Contains(source, marker) {
			t.Fatalf("Octave FIFO policy is missing %q", marker)
		}
	}
	start := strings.Index(source, `case "octave-cli":`)
	if start < 0 {
		t.Fatal("missing Octave runtime policy")
	}
	end := strings.Index(source[start:], "\n\t}")
	if end < 0 || strings.Contains(source[start:start+end], "allowUnixSockets") {
		t.Fatal("Octave plotting must not enable Unix sockets")
	}
}

func TestSandboxCommandBaseRecognizesSystemBEAMRuntime(t *testing.T) {
	root := t.TempDir()
	trustedRoot := filepath.Join(root, "usr", "lib", "erlang")
	runtimePath := filepath.Join(trustedRoot, "erts-15.2.7", "bin", "beam.smp")
	if err := os.MkdirAll(filepath.Dir(runtimePath), 0o755); err != nil {
		t.Fatalf("create BEAM runtime directory: %v", err)
	}
	if err := os.WriteFile(runtimePath, []byte("#!/bin/sh\n"), 0o755); err != nil {
		t.Fatalf("create BEAM runtime: %v", err)
	}
	command := []string{
		"/usr/bin/env",
		"ERL_AFLAGS=+S 1:1",
		runtimePath,
	}
	commandBase := sandboxCommandBaseWithTrustedRoots(command, []string{trustedRoot}, filepath.Join(root, "work", "run-1"))
	if commandBase != "beam.smp" {
		t.Fatalf("sandboxCommandBase() = %q, want trusted BEAM runtime", commandBase)
	}
	if got := addressSpaceLimitBytes(commandBase, 768); got < 8<<30 {
		t.Fatalf("BEAM address-space limit = %d, want at least 8 GiB", got)
	}
}

func TestSandboxCommandBaseRecognizesSystemRRuntime(t *testing.T) {
	root := t.TempDir()
	trustedRoot := filepath.Join(root, "usr", "lib", "R")
	runtimePath := filepath.Join(trustedRoot, "bin", "exec", "R")
	if err := os.MkdirAll(filepath.Dir(runtimePath), 0o755); err != nil {
		t.Fatalf("create R runtime directory: %v", err)
	}
	if err := os.WriteFile(runtimePath, []byte("#!/bin/sh\n"), 0o755); err != nil {
		t.Fatalf("create R runtime: %v", err)
	}
	command := []string{
		"/usr/bin/env",
		"R_HOME=" + trustedRoot,
		runtimePath,
	}
	commandBase := sandboxCommandBaseWithTrustedRoots(command, []string{trustedRoot}, filepath.Join(root, "work", "run-1"))
	if commandBase != "R" {
		t.Fatalf("sandboxCommandBase() = %q, want trusted R runtime", commandBase)
	}
	if got, want := security.OpenFileLimitForCommand(commandBase), security.OpenFileLimitForCommand("R"); got != want {
		t.Fatalf("R open-file limit = %d, want %d", got, want)
	}
}

func TestSandboxCommandBaseRecognizesSystemJavaRuntime(t *testing.T) {
	javaPath, err := exec.LookPath("java")
	if err != nil {
		t.Skip("java is not installed")
	}
	javaPath, err = filepath.Abs(javaPath)
	if err != nil {
		t.Fatalf("resolve java path: %v", err)
	}
	if got := sandboxCommandBase([]string{javaPath}, "/work/run-1"); got != "java" {
		resolvedPath, _ := filepath.EvalSymlinks(javaPath)
		t.Fatalf("sandboxCommandBase(%q -> %q) = %q, want trusted Java runtime", javaPath, resolvedPath, got)
	}
}

func TestSandboxTrustedRootsCoverRuntimeImageSymlinkTargets(t *testing.T) {
	trustedRoots := sandboxTrustedExecutableRoots()
	for name, targetPath := range map[string]string{
		"BEAM":          "/usr/lib/erlang/erts-15.2.7/bin/beam.smp",
		"Elixir":        "/usr/lib/elixir/bin/elixir",
		"Java":          "/usr/lib/jvm/java-21-openjdk-amd64/bin/java",
		"Julia":         "/usr/local/julia/bin/julia",
		"R":             "/usr/lib/R/bin/exec/R",
		"SWI-Prolog":    "/usr/lib/swi-prolog/bin/x86_64-linux/swipl",
		"system binary": "/usr/bin/true",
	} {
		if !isPathWithinTrustedRoots(targetPath, trustedRoots) {
			t.Errorf("%s runtime target %q is outside sandbox trusted roots", name, targetPath)
		}
	}
}

func TestSandboxCommandBasePreservesTrustedLauncherAcrossSystemSymlinks(t *testing.T) {
	root := t.TempDir()
	systemBinRoot := filepath.Join(root, "usr", "bin")
	elixirRoot := filepath.Join(root, "usr", "lib", "elixir")
	javaRoot := filepath.Join(root, "usr", "lib", "jvm")
	prologRoot := filepath.Join(root, "usr", "lib", "swi-prolog")
	localBinRoot := filepath.Join(root, "usr", "local", "bin")
	juliaRoot := filepath.Join(root, "usr", "local", "julia")
	trustedRoots := []string{
		systemBinRoot,
		elixirRoot,
		javaRoot,
		prologRoot,
		localBinRoot,
		juliaRoot,
	}
	tests := []struct {
		name       string
		launcher   string
		targetPath string
	}{
		{
			name:       "elixir",
			launcher:   filepath.Join(systemBinRoot, "elixir"),
			targetPath: filepath.Join(elixirRoot, "bin", "elixir"),
		},
		{
			name:       "java",
			launcher:   filepath.Join(systemBinRoot, "java"),
			targetPath: filepath.Join(javaRoot, "default-java", "bin", "java"),
		},
		{
			name:       "swipl",
			launcher:   filepath.Join(systemBinRoot, "swipl"),
			targetPath: filepath.Join(prologRoot, "bin", "swipl"),
		},
		{
			name:       "julia",
			launcher:   filepath.Join(localBinRoot, "julia"),
			targetPath: filepath.Join(juliaRoot, "bin", "julia"),
		},
	}
	for _, tc := range tests {
		t.Run(tc.name, func(t *testing.T) {
			if err := os.MkdirAll(filepath.Dir(tc.launcher), 0o755); err != nil {
				t.Fatalf("create launcher directory: %v", err)
			}
			if err := os.MkdirAll(filepath.Dir(tc.targetPath), 0o755); err != nil {
				t.Fatalf("create runtime directory: %v", err)
			}
			if err := os.WriteFile(tc.targetPath, []byte("#!/bin/sh\n"), 0o755); err != nil {
				t.Fatalf("create runtime executable: %v", err)
			}
			if err := os.Symlink(tc.targetPath, tc.launcher); err != nil {
				t.Fatalf("create launcher symlink: %v", err)
			}
			if got := sandboxCommandBaseWithTrustedRoots([]string{tc.launcher}, trustedRoots); got != tc.name {
				t.Fatalf("sandboxCommandBaseWithTrustedRoots(%q) = %q, want %q", tc.launcher, got, tc.name)
			}
		})
	}
}

func TestSandboxCommandBaseRejectsTrustedLauncherIntoWorkspace(t *testing.T) {
	root := t.TempDir()
	trustedRoot := filepath.Join(root, "usr", "bin")
	workspaceRoot := filepath.Join(root, "work", "run-1")
	targetPath := filepath.Join(workspaceRoot, "box", "java")
	launcher := filepath.Join(trustedRoot, "java")
	for _, dir := range []string{trustedRoot, filepath.Dir(targetPath)} {
		if err := os.MkdirAll(dir, 0o755); err != nil {
			t.Fatalf("create directory: %v", err)
		}
	}
	if err := os.WriteFile(targetPath, []byte("#!/bin/sh\n"), 0o755); err != nil {
		t.Fatalf("create workspace executable: %v", err)
	}
	if err := os.Symlink(targetPath, launcher); err != nil {
		t.Fatalf("create launcher symlink: %v", err)
	}
	if got := sandboxCommandBaseWithTrustedRoots([]string{launcher}, []string{trustedRoot, workspaceRoot}, workspaceRoot); got != "" {
		t.Fatalf("workspace-targeting launcher base = %q, want untrusted empty base", got)
	}
}

func TestSandboxCommandBaseRejectsUntrustedSymlinkEndpoints(t *testing.T) {
	root := t.TempDir()
	trustedLauncherRoot := filepath.Join(root, "usr", "bin")
	trustedTargetRoot := filepath.Join(root, "usr", "lib", "jvm")
	untrustedRoot := filepath.Join(root, "tmp")
	for _, dir := range []string{trustedLauncherRoot, trustedTargetRoot, untrustedRoot} {
		if err := os.MkdirAll(dir, 0o755); err != nil {
			t.Fatalf("create directory: %v", err)
		}
	}
	trustedTarget := filepath.Join(trustedTargetRoot, "java")
	untrustedTarget := filepath.Join(untrustedRoot, "java-target")
	for _, target := range []string{trustedTarget, untrustedTarget} {
		if err := os.WriteFile(target, []byte("#!/bin/sh\n"), 0o755); err != nil {
			t.Fatalf("create executable: %v", err)
		}
	}
	trustedRoots := []string{trustedLauncherRoot, trustedTargetRoot}
	tests := []struct {
		name     string
		launcher string
		target   string
	}{
		{name: "untrusted launcher", launcher: filepath.Join(untrustedRoot, "java"), target: trustedTarget},
		{name: "untrusted target", launcher: filepath.Join(trustedLauncherRoot, "java-untrusted-target"), target: untrustedTarget},
		{name: "broken target", launcher: filepath.Join(trustedLauncherRoot, "java-broken"), target: filepath.Join(untrustedRoot, "missing")},
	}
	for _, tc := range tests {
		t.Run(tc.name, func(t *testing.T) {
			if err := os.Symlink(tc.target, tc.launcher); err != nil {
				t.Fatalf("create symlink: %v", err)
			}
			if got := sandboxCommandBaseWithTrustedRoots([]string{tc.launcher}, trustedRoots); got != "" {
				t.Fatalf("sandboxCommandBaseWithTrustedRoots(%q) = %q, want untrusted empty base", tc.launcher, got)
			}
		})
	}
}

func TestJVMRunLanguagesDoNotUseAddressSpaceProximityMLE(t *testing.T) {
	for _, runLang := range []string{"clojure", "groovy", "java", "kotlin-jvm", "scala"} {
		if !isJVMRunLang(runLang) {
			t.Errorf("isJVMRunLang(%q) = false", runLang)
		}
		if !isTrustedJVMRuntime(runLang, "java") {
			t.Errorf("isTrustedJVMRuntime(%q, \"java\") = false", runLang)
		}
		if isTrustedJVMRuntime(runLang, "") {
			t.Errorf("isTrustedJVMRuntime(%q, \"\") = true", runLang)
		}
		if addressSpaceProximityCanClassifyMLE("", runLang) {
			t.Errorf("%s must not use RLIMIT_AS proximity to classify MLE when command detection is unavailable", runLang)
		}
	}
	if isJVMRunLang("javascript") {
		t.Fatal("JavaScript must not be classified as a JVM run language")
	}
}

func TestBunRuntimeKeepsFixedEnvironmentAndDefaultSandboxDenies(t *testing.T) {
	raw, err := os.ReadFile("sandbox_exec.go")
	if err != nil {
		t.Fatalf("read sandbox_exec.go: %v", err)
	}
	body := string(raw)
	for _, marker := range []string{
		`case "bun":`,
		`innerEnv = append(innerEnv, "BUN_RUNTIME_TRANSPILER_CACHE_PATH=0", "BUN_OPTIONS=")`,
		`allowUnixSockets := false`,
		`allowProcesses := false`,
		`AddressSpaceLimitBytes:   addressSpaceLimit`,
	} {
		if !strings.Contains(body, marker) {
			t.Fatalf("Bun runtime sandbox contract must contain %q", marker)
		}
	}
	for _, forbidden := range []string{
		`case "bun":\n\t\tallowUnixSockets = true`,
		`case "bun":\n\t\tallowProcesses = true`,
		`runtimeBase == "bun"`,
	} {
		if strings.Contains(body, forbidden) {
			t.Fatalf("Bun runtime unexpectedly receives sandbox privilege %q", forbidden)
		}
	}
}

func TestShellProcessOptInIsBoundToDedicatedImageAndRuntime(t *testing.T) {
	if shellSandboxThreadLimit != 64 {
		t.Fatalf("shellSandboxThreadLimit = %d, want 64", shellSandboxThreadLimit)
	}
	raw, err := os.ReadFile("sandbox_exec.go")
	if err != nil {
		t.Fatalf("read sandbox_exec.go: %v", err)
	}
	body := string(raw)
	for _, marker := range []string{
		`case "type-x", "ci-bash", "ci-posix-sh", "ci-zsh", "ci-fish":`,
		`runLang == "bash" && runtimeBase == "bash"`,
		`runLang == "posix-sh" && runtimeBase == "dash"`,
		`runLang == "zsh" && runtimeBase == "zsh"`,
		`runLang == "fish" && runtimeBase == "fish"`,
		`Reason: "shell runtime is outside the dedicated trusted image"`,
		`innerEnv = append(innerEnv, "BASH_ENV=/dev/null", "ENV=/dev/null")`,
		`innerEnv = append(innerEnv, "ZDOTDIR=/var/empty")`,
		`innerEnv = append(innerEnv, "XDG_CONFIG_HOME=/var/empty/.config", "XDG_DATA_HOME=/var/empty/.local/share")`,
		`if trustedShellRuntime {`,
		`threadLimit = shellSandboxThreadLimit`,
		`pidsMax := threadLimit + 16`,
		`case "bash", "dash", "zsh", "fish":`,
		`allowProcesses = trustedShellRuntime`,
		`AllowPositiveKillProbe:   trustedShellRuntime && runLang == "zsh"`,
	} {
		if !strings.Contains(body, marker) {
			t.Fatalf("shell sandbox policy must contain %q", marker)
		}
	}
}

func TestPowerShellCoreCLRExceptionStaysNarrow(t *testing.T) {
	raw, err := os.ReadFile("sandbox_exec.go")
	if err != nil {
		t.Fatalf("read sandbox_exec.go: %v", err)
	}
	body := string(raw)
	for _, marker := range []string{
		`isPowerShell := runLang == "powershell" && runtimeBase == "pwsh"`,
		`if isDotnet || isPowerShell {`,
		`disableAddressSpaceLimit := isDotnet || isPowerShell`,
		`allowMemfdCreate := isDotnet || isTLA || runtimeBase == "wasmtime"`,
		`AllowUnixSockets:         allowUnixSockets`,
		`AllowProcesses:           allowProcesses`,
		`AllowNumaPolicy:          isDotnet || isTLA`,
		`if strings.HasPrefix(innerEnv[i], "HOME=")`,
		`innerEnv[i] = "HOME=/var/empty"`,
		`"XDG_CONFIG_HOME=/var/empty/.config"`,
		`"XDG_DATA_HOME=/var/empty/.local/share"`,
		`"PSModulePath=/opt/microsoft/powershell/7/Modules"`,
		`"POWERSHELL_TELEMETRY_OPTOUT=1"`,
		`"POWERSHELL_UPDATECHECK=Off"`,
	} {
		if !strings.Contains(body, marker) {
			t.Fatalf("PowerShell sandbox policy must contain %q", marker)
		}
	}
	for _, forbidden := range []string{
		`allowMemfdCreate := isDotnet || isPowerShell`,
		`AllowNumaPolicy:          isDotnet || isPowerShell`,
		`AllowThreadSignals:       isPowerShell`,
		`allowUnixSockets = isPowerShell`,
		`allowProcesses = isPowerShell`,
		`case "pwsh":`,
	} {
		if strings.Contains(body, forbidden) {
			t.Fatalf("PowerShell sandbox policy unexpectedly contains %q", forbidden)
		}
	}
}

func TestFactorRuntimeGetsOnlyThreadSignalCompatibilityException(t *testing.T) {
	raw, err := os.ReadFile("sandbox_exec.go")
	if err != nil {
		t.Fatalf("read sandbox_exec.go: %v", err)
	}
	body := string(raw)
	for _, marker := range []string{`isFactor := runLang == "factor" && runtimeBase == "factor"`, `AllowProcesses:           allowProcesses`, `AllowThreadSignals:       isFactor`, `AllowMemfdCreate:         allowMemfdCreate`} {
		if !strings.Contains(body, marker) {
			t.Fatalf("Factor sandbox policy must contain %q", marker)
		}
	}
	for _, forbidden := range []string{`allowProcesses = isFactor`, `allowUnixSockets = isFactor`, `allowMemfdCreate := isDotnet || isTLA || isFactor`, `AllowNumaPolicy:          isFactor`} {
		if strings.Contains(body, forbidden) {
			t.Fatalf("Factor sandbox policy unexpectedly contains %q", forbidden)
		}
	}
}

func TestMLtonSelectionUsesDefaultNativeBinarySandbox(t *testing.T) {
	profile, ok := profiles.Resolve("MLTON")
	if !ok || profile.RunLang != "binary" {
		t.Fatalf("MLTON profile = %+v, found=%v", profile, ok)
	}
	raw, err := os.ReadFile("sandbox_exec.go")
	if err != nil {
		t.Fatalf("read sandbox_exec.go: %v", err)
	}
	for _, forbidden := range []string{"isMLton", `runLang == "mlton"`, `runtimeBase == "mlton"`} {
		if strings.Contains(string(raw), forbidden) {
			t.Fatalf("MLton unexpectedly receives a dedicated sandbox exception %q", forbidden)
		}
	}
}

func TestQuickJSRuntimeKeepsProcessAndSocketDeniesAndClassifiesEngineOOM(t *testing.T) {
	raw, err := os.ReadFile("sandbox_exec.go")
	if err != nil {
		t.Fatalf("read sandbox_exec.go: %v", err)
	}
	body := string(raw)
	for _, marker := range []string{
		`allowProcesses := false`,
		`allowUnixSockets := false`,
		`targetStarted && runtimeBase == "qjs"`,
		`bytes.Contains(result.Stderr, []byte("InternalError: out of memory"))`,
		`result.VerdictSource = "runtime_memory"`,
	} {
		if !strings.Contains(body, marker) {
			t.Fatalf("QuickJS sandbox policy must contain %q", marker)
		}
	}
}

func TestGNUPrologSelectionUsesDefaultNativeBinarySandbox(t *testing.T) {
	profile, ok := profiles.Resolve("GNU_PROLOG")
	if !ok || profile.RunLang != "binary" {
		t.Fatalf("GNU_PROLOG profile = %+v, found=%v", profile, ok)
	}
	raw, err := os.ReadFile("sandbox_exec.go")
	if err != nil {
		t.Fatalf("read sandbox_exec.go: %v", err)
	}
	for _, forbidden := range []string{"isGNUProlog", `runLang == "gnu-prolog"`, `runtimeBase == "gplc"`, `runtimeBase == "gprolog"`, `case "gplc":`, `case "gprolog":`} {
		if strings.Contains(string(raw), forbidden) {
			t.Fatalf("GNU Prolog unexpectedly receives a dedicated runtime sandbox exception %q", forbidden)
		}
	}
}

func TestSMLNJRunnerNeedsNoSandboxPrivilegeException(t *testing.T) {
	profile, ok := profiles.Resolve("SMLNJ")
	if !ok || profile.RunLang != "smlnj" {
		t.Fatalf("SMLNJ profile = %+v, found=%v", profile, ok)
	}
	raw, err := os.ReadFile("sandbox_exec.go")
	if err != nil {
		t.Fatalf("read sandbox_exec.go: %v", err)
	}
	for _, forbidden := range []string{"isSMLNJ", `runLang == "smlnj"`, `runtimeBase == "run.amd64-linux"`, `case "run.amd64-linux":`} {
		if strings.Contains(string(raw), forbidden) {
			t.Fatalf("SML/NJ unexpectedly receives a dedicated sandbox exception %q", forbidden)
		}
	}
	if !isPathWithinTrustedRoots("/opt/smlnj/bin/.run/run.amd64-linux", sandboxTrustedExecutableRoots()) {
		t.Fatal("direct SML/NJ runtime is outside the trusted executable roots")
	}
}

func TestFastWorkspaceScriptDoesNotInheritSandboxHelperVMSize(t *testing.T) {
	requireSandboxSupport(t)

	svc := New()
	for attempt := 1; attempt <= 100; attempt++ {
		resp := svc.Run(context.Background(), &model.RunRequest{
			Lang: "binary",
			Binaries: []model.Binary{{
				Name: "fast.sh",
				DataB64: b64(`#!/bin/sh
while IFS= read -r line; do
	printf 'seen:%s\n' "$line"
done
`),
				Mode: "exec",
			}},
			Stdin:          "ok\n",
			ExpectedStdout: "seen:ok\n",
			Limits:         model.Limits{TimeMs: 1000, MemoryMB: 128},
		}, Hooks{})
		if resp.Status != model.RunStatusAccepted {
			t.Fatalf("fast script attempt %d inherited helper accounting: %+v", attempt, resp)
		}
	}
}

func TestSandboxRunDoesNotChargeParentHeapToTargetMemory(t *testing.T) {
	requireSandboxSupport(t)

	// Cloud Run keeps the API server and its request payloads in the parent
	// process. The forked sandbox child briefly inherits those resident pages
	// before it execs the helper and target, but they are not target memory.
	parentHeap := make([]byte, 96<<20)
	for offset := 0; offset < len(parentHeap); offset += os.Getpagesize() {
		parentHeap[offset] = 1
	}

	resp := New().Run(context.Background(), &model.RunRequest{
		Lang: "binary",
		Binaries: []model.Binary{{
			Name:    "run.sh",
			DataB64: b64("#!/bin/sh\nprintf 'ok\\n'\n"),
			Mode:    "exec",
		}},
		EntryPoint:     "run.sh",
		ExpectedStdout: "ok\n",
		Limits:         model.Limits{TimeMs: 1000, MemoryMB: 64},
	}, Hooks{})
	runtime.KeepAlive(parentHeap)

	if resp.Status != model.RunStatusAccepted {
		t.Fatalf("target inherited parent memory accounting: %+v", resp)
	}
	if resp.MemoryKB > 64*1024 {
		t.Fatalf("target memory includes parent heap: %+v", resp)
	}
}

func TestRunBlocksForkForSubmittedTrustedRuntimeName(t *testing.T) {
	requireSandboxSupport(t)

	binary := buildCTestBinary(t, `
#include <errno.h>
#include <stdio.h>
#include <unistd.h>

int main(void) {
	pid_t child = fork();
	if (child == -1 && (errno == EPERM || errno == EACCES || errno == ENOSYS)) {
		puts("blocked");
		return 0;
	}
	if (child == 0) {
		_exit(0);
	}
	puts("forked");
	return 0;
}
`)
	resp := New().Run(context.Background(), &model.RunRequest{
		Lang: "binary",
		Binaries: []model.Binary{{
			Name:    "aonohako-tla-run",
			DataB64: binary,
			Mode:    "exec",
		}},
		ExpectedStdout: "blocked\n",
		Limits:         model.Limits{TimeMs: 1000, MemoryMB: 128},
	}, Hooks{})
	if resp.Status != model.RunStatusAccepted {
		t.Fatalf("submitted trusted-name binary bypassed process policy: %+v", resp)
	}
}

func TestEvaluateRunStatusRejectsTruncatedStdoutPrefix(t *testing.T) {
	req := &model.RunRequest{
		ExpectedStdout: "expected",
		Limits:         model.Limits{TimeMs: 1000, MemoryMB: 64, OutputBytes: len("expected")},
	}
	res := execResult{Status: "OK", Stdout: []byte("expected"), StdoutTruncated: true}

	status, score, reason, source := evaluateRunStatus(
		context.Background(),
		Workspace{},
		req,
		res,
		res.Stdout,
		"stdout",
		"",
		nil,
		config.DefaultRuntimeTuningConfig(),
		"",
		timing.CPUNormalizer{},
	)
	if status != model.RunStatusRE {
		t.Fatalf("status = %q, want %q", status, model.RunStatusRE)
	}
	if score != nil {
		t.Fatalf("score = %v, want nil", score)
	}
	if reason != "stdout exceeded output limit" {
		t.Fatalf("reason = %q, want stdout limit reason", reason)
	}
	if source != "stdout_limit" {
		t.Fatalf("source = %q, want stdout_limit", source)
	}
}

func TestRunSPJRejectsTruncatedScore(t *testing.T) {
	requireSandboxSupport(t)

	resp := New().Run(context.Background(), &model.RunRequest{
		Lang:     "python",
		Binaries: []model.Binary{{Name: "main.py", DataB64: b64("print('actual')\n")}},
		Limits:   model.Limits{TimeMs: 3000, MemoryMB: 128},
		SPJ: &model.SPJSpec{
			Binary:    &model.Binary{Name: "checker.py", DataB64: b64("#!/usr/bin/env python3\nprint('1garbage')\n")},
			Lang:      "python",
			EmitScore: true,
			Limits:    &model.Limits{TimeMs: 1000, MemoryMB: 128, OutputBytes: 1},
		},
	}, Hooks{})
	if resp.Status != model.RunStatusRE || resp.Reason != "spj failed: score output exceeded output limit" {
		t.Fatalf("truncated SPJ score must fail closed: %+v", resp)
	}
}

func TestInteractiveResponseDoesNotMaskResourceFailures(t *testing.T) {
	exitZero := 0
	req := &model.RunRequest{Limits: model.Limits{TimeMs: 100, MemoryMB: 64}}
	interactorReq := &model.RunRequest{Limits: model.Limits{TimeMs: 100, MemoryMB: 64}}

	tests := []struct {
		name          string
		contestantRes execResult
		interactorRes execResult
		wantStatus    string
		wantSource    string
	}{
		{
			name:          "contestant memory limit",
			contestantRes: execResult{Status: model.RunStatusMLE, VerdictSource: "memory_cgroup"},
			interactorRes: execResult{Status: "OK", ExitCode: &exitZero},
			wantStatus:    model.RunStatusMLE,
			wantSource:    "contestant:memory_cgroup",
		},
		{
			name:          "contestant workspace limit",
			contestantRes: execResult{Status: model.RunStatusWLE, VerdictSource: "workspace_bytes"},
			interactorRes: execResult{Status: "OK", ExitCode: &exitZero},
			wantStatus:    model.RunStatusWLE,
			wantSource:    "contestant:workspace_bytes",
		},
		{
			name:          "interactor final CPU limit",
			contestantRes: execResult{Status: "OK", ExitCode: &exitZero},
			interactorRes: execResult{Status: "OK", ExitCode: &exitZero, CPUTimeMs: 101},
			wantStatus:    model.RunStatusRE,
			wantSource:    "interactor:cpu_time_final",
		},
	}

	for _, tc := range tests {
		t.Run(tc.name, func(t *testing.T) {
			resp := interactiveResponse(req, interactorReq, tc.contestantRes, tc.interactorRes, 10, false, false)
			if resp.Status != tc.wantStatus || resp.VerdictSource != tc.wantSource {
				t.Fatalf("interactiveResponse() = %+v, want status %q source %q", resp, tc.wantStatus, tc.wantSource)
			}
		})
	}
}

func TestInteractiveZeroStderrCaptureDoesNotLeakOutputThroughReason(t *testing.T) {
	exitZero := 0
	stderrLimit := 0
	stderr := []byte(strings.Repeat("private diagnostic ", 128))
	req := &model.RunRequest{
		Limits:        model.Limits{TimeMs: 1000, MemoryMB: 64, OutputBytes: 4096},
		CaptureLimits: &model.CaptureLimits{StderrBytes: &stderrLimit},
	}
	interactorReq := &model.RunRequest{
		Limits:        req.Limits,
		CaptureLimits: req.CaptureLimits,
	}

	for _, tc := range []struct {
		name       string
		exitCode   int
		wantStatus string
		wantReason string
	}{
		{name: "wrong answer", exitCode: 4, wantStatus: model.RunStatusWA, wantReason: "wrong answer"},
		{name: "interactor error", exitCode: 3, wantStatus: model.RunStatusRE, wantReason: "interactor failed"},
	} {
		t.Run(tc.name, func(t *testing.T) {
			resp := interactiveResponse(
				req,
				interactorReq,
				execResult{Status: "OK", ExitCode: &exitZero},
				execResult{Status: "OK", ExitCode: &tc.exitCode, Stderr: stderr},
				10,
				false,
				false,
			)

			if resp.Status != tc.wantStatus || resp.Reason != tc.wantReason {
				t.Fatalf("interactive response = %+v, want status %q reason %q", resp, tc.wantStatus, tc.wantReason)
			}
			if resp.Stderr != "" || !resp.StderrTruncated {
				t.Fatalf("top-level stderr = %q truncated=%v, want empty and truncated", resp.Stderr, resp.StderrTruncated)
			}
			for _, step := range resp.Steps {
				if step.Stderr != "" {
					t.Fatalf("step %q leaked stderr: %q", step.ID, step.Stderr)
				}
			}
			if strings.Contains(resp.Reason, "private diagnostic") {
				t.Fatalf("reason leaked stderr: %q", resp.Reason)
			}
		})
	}
}

func TestRunInteractiveEnforcesInteractorWallLimit(t *testing.T) {
	requireSandboxSupport(t)

	started := time.Now()
	resp := New().Run(context.Background(), &model.RunRequest{
		Lang:     "python",
		Binaries: []model.Binary{{Name: "main.py", DataB64: b64("import time\ntime.sleep(10)\n")}},
		Interactor: &model.InteractorSpec{
			Lang:     "python",
			Binaries: []model.Binary{{Name: "interactor.py", DataB64: b64("import time\ntime.sleep(0.5)\n")}},
			// Explicit wall limit preserves strict timeout tests despite
			// the larger default allowance for interactive sessions.
			Limits: &model.Limits{TimeMs: 50, WallTimeMs: 50, MemoryMB: 128},
		},
		Limits: model.Limits{TimeMs: 3000, MemoryMB: 128},
	}, Hooks{})
	if resp.Status != model.RunStatusRE || resp.VerdictSource != "interactor:wall_time" {
		t.Fatalf("interactor wall limit must fail the run: %+v", resp)
	}
	if elapsed := time.Since(started); elapsed > time.Second {
		t.Fatalf("interactor wall limit took %s, want under 1s", elapsed)
	}
}

func TestStreamImageEventsRetainsEventsBeyondPerReadLimit(t *testing.T) {
	workDir := t.TempDir()
	ws, err := prepareWorkspaceDirs(workDir)
	if err != nil {
		t.Fatalf("prepareWorkspaceDirs: %v", err)
	}
	imgPath := filepath.Join(workDir, "__img__", "images.jsonl")
	if err := os.MkdirAll(filepath.Dir(imgPath), 0o755); err != nil {
		t.Fatalf("mkdir image directory: %v", err)
	}

	ctx, cancel := context.WithCancel(context.Background())
	defer cancel()
	var mu sync.Mutex
	events := make([]string, 0, maxImageEventsPerRead+1)
	done := make(chan struct{})
	go func() {
		streamImageEvents(ctx, ws, "__img__/images.jsonl", func(_ string, b64 string, _ int64) {
			mu.Lock()
			events = append(events, b64)
			mu.Unlock()
		})
		close(done)
	}()

	var payload string
	for i := 0; i < maxImageEventsPerRead+1; i++ {
		payload += fmt.Sprintf("{\"mime\":\"image/png\",\"b64\":\"%d\",\"ts\":%d}\n", i, i+1)
	}
	if err := os.WriteFile(imgPath, []byte(payload), 0o644); err != nil {
		t.Fatalf("write image events: %v", err)
	}

	deadline := time.Now().Add(time.Second)
	for time.Now().Before(deadline) {
		mu.Lock()
		count := len(events)
		mu.Unlock()
		if count == maxImageEventsPerRead+1 {
			cancel()
			<-done
			return
		}
		time.Sleep(20 * time.Millisecond)
	}
	cancel()
	<-done
	mu.Lock()
	defer mu.Unlock()
	t.Fatalf("emitted %d image events, want %d: %v", len(events), maxImageEventsPerRead+1, events)
}

func TestStreamImageEventsFlushesFinalUnterminatedEvent(t *testing.T) {
	workDir := t.TempDir()
	ws, err := prepareWorkspaceDirs(workDir)
	if err != nil {
		t.Fatalf("prepareWorkspaceDirs: %v", err)
	}
	imgPath := filepath.Join(workDir, "__img__", "images.jsonl")
	if err := os.MkdirAll(filepath.Dir(imgPath), 0o755); err != nil {
		t.Fatalf("mkdir image directory: %v", err)
	}

	ctx, cancel := context.WithCancel(context.Background())
	var mu sync.Mutex
	events := make([]string, 0, 1)
	done := make(chan struct{})
	go func() {
		streamImageEvents(ctx, ws, "__img__/images.jsonl", func(_ string, b64 string, _ int64) {
			mu.Lock()
			events = append(events, b64)
			mu.Unlock()
		})
		close(done)
	}()

	if err := os.WriteFile(imgPath, []byte(`{"mime":"image/png","b64":"final","ts":1}`), 0o644); err != nil {
		t.Fatalf("write final image event: %v", err)
	}
	time.Sleep(150 * time.Millisecond)
	cancel()
	<-done

	mu.Lock()
	defer mu.Unlock()
	if len(events) != 1 || events[0] != "final" {
		t.Fatalf("final image events = %v, want [final]", events)
	}
}

func TestSandboxTargetSynchronizationWaitsForExecTransition(t *testing.T) {
	raw, err := os.ReadFile("sandbox_exec.go")
	if err != nil {
		t.Fatalf("read sandbox_exec.go: %v", err)
	}
	body := string(raw)
	ready := strings.Index(body, "case err := <-readyCh:")
	processBaseline := strings.Index(body, "if baselineNs, err := timing.ProcessCPUTimeNs")
	release := strings.Index(body, "targetReleaseWrite.Write")
	execTransition := strings.Index(body, "case err := <-targetExecCh:")
	targetAccounting := strings.Index(body, "targetStarted := true")
	if ready < 0 || processBaseline < 0 || release < 0 || execTransition < 0 || targetAccounting < 0 {
		t.Fatalf("sandbox_exec.go is missing target synchronization anchors")
	}
	if !(ready < processBaseline && processBaseline < release && release < execTransition && execTransition < targetAccounting) {
		t.Fatalf("baselines must precede target release and accounting must wait for the exec transition")
	}
	baselineBlock := body[processBaseline:release]
	if !strings.Contains(baselineBlock, `else if runGroup.Path == ""`) ||
		!strings.Contains(baselineBlock, "sandbox CPU baseline capture failed") {
		t.Fatalf("no-cgroup execution must fail closed when the CPU baseline cannot be captured")
	}
	if !strings.Contains(baselineBlock, "cgroupLimitBaseline = stats") || !strings.Contains(baselineBlock, "cgroupCPUBaseline = stats") ||
		strings.Contains(body[:ready], "cgroupCPUBaseline = stats") {
		t.Fatalf("only the ready-to-release snapshot can serve as the target's cgroup CPU baseline")
	}
	if !strings.Contains(baselineBlock, "targetReadyRead.Read") {
		t.Fatalf("parent must prepare to observe the close-on-exec transition before target release")
	}
	if strings.Contains(body, `os.Readlink(fmt.Sprintf("/proc/%d/exe"`) || strings.Contains(body, "targetStartGraceDeadline") {
		t.Fatalf("target start must not depend on procfs polling or a grace timeout")
	}
	finalStart := strings.Index(body, "result.MemoryKB = maxRSSKB")
	finalEnd := strings.Index(body, "if result.Status == \"OK\" {\n\t\tusage, err := workspacequota.Scan")
	if finalStart < 0 || finalEnd <= finalStart {
		t.Fatalf("could not locate final cgroup accounting block")
	}
	finalAccounting := body[finalStart:finalEnd]
	const cgroupDelta = "stats.CPUTimeSinceNs(cgroupCPUBaseline)"
	if !strings.Contains(body[targetAccounting:finalStart], cgroupDelta) || !strings.Contains(finalAccounting, cgroupDelta) {
		t.Fatalf("cgroup watchdog and final accounting must both subtract the target-ready baseline")
	}
	if strings.Contains(finalAccounting, "targetStarted && result.Status == \"OK\"") {
		t.Fatalf("final cgroup events must be checked even when a fast target exits before polling detects it")
	}
	if !strings.Contains(finalAccounting, "cgroupLimitBreachSince(stats, cgroupLimitBaseline, cgroupLimitBaselineSet)") {
		t.Fatalf("final cgroup accounting must compare events to the captured baseline")
	}
	if !strings.Contains(finalAccounting, "stats.MemoryPeakBytes") || !strings.Contains(finalAccounting, "result.MemoryKB = peakKB") {
		t.Fatalf("final cgroup accounting must report aggregate memory.peak")
	}
	processAccounting := body[finalEnd:]
	if strings.Contains(processAccounting, "result.MemoryKB =") {
		t.Fatalf("no-cgroup accounting must not charge pre-exec parent/helper RSS to the target")
	}
	if !strings.Contains(body[:ready], "sandbox.ReadTargetReady(targetReadyRead, standardProfile)") ||
		!strings.Contains(body, "RusageBaselineNs:       ready.TotalNs,") ||
		!strings.Contains(processAccounting, "finalizeWaitCPUTime(&result, usageCPUNs, true)") ||
		!strings.Contains(body, "cpuTimeAfterBaseline(usageNs, result.CPUAccounting.RusageBaselineNs, available)") ||
		strings.Contains(processAccounting, "usageCPUNs - cpuBaselineNs") {
		t.Fatalf("no-cgroup accounting must finalize precise target CPU from wait usage minus a matching rusage baseline")
	}
	watchdogStart := strings.Index(body, "if targetStarted && cpuBaselineSet {\n\t\t\t\tif usageNs, err := timing.ProcessCPUTimeNs")
	watchdogEnd := strings.Index(body, "if targetStarted && result.Status == \"OK\" && (lastWorkspaceScan.IsZero()")
	if watchdogStart < 0 || watchdogEnd <= watchdogStart {
		t.Fatalf("could not locate no-cgroup watchdog accounting")
	}
	if strings.Contains(body[watchdogStart:watchdogEnd], "continue") {
		t.Fatalf("CPU baseline underflow must not skip unrelated watchdog checks")
	}
}
