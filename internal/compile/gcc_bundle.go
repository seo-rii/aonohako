package compile

import (
	"context"
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"regexp"
	"strings"

	"aonohako/internal/cpupolicy"
	"aonohako/internal/model"
	"aonohako/internal/util"
)

// A browser GCC bundle (wasm-llvm's gcc-x86_64-linux-gnu bundle, driven by
// @wasm-idle/gcc) compiles a submission in the contestant's browser with
// WebAssembly builds of cc1/cc1plus, as and ld. scripts/install_gcc_bundle_twin.sh
// installs the same tools as native executables together with the bundle's
// sysroot. This file drives that twin with the argv the browser uses, so both
// sides write the same executable.

const (
	// GCCBundleCapability is advertised by workers that have a twin installed.
	GCCBundleCapability = "gcc-bundle-v1"

	gccBundleKind        = "aonohako-gcc-bundle-twin"
	gccBundleTarget      = "x86_64-linux-gnu"
	gccBundleSysroot     = "/sysroot"
	gccBundleWorkspace   = "/workspace"
	gccBundleTemp        = "/tmp"
	gccBundleDefine      = "ONLINE_JUDGE=1"
	gccBundleOptimize    = "2"
	gccBundleMaxExtraTUs = 63
)

// Variable so tests can point at a fixture.
var gccBundleToolchainPath = "/opt/aonohako/gcc-bundle/toolchain.json"

var (
	gccBundleSHA256Pattern  = regexp.MustCompile(`^[0-9a-f]{64}$`)
	gccBundleVersionPattern = regexp.MustCompile(`^[0-9]+\.[0-9]+\.[0-9]+$`)
)

type GCCBundleTool struct {
	Path   string `json:"path"`
	SHA256 string `json:"sha256"`
}

// GCCBundleToolchain is the install record written by install_gcc_bundle_twin.sh.
type GCCBundleToolchain struct {
	SchemaVersion   int                      `json:"schemaVersion"`
	Kind            string                   `json:"kind"`
	ManifestSHA256  string                   `json:"manifestSha256"`
	Target          string                   `json:"target"`
	CompilerVersion string                   `json:"compilerVersion"`
	BinutilsVersion string                   `json:"binutilsVersion"`
	SysrootPath     string                   `json:"sysrootPath"`
	SysrootSHA256   string                   `json:"sysrootSha256"`
	GCCInstallation string                   `json:"gccInstallation"`
	ResourceDir     string                   `json:"resourceDir"`
	Tools           map[string]GCCBundleTool `json:"tools"`
}

// LoadGCCBundleToolchain reads the installed twin, if any. A missing record
// returns an error satisfying os.IsNotExist.
func LoadGCCBundleToolchain() (GCCBundleToolchain, error) {
	raw, err := os.ReadFile(gccBundleToolchainPath)
	if err != nil {
		return GCCBundleToolchain{}, err
	}
	var toolchain GCCBundleToolchain
	if err := json.Unmarshal(raw, &toolchain); err != nil {
		return GCCBundleToolchain{}, fmt.Errorf("invalid GCC bundle toolchain record: %w", err)
	}
	underSysroot := func(path string) bool {
		return filepath.Clean(path) == path && strings.HasPrefix(path, gccBundleSysroot+"/")
	}
	if toolchain.SchemaVersion != 1 || toolchain.Kind != gccBundleKind || toolchain.Target != gccBundleTarget ||
		!gccBundleSHA256Pattern.MatchString(toolchain.ManifestSHA256) ||
		!gccBundleVersionPattern.MatchString(toolchain.CompilerVersion) ||
		toolchain.SysrootPath != gccBundleSysroot ||
		!underSysroot(toolchain.GCCInstallation) || !underSysroot(toolchain.ResourceDir) {
		return GCCBundleToolchain{}, fmt.Errorf("unsupported GCC bundle toolchain record")
	}
	for _, tool := range []string{"cc1", "cc1plus", "as", "ld"} {
		if path := toolchain.Tools[tool].Path; !filepath.IsAbs(path) || filepath.Clean(path) != path {
			return GCCBundleToolchain{}, fmt.Errorf("unsupported GCC bundle toolchain record: tool %s", tool)
		}
	}
	return toolchain, nil
}

