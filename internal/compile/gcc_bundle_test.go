package compile

import (
	"context"
	"crypto/sha256"
	"encoding/base64"
	"encoding/hex"
	"encoding/json"
	"os"
	"path/filepath"
	"slices"
	"strings"
	"testing"
	"time"

	"aonohako/internal/cpupolicy"
	"aonohako/internal/gccbundletest"
	"aonohako/internal/model"
)

const gccBundleFixtureManifest = "b241298ff39c2d8b9fa572062b5f4c21863f6ff7bbd2b6b61809c2e2748cc5f3"

func gccBundleFixtureToolchain() GCCBundleToolchain {
	return GCCBundleToolchain{
		SchemaVersion:   1,
		Kind:            gccBundleKind,
		ManifestSHA256:  gccBundleFixtureManifest,
		Target:          gccBundleTarget,
		CompilerVersion: "16.2.0",
		BinutilsVersion: "2.42",
		SysrootPath:     "/sysroot",
		SysrootSHA256:   strings.Repeat("c", 64),
		GCCInstallation: "/sysroot/usr/lib/gcc/x86_64-linux-gnu/16",
		ResourceDir:     "/sysroot/usr/lib/gcc/x86_64-linux-gnu/16/include",
		Tools: map[string]GCCBundleTool{
			"cc1":     {Path: "/opt/aonohako/gcc-bundle/bin/cc1"},
			"cc1plus": {Path: "/opt/aonohako/gcc-bundle/bin/cc1plus"},
			"as":      {Path: "/opt/aonohako/gcc-bundle/bin/as"},
			"ld":      {Path: "/opt/aonohako/gcc-bundle/bin/ld"},
		},
	}
}

func installGCCBundleFixture(t *testing.T, toolchain GCCBundleToolchain) {
	t.Helper()
	raw, err := json.Marshal(toolchain)
	if err != nil {
		t.Fatal(err)
	}
	path := filepath.Join(t.TempDir(), "toolchain.json")
	if err := os.WriteFile(path, raw, 0o644); err != nil {
		t.Fatal(err)
	}
	previous := gccBundleToolchainPath
	gccBundleToolchainPath = path
	t.Cleanup(func() { gccBundleToolchainPath = previous })
}

// The vectors are the output of wasm-idle's gccCompilePlan itself, so this
// fails whenever the Go planner and the browser plan would disagree on argv.
func TestGCCBundlePlanMatchesBrowserPlan(t *testing.T) {
	raw, err := os.ReadFile(filepath.Join("testdata", "gcc_bundle_plan_vectors.json"))
	if err != nil {
		t.Fatal(err)
	}
	var vectors struct {
		Cases []struct {
			Name       string   `json:"name"`
			Language   string   `json:"language"`
			Standard   string   `json:"standard"`
			ExtraUnits []string `json:"extraUnits"`
			Sysroot    string   `json:"sysroot"`
			Stages     []struct {
				Tool string   `json:"tool"`
				Argv []string `json:"argv"`
			} `json:"stages"`
		} `json:"cases"`
	}
	if err := json.Unmarshal(raw, &vectors); err != nil {
		t.Fatal(err)
	}
	if len(vectors.Cases) == 0 {
		t.Fatal("no plan vectors")
	}
	for _, tc := range vectors.Cases {
		t.Run(tc.Name, func(t *testing.T) {
			// A "bare" sysroot has none of the optional files the plan probes.
			sysrootHas := func(string) bool { return tc.Sysroot == "full" }
			stages := gccBundlePlan(gccBundleFixtureToolchain(), tc.Language, tc.Standard, tc.ExtraUnits, sysrootHas)
			if len(stages) != len(tc.Stages) {
				t.Fatalf("stage count = %d, want %d", len(stages), len(tc.Stages))
			}
			for i, want := range tc.Stages {
				if stages[i].Tool != want.Tool || !slices.Equal(stages[i].Argv, want.Argv) {
					t.Fatalf("stage %d = %s %q\nwant %s %q", i, stages[i].Tool, stages[i].Argv, want.Tool, want.Argv)
				}
			}
		})
	}
}

func TestValidateGCCBundleRequest(t *testing.T) {
	valid := gccBundleFixtureManifest
	for _, tc := range []struct {
		name, lang, manifest string
		features             []cpupolicy.Feature
		wantErr              string
	}{
		{name: "absent", lang: "PYTHON3"},
		{name: "c", lang: "C11", manifest: valid},
		{name: "cpp", lang: "CPP20", manifest: valid},
		{name: "short", lang: "CPP17", manifest: valid[:63], wantErr: "64 lowercase hexadecimal"},
		{name: "uppercase", lang: "CPP17", manifest: strings.ToUpper(valid), wantErr: "64 lowercase hexadecimal"},
		{name: "other language", lang: "PYTHON3", manifest: valid, wantErr: "requires a C or C++"},
		{name: "assembly", lang: "ASM", manifest: valid, wantErr: "requires a C or C++"},
		{name: "cpu policy", lang: "CPP17", manifest: valid, features: []cpupolicy.Feature{cpupolicy.AVX}, wantErr: "disallowed_cpu_features"},
	} {
		t.Run(tc.name, func(t *testing.T) {
			err := ValidateGCCBundleRequest(tc.lang, tc.manifest, tc.features)
			if tc.wantErr == "" {
				if err != nil {
					t.Fatalf("unexpected error: %v", err)
				}
				return
			}
			if err == nil || !strings.Contains(err.Error(), tc.wantErr) {
				t.Fatalf("error = %v, want %q", err, tc.wantErr)
			}
		})
	}
	response := New().Run(context.Background(), &model.CompileRequest{
		Lang:                    "PYTHON3",
		Sources:                 []model.Source{{Name: "Main.py", DataB64: b64String("print(1)\n")}},
		GCCBundleManifestSHA256: valid,
	})
	if response.Status != model.CompileStatusInvalid || !strings.Contains(response.Reason, "requires a C or C++") {
		t.Fatalf("service accepted a GCC bundle request for another language: %+v", response)
	}
}

type gccBundleRecordingRunner struct {
	t        *testing.T
	commands []recordedCommand
	stderr   func(bin string, args []string) string
	fail     string
}

func (r *gccBundleRecordingRunner) Run(_ context.Context, workDir, bin string, args, env []string) CommandResult {
	r.t.Helper()
	r.commands = append(r.commands, recordedCommand{workDir: workDir, bin: bin, args: slices.Clone(args), env: slices.Clone(env)})
	result := CommandResult{Status: model.CompileStatusOK}
	if r.stderr != nil {
		result.Stderr = r.stderr(bin, args)
	}
	if filepath.Base(bin) == r.fail {
		result.Status, result.Reason = model.CompileStatusCompileError, "sandbox command exited with code 1"
		return result
	}
	if output := slices.Index(args, "-o"); output >= 0 {
		if err := os.WriteFile(args[output+1], []byte(filepath.Base(bin)+" output"), 0o755); err != nil {
			r.t.Fatal(err)
		}
	}
	return result
}

func gccBundleJob(t *testing.T, lang, entryPoint string, sources []model.Source, runner CommandRunner) (CompileJob, Compiler) {
	t.Helper()
	workDir := t.TempDir()
	if err := materializeSources(workDir, sources); err != nil {
		t.Fatal(err)
	}
	profile, ok := resolveProfile(lang)
	if !ok {
		t.Fatalf("profile %s missing", lang)
	}
	return CompileJob{
		WorkDir: workDir, Target: "Main", Profile: profile, Runner: runner,
		Request: &model.CompileRequest{Lang: lang, Sources: sources, EntryPoint: entryPoint, GCCBundleManifestSHA256: gccBundleFixtureManifest},
	}, compileRegistry[profile.CompileKind]
}