// ValidateGCCBundleRequest is shared by HTTP admission and local compilation.
func ValidateGCCBundleRequest(lang, manifestSHA256 string, features []cpupolicy.Feature) error {
	if manifestSHA256 == "" {
		return nil
	}
	if !gccBundleSHA256Pattern.MatchString(manifestSHA256) {
		return fmt.Errorf("invalid gcc_bundle_manifest_sha256: expected 64 lowercase hexadecimal digits")
	}
	profile, ok := resolveProfile(lang)
	if !ok || (profile.CompileKind != "c" && profile.CompileKind != "cpp") {
		return fmt.Errorf("gcc_bundle_manifest_sha256 requires a C or C++ compile request")
	}
	// The CPU policy adds code generation flags the browser plan does not have.
	if len(features) != 0 {
		return fmt.Errorf("gcc_bundle_manifest_sha256 cannot be combined with disallowed_cpu_features")
	}
	return nil
}

type gccBundleStage struct {
	Tool string
	Argv []string
}

// gccBundlePlan mirrors gccCompilePlan in wasm-idle's packages/gcc/src/plan.ts
// for an executable built from ordinary (not preprocessed) sources with
// optimization 2, the x86-64 CPU profile, the single ONLINE_JUDGE=1 definition
// and no project include directories. Paths are the browser's: the primary
// unit is /workspace/main.c or /workspace/main.cpp, outputs live in /tmp.
// Any change to that plan must be made here as well; the test vectors in
// testdata/gcc_bundle_plan_vectors.json are produced by plan.ts itself.
func gccBundlePlan(toolchain GCCBundleToolchain, language, standard string, extraUnits []string, sysrootHas func(string) bool) []gccBundleStage {
	gcc := toolchain.GCCInstallation
	lib := gccBundleSysroot + "/usr/lib/" + gccBundleTarget
	major, _, _ := strings.Cut(toolchain.CompilerVersion, ".")

	frontEnd := []string{
		"-quiet", "-m64", "-march=x86-64", "-mtune=generic", "-O" + gccBundleOptimize, "-std=" + standard,
		"-fno-pie", "-fasynchronous-unwind-tables", "-fdiagnostics-color=never", "-D" + gccBundleDefine,
	}
	tool := "cc1"
	if language == "cpp" {
		tool = "cc1plus"
		frontEnd = append(frontEnd, "-fexceptions")
	}
	if !sysrootHas(gccBundleSysroot + "/usr/include/stdc-predef.h") {
		frontEnd = append(frontEnd, "-nostdinc")
	}
	frontEnd = append(frontEnd, "-isysroot", toolchain.SysrootPath)
	var includes []string
	if language == "cpp" {
		frontEnd = append(frontEnd, "-D_GNU_SOURCE")
		includes = append(includes,
			gccBundleSysroot+"/usr/include/c++/"+major,
			gccBundleSysroot+"/usr/include/"+gccBundleTarget+"/c++/"+major,
			gccBundleSysroot+"/usr/include/c++/"+major+"/backward",
		)
	}
	includes = append(includes,
		toolchain.ResourceDir,
		gcc+"/include-fixed",
		gccBundleSysroot+"/usr/include/"+gccBundleTarget,
		gccBundleSysroot+"/usr/include",
	)
	for _, include := range includes {
		frontEnd = append(frontEnd, "-isystem", include)
	}

	mainUnit := "main.c"
	if language == "cpp" {
		mainUnit = "main.cpp"
	}
	var stages []gccBundleStage
	var objects []string
	for index, unit := range append([]string{mainUnit}, extraUnits...) {
		stem := "program"
		if index > 0 {
			stem = fmt.Sprintf("program.%d", index)
		}
		assembly := gccBundleTemp + "/" + stem + ".s"
		object := gccBundleTemp + "/" + stem + ".o"
		argv := append(append([]string{}, frontEnd...), gccBundleWorkspace+"/"+unit, "-o", assembly)
		stages = append(stages,
			gccBundleStage{Tool: tool, Argv: argv},
			gccBundleStage{Tool: "as", Argv: []string{"--64", "-o", object, assembly}},
		)
		objects = append(objects, object)
	}

	link := []string{
		"-m", "elf_x86_64", "--sysroot=" + gccBundleSysroot, "-static", "-o", gccBundleTemp + "/program.elf",
		lib + "/crt1.o", lib + "/crti.o", gcc + "/crtbeginT.o",
		"-L" + gcc, "-L" + lib, "-L" + gccBundleSysroot + "/lib/" + gccBundleTarget,
	}
	link = append(link, objects...)
	link = append(link, "--start-group")
	if language == "cpp" {
		link = append(link, "-lstdc++")
		if sysrootHas(gcc + "/libstdc++exp.a") {
			link = append(link, "-lstdc++exp")
		}
		if sysrootHas(gcc + "/libstdc++fs.a") {
			link = append(link, "-lstdc++fs")
		}
	}
	link = append(link, "-lm")
	if sysrootHas(lib+"/libresolv.a") || sysrootHas(gccBundleSysroot+"/lib/"+gccBundleTarget+"/libresolv.a") {
		link = append(link, "-lresolv")
	}
	if sysrootHas(gcc + "/libatomic.a") {
		link = append(link, "-latomic")
	}
	link = append(link, "-lgcc", "-lgcc_eh", "-lc", "--end-group", gcc+"/crtend.o", lib+"/crtn.o")
	return append(stages, gccBundleStage{Tool: "ld", Argv: link})
}