func TestGCCBundleCompileUsesBrowserWorkspaceLayout(t *testing.T) {
	installGCCBundleFixture(t, gccBundleFixtureToolchain())
	runner := &gccBundleRecordingRunner{t: t}
	runner.stderr = func(bin string, args []string) string {
		if filepath.Base(bin) != "cc1plus" {
			return ""
		}
		source := args[slices.Index(args, "-o")-1]
		return source + ":3:1: warning: fixture\n" + args[slices.Index(args, "-o")+1] + ": note\n"
	}
	sources := []model.Source{
		{Name: "grader.cpp", DataB64: b64String("int main() { return 0; }\n")},
		{Name: "lib/util.h", DataB64: b64String("#pragma once\n")},
		{Name: "Main.cpp", DataB64: b64String("int solve() { return 1; }\n")},
		{Name: "notes.c", DataB64: b64String("not a C++ translation unit\n")},
	}
	job, compiler := gccBundleJob(t, "CPP20", "Main.cpp", sources, runner)
	response := compiler.Compile(context.Background(), job)
	if response.Status != model.CompileStatusOK {
		t.Fatalf("status = %s, reason = %s", response.Status, response.Reason)
	}
	if len(response.Artifacts) != 1 || response.Artifacts[0].Name != "Main" || response.Artifacts[0].Mode != "exec" {
		t.Fatalf("artifacts = %+v", response.Artifacts)
	}
	if data, _ := base64.StdEncoding.DecodeString(response.Artifacts[0].DataB64); string(data) != "ld output" {
		t.Fatalf("artifact is not the linker output: %q", data)
	}

	// The primary unit takes the browser's name; everything else keeps its path.
	for name, want := range map[string]bool{"main.cpp": true, "Main.cpp": false, "grader.cpp": true, "lib/util.h": true, "notes.c": true} {
		if _, err := os.Stat(filepath.Join(job.WorkDir, name)); (err == nil) != want {
			t.Fatalf("workspace file %s present = %v, want %v", name, err == nil, want)
		}
	}
	var tools []string
	for _, command := range runner.commands {
		tools = append(tools, filepath.Base(command.bin))
		if command.workDir != job.WorkDir || !filepath.IsAbs(command.bin) {
			t.Fatalf("command %s ran in %s", command.bin, command.workDir)
		}
	}
	if want := []string{"cc1plus", "as", "cc1plus", "as", "ld"}; !slices.Equal(tools, want) {
		t.Fatalf("tools = %v, want %v", tools, want)
	}
	first := runner.commands[0].args
	output := filepath.Dir(first[slices.Index(first, "-o")+1])
	if filepath.Dir(output) != job.WorkDir || !strings.HasPrefix(filepath.Base(output), ".gcc-bundle-") {
		t.Fatalf("stage output directory = %s", output)
	}
	if got, want := first[len(first)-4:], []string{filepath.Join(job.WorkDir, "main.cpp"), "-o", filepath.Join(output, "program.s"), "-ffile-prefix-map=" + job.WorkDir + "=/workspace"}; !slices.Equal(got, want) {
		t.Fatalf("primary front-end tail = %q, want %q", got, want)
	}
	if !slices.Contains(first, "-std=c++20") || !slices.Contains(first, "-DONLINE_JUDGE=1") || slices.Contains(first, "-Wall") {
		t.Fatalf("primary front-end argv = %q", first)
	}
	second := runner.commands[2].args
	if got, want := second[len(second)-4:], []string{filepath.Join(job.WorkDir, "grader.cpp"), "-o", filepath.Join(output, "program.1.s"), "-ffile-prefix-map=" + job.WorkDir + "=/workspace"}; !slices.Equal(got, want) {
		t.Fatalf("second front-end tail = %q, want %q", got, want)
	}
	if got, want := runner.commands[1].args, []string{"--64", "-o", filepath.Join(output, "program.o"), filepath.Join(output, "program.s")}; !slices.Equal(got, want) {
		t.Fatalf("assembler argv = %q, want %q", got, want)
	}
	link := runner.commands[4].args
	primaryObject := slices.Index(link, filepath.Join(output, "program.o"))
	if primaryObject < 0 || link[primaryObject+1] != filepath.Join(output, "program.1.o") || link[primaryObject+2] != "--start-group" {
		t.Fatalf("link argv = %q", link)
	}
	for _, arg := range link {
		if strings.HasPrefix(arg, "/workspace") || strings.HasPrefix(arg, "/tmp/program") {
			t.Fatalf("link argv kept a browser path: %q", link)
		}
	}
	if want := "/workspace/main.cpp:3:1: warning: fixture\n/tmp/program.s: note\n/workspace/grader.cpp:3:1: warning: fixture\n/tmp/program.1.s: note\n"; response.Stderr != want {
		t.Fatalf("stderr = %q, want %q", response.Stderr, want)
	}
	if _, err := os.Stat(output); !os.IsNotExist(err) {
		t.Fatalf("stage output directory was not removed: %v", err)
	}
}

func TestGCCBundleCompileSelectsFirstUnitWithoutEntryPoint(t *testing.T) {
	installGCCBundleFixture(t, gccBundleFixtureToolchain())
	runner := &gccBundleRecordingRunner{t: t}
	sources := []model.Source{
		{Name: "helper.h", DataB64: b64String("int helper(void);\n")},
		{Name: "src/solution.c", DataB64: b64String("int main(void) { return 0; }\n")},
		{Name: "helper.c", DataB64: b64String("int helper(void) { return 0; }\n")},
	}
	job, compiler := gccBundleJob(t, "C11", "", sources, runner)
	if response := compiler.Compile(context.Background(), job); response.Status != model.CompileStatusOK {
		t.Fatalf("status = %s, reason = %s", response.Status, response.Reason)
	}
	first := runner.commands[0]
	if filepath.Base(first.bin) != "cc1" || !slices.Contains(first.args, filepath.Join(job.WorkDir, "main.c")) || !slices.Contains(first.args, "-std=c11") {
		t.Fatalf("primary command = %s %q", first.bin, first.args)
	}
	if !slices.Contains(runner.commands[2].args, filepath.Join(job.WorkDir, "helper.c")) {
		t.Fatalf("second unit argv = %q", runner.commands[2].args)
	}
	if slices.Contains(runner.commands[4].args, "-lstdc++") {
		t.Fatalf("C link argv names libstdc++: %q", runner.commands[4].args)
	}
}

func TestGCCBundleCompileStopsAtFailingStage(t *testing.T) {
	installGCCBundleFixture(t, gccBundleFixtureToolchain())
	runner := &gccBundleRecordingRunner{t: t, fail: "cc1plus"}
	runner.stderr = func(_ string, args []string) string {
		return args[slices.Index(args, "-o")-1] + ":1:1: error: fixture\n"
	}
	job, compiler := gccBundleJob(t, "CPP17", "", []model.Source{{Name: "Main.cpp", DataB64: b64String("int main( {\n")}}, runner)
	response := compiler.Compile(context.Background(), job)
	if response.Status != model.CompileStatusCompileError || len(runner.commands) != 1 || len(response.Artifacts) != 0 {
		t.Fatalf("status = %s, commands = %d, artifacts = %d", response.Status, len(runner.commands), len(response.Artifacts))
	}
	if response.Stderr != "/workspace/main.cpp:1:1: error: fixture\n" {
		t.Fatalf("stderr = %q", response.Stderr)
	}
}

func TestGCCBundleCompileRejectsWhatTheBrowserCannotBuild(t *testing.T) {
	source := func(name string) model.Source { return model.Source{Name: name, DataB64: b64String("int x;\n")} }
	tooMany := []model.Source{source("Main.cpp")}
	for i := 0; i <= gccBundleMaxExtraTUs; i++ {
		tooMany = append(tooMany, source("unit"+string(rune('a'+i/26))+string(rune('a'+i%26))+".cpp"))
	}
	for _, tc := range []struct {
		name       string
		toolchain  *GCCBundleToolchain
		sources    []model.Source
		wantReason string
		wantCode   string
	}{
		{name: "no toolchain", sources: []model.Source{source("Main.cpp")}, wantReason: "no GCC bundle toolchain installed", wantCode: "gcc_bundle_unavailable"},
		{
			name: "another bundle",
			toolchain: func() *GCCBundleToolchain {
				v := gccBundleFixtureToolchain()
				v.ManifestSHA256 = strings.Repeat("a", 64)
				return &v
			}(),
			sources:    []model.Source{source("Main.cpp")},
			wantReason: "has GCC bundle " + strings.Repeat("a", 64) + " installed", wantCode: "gcc_bundle_unavailable",
		},
		{name: "reserved unit name", toolchain: new(gccBundleFixtureToolchain()), sources: []model.Source{source("Main.cpp"), source("main.cpp")}, wantReason: "reserved in a GCC bundle workspace: main.cpp"},
		{name: "reserved output name", toolchain: new(gccBundleFixtureToolchain()), sources: []model.Source{source("Main.cpp"), source("program.elf/x.h")}, wantReason: "reserved in a GCC bundle workspace: program.elf/x.h"},
		{name: "reserved unit output name", toolchain: new(gccBundleFixtureToolchain()), sources: []model.Source{source("Main.cpp"), source("b.cpp"), source("program.1.o")}, wantReason: "reserved in a GCC bundle workspace: program.1.o"},
		{name: "too many units", toolchain: new(gccBundleFixtureToolchain()), sources: tooMany, wantReason: "at most 63 additional translation units"},
		{name: "headers only", toolchain: new(gccBundleFixtureToolchain()), sources: []model.Source{source("only.h")}, wantReason: "no compilable sources"},
	} {
		t.Run(tc.name, func(t *testing.T) {
			if tc.toolchain != nil {
				installGCCBundleFixture(t, *tc.toolchain)
			} else {
				previous := gccBundleToolchainPath
				gccBundleToolchainPath = filepath.Join(t.TempDir(), "missing.json")
				t.Cleanup(func() { gccBundleToolchainPath = previous })
			}
			runner := &gccBundleRecordingRunner{t: t}
			job, compiler := gccBundleJob(t, "CPP17", "", tc.sources, runner)
			response := compiler.Compile(context.Background(), job)
			if response.Status != model.CompileStatusInvalid || !strings.Contains(response.Reason, tc.wantReason) || response.ReasonCode != tc.wantCode {
				t.Fatalf("status = %s, reason = %q, code = %q", response.Status, response.Reason, response.ReasonCode)
			}
			if len(runner.commands) != 0 {
				t.Fatalf("rejected request ran %d commands", len(runner.commands))
			}
		})
	}
}