// gccBundleReserved reports whether a workspace path collides with a name the
// plan owns. plan.ts reserves these by first path segment.
func gccBundleReserved(path string, extraUnits int) bool {
	first, _, _ := strings.Cut(filepath.ToSlash(path), "/")
	switch first {
	case "main.c", "main.cpp", "main.i", "main.ii", "program.s", "program.o", "program.elf":
		return true
	}
	for index := 1; index <= extraUnits; index++ {
		if first == fmt.Sprintf("program.%d.s", index) || first == fmt.Sprintf("program.%d.o", index) {
			return true
		}
	}
	return false
}

func gccBundleUnavailable(reason string) model.CompileResponse {
	return model.CompileResponse{Status: model.CompileStatusInvalid, Reason: reason, ReasonCode: "gcc_bundle_unavailable"}
}

func (c nativeCompiler) compileWithGCCBundle(ctx context.Context, job CompileJob) model.CompileResponse {
	request := job.Request
	if err := ValidateGCCBundleRequest(request.Lang, request.GCCBundleManifestSHA256, request.DisallowedCPUFeatures); err != nil {
		return model.CompileResponse{Status: model.CompileStatusInvalid, Reason: err.Error()}
	}
	language := job.Profile.CompileKind
	toolchain, err := LoadGCCBundleToolchain()
	if os.IsNotExist(err) {
		return gccBundleUnavailable("gcc_bundle_manifest_sha256: this worker has no GCC bundle toolchain installed")
	}
	if err != nil {
		return model.CompileResponse{Status: model.CompileStatusInternal, Reason: err.Error()}
	}
	if toolchain.ManifestSHA256 != request.GCCBundleManifestSHA256 {
		return gccBundleUnavailable("gcc_bundle_manifest_sha256: this worker has GCC bundle " + toolchain.ManifestSHA256 + " installed")
	}

	// Same translation units as the compiler driver path: every source with
	// one of this language's extensions, headers excluded, in request order.
	unitExts := make(map[string]struct{}, len(c.exts))
	for _, ext := range c.exts {
		if ext != ".h" && ext != ".hpp" {
			unitExts[ext] = struct{}{}
		}
	}
	paths := make([]string, 0, len(request.Sources))
	var units []string
	for _, source := range request.Sources {
		clean, err := util.ValidateRelativePath(source.Name)
		if err != nil {
			return model.CompileResponse{Status: model.CompileStatusInvalid, Reason: err.Error()}
		}
		paths = append(paths, clean)
		if _, ok := unitExts[strings.ToLower(filepath.Ext(clean))]; ok {
			units = append(units, clean)
		}
	}
	if len(units) == 0 {
		return model.CompileResponse{Status: model.CompileStatusInvalid, Reason: "no compilable sources"}
	}
	// The browser compiles the primary unit as main.c/main.cpp and every other
	// unit under its submitted path, in the order they were listed.
	primary := units[0]
	if entryPoint, err := util.ValidateRelativePath(request.EntryPoint); err == nil {
		for _, unit := range units {
			if unit == entryPoint {
				primary = unit
				break
			}
		}
	}
	extraUnits := make([]string, 0, len(units)-1)
	for _, unit := range units {
		if unit != primary {
			extraUnits = append(extraUnits, filepath.ToSlash(unit))
		}
	}
	if len(extraUnits) > gccBundleMaxExtraTUs {
		return model.CompileResponse{Status: model.CompileStatusInvalid, Reason: fmt.Sprintf("a GCC bundle compile supports at most %d additional translation units", gccBundleMaxExtraTUs)}
	}
	mainUnit := "main.c"
	if language == "cpp" {
		mainUnit = "main.cpp"
	}

	// The job directory itself stands in for the browser's /workspace: the
	// tools run with it as their working directory there as well. Only the
	// primary unit moves, to the name the browser gives it. Stage outputs,
	// which the browser keeps in /tmp, go to a private directory.
	workspace := job.WorkDir
	if strings.Contains(workspace, "=") {
		return model.CompileResponse{Status: model.CompileStatusInternal, Reason: "GCC bundle workspace path is not mappable"}
	}
	for _, clean := range paths {
		if clean != primary && gccBundleReserved(clean, len(extraUnits)) {
			return model.CompileResponse{Status: model.CompileStatusInvalid, Reason: "source path is reserved in a GCC bundle workspace: " + clean}
		}
	}
	if primary != mainUnit {
		if err := os.Rename(filepath.Join(workspace, primary), filepath.Join(workspace, mainUnit)); err != nil {
			return model.CompileResponse{Status: model.CompileStatusInternal, Reason: "GCC bundle workspace preparation failed"}
		}
	}
	output, err := os.MkdirTemp(workspace, ".gcc-bundle-*")
	if err != nil {
		return model.CompileResponse{Status: model.CompileStatusInternal, Reason: "GCC bundle workspace preparation failed"}
	}
	defer os.RemoveAll(output)

	sysrootHas := func(path string) bool {
		info, err := os.Lstat(path)
		return err == nil && info.Mode().IsRegular()
	}
	runner := job.Runner
	if runner == nil {
		runner = sandboxCommandRunner{}
	}
	// Diagnostics name the browser's paths, as they would there.
	browserPaths := strings.NewReplacer(output, gccBundleTemp, workspace, gccBundleWorkspace)
	response := model.CompileResponse{Status: model.CompileStatusOK}
	appendOutput := func(current, next string) string {
		remaining := compileOutputCaptureBytes + 1 - len(current)
		if remaining <= 0 {
			return current
		}
		next = browserPaths.Replace(next)
		if len(next) > remaining {
			next = next[:remaining]
		}
		return current + next
	}
	for _, stage := range gccBundlePlan(toolchain, language, job.Profile.CompileStd, extraUnits, sysrootHas) {
		args := make([]string, 0, len(stage.Argv)+1)
		for _, arg := range stage.Argv {
			switch {
			case strings.HasPrefix(arg, gccBundleWorkspace+"/"):
				arg = filepath.Join(workspace, strings.TrimPrefix(arg, gccBundleWorkspace+"/"))
			case strings.HasPrefix(arg, gccBundleTemp+"/"):
				arg = filepath.Join(output, strings.TrimPrefix(arg, gccBundleTemp+"/"))
			}
			args = append(args, arg)
		}
		if stage.Tool == "cc1" || stage.Tool == "cc1plus" {
			// Without this the compiler would embed the request-specific
			// directory wherever a program uses __FILE__, assert or
			// std::source_location.
			args = append(args, "-ffile-prefix-map="+workspace+"="+gccBundleWorkspace)
		}
		result := runner.Run(ctx, job.WorkDir, toolchain.Tools[stage.Tool].Path, args, nil)
		response.Stdout = appendOutput(response.Stdout, result.Stdout)
		response.Stderr = appendOutput(response.Stderr, result.Stderr)
		response.Status = result.Status
		response.Reason = result.Reason
		if result.Status != model.CompileStatusOK {
			return response
		}
	}
	relative, err := filepath.Rel(job.WorkDir, filepath.Join(output, "program.elf"))
	if err != nil {
		return model.CompileResponse{Status: model.CompileStatusInternal, Reason: "GCC bundle artifact path failed"}
	}
	response.Artifacts, err = readSingleArtifact(job.WorkDir, relative, job.Target, "exec")
	if err != nil {
		response.Status = model.CompileStatusInternal
		response.Reason = err.Error()
	}
	return response
}