func TestLoadGCCBundleToolchainRejectsUnsupportedRecords(t *testing.T) {
	for name, mutate := range map[string]func(*GCCBundleToolchain){
		"schema":        func(v *GCCBundleToolchain) { v.SchemaVersion = 2 },
		"kind":          func(v *GCCBundleToolchain) { v.Kind = "other" },
		"target":        func(v *GCCBundleToolchain) { v.Target = "aarch64-linux-gnu" },
		"manifest":      func(v *GCCBundleToolchain) { v.ManifestSHA256 = "abc" },
		"version":       func(v *GCCBundleToolchain) { v.CompilerVersion = "16" },
		"sysroot":       func(v *GCCBundleToolchain) { v.SysrootPath = "/opt/sysroot" },
		"installation":  func(v *GCCBundleToolchain) { v.GCCInstallation = "/usr/lib/gcc/x86_64-linux-gnu/16" },
		"resource dir":  func(v *GCCBundleToolchain) { v.ResourceDir = "/sysroot/../etc" },
		"relative tool": func(v *GCCBundleToolchain) { v.Tools["ld"] = GCCBundleTool{Path: "ld"} },
		"missing tool":  func(v *GCCBundleToolchain) { delete(v.Tools, "cc1plus") },
	} {
		t.Run(name, func(t *testing.T) {
			toolchain := gccBundleFixtureToolchain()
			mutate(&toolchain)
			installGCCBundleFixture(t, toolchain)
			if _, err := LoadGCCBundleToolchain(); err == nil {
				t.Fatal("unsupported toolchain record was accepted")
			}
		})
	}
	installGCCBundleFixture(t, gccBundleFixtureToolchain())
	if toolchain, err := LoadGCCBundleToolchain(); err != nil || toolchain.ManifestSHA256 != gccBundleFixtureManifest {
		t.Fatalf("valid toolchain record rejected: %v", err)
	}
}

// With a twin toolchain installed, the executables must be byte-identical to
// what the browser bundle produced for the same sources.
func TestGCCBundleTwinReproducesBrowserBundle(t *testing.T) {
	golden, err := gccbundletest.Load()
	if err != nil {
		t.Fatal(err)
	}
	if len(golden.Cases) == 0 {
		t.Fatal("no golden cases")
	}
	for _, tc := range golden.Cases {
		profile, ok := resolveProfile(tc.Lang)
		if !ok || profile.CompileStd != tc.Standard {
			t.Fatalf("%s: language %s selects -std=%s, golden was built with %s", tc.Name, tc.Lang, profile.CompileStd, tc.Standard)
		}
	}
	toolchain, err := LoadGCCBundleToolchain()
	if os.IsNotExist(err) {
		t.Skip("no GCC bundle twin toolchain is installed")
	}
	if err != nil {
		t.Fatal(err)
	}
	if toolchain.ManifestSHA256 != golden.ManifestSHA256 {
		t.Skipf("installed GCC bundle twin %s has no golden record", toolchain.ManifestSHA256)
	}
	for _, tc := range golden.Cases {
		t.Run(tc.Name, func(t *testing.T) {
			var sources []model.Source
			for _, source := range tc.Sources {
				sources = append(sources, model.Source{Name: source.Name, DataB64: b64Bytes(source.Data)})
			}
			job, compiler := gccBundleJob(t, tc.Lang, tc.EntryPoint, sources, cpuPolicyFixtureRunner{})
			job.Request.GCCBundleManifestSHA256 = golden.ManifestSHA256
			ctx, cancel := context.WithTimeout(context.Background(), 2*time.Minute)
			defer cancel()
			response := compiler.Compile(ctx, job)
			if response.Status != model.CompileStatusOK || len(response.Artifacts) != 1 {
				t.Fatalf("status = %s, reason = %s, stderr = %s", response.Status, response.Reason, response.Stderr)
			}
			data, err := base64.StdEncoding.DecodeString(response.Artifacts[0].DataB64)
			if err != nil {
				t.Fatal(err)
			}
			sum := sha256.Sum256(data)
			if got := hex.EncodeToString(sum[:]); got != tc.ELFSHA256 || len(data) != tc.ELFBytes {
				t.Fatalf("executable = %s (%d bytes), browser bundle = %s (%d bytes)", got, len(data), tc.ELFSHA256, tc.ELFBytes)
			}
		})
	}
}
