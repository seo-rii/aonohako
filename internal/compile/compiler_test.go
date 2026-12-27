package compile

import (
	"context"
	"fmt"
	"os"
	"path/filepath"
	"reflect"
	"slices"
	"strings"
	"testing"

	"aonohako/internal/gomodulepolicy"
	"aonohako/internal/model"
	"aonohako/internal/profiles"
	"aonohako/internal/util"
)

type recordedCommand struct {
	workDir string
	bin     string
	args    []string
	env     []string
}

type recordingCommandRunner struct {
	commands []recordedCommand
	result   CommandResult
	hook     func(workDir, bin string, args, env []string)
}

func (r *recordingCommandRunner) Run(_ context.Context, workDir, bin string, args, env []string) CommandResult {
	r.commands = append(r.commands, recordedCommand{
		workDir: workDir,
		bin:     bin,
		args:    append([]string{}, args...),
		env:     append([]string{}, env...),
	})
	if r.hook != nil {
		r.hook(workDir, bin, args, env)
	}
	return r.result
}

func TestCompileRegistryIncludesSimpleCompilers(t *testing.T) {
	for _, kind := range []string{
		"squirrel",

		"pari-gp",
		"c", "cpp", "asm", "fortran", "objective-c", "objective-cpp",
		"picat", "pascal", "delphi", "objectpascal", "nim", "nimony", "lisette", "zig", "sml", "smlnj", "idris2", "ada", "d",
		"rattle", "rust", "go", "java", "groovy", "clojure",
		"scheme", "chez-scheme", "guile", "chicken-scheme", "awk", "tcl", "gdl", "octave", "carbon", "graphql", "lean4", "agda", "dafny", "tla", "why3", "fstar", "alloy", "acl2", "kframework",
		"vhdl", "verilog", "crystal", "vala", "vlang", "odin", "blood", "c3", "hare", "vbnet", "gleam", "cuda-ocelot", "rocq", "isabelle",
		"python", "pypy",
		"racket", "javascript", "ruby", "php", "lua", "luajit", "perl",
		"raku", "r", "mercury", "prolog", "gnu-prolog", "lisp", "picolisp", "nasm", "erlang", "vb6", "smalltalk", "golfscript", "wren", "duckdb", "bqn", "apl", "j", "uiua", "janet", "sed", "bc", "forth",
		"typescript", "kotlin", "cobol", "cython", "haskell", "elm", "haxe", "swift", "sqlite", "julia", "scala", "scala3", "fsharp",
		"freebasic", "classic-basic", "mojo", "moonbit", "fennel", "chapel", "algol68", "koka", "pony", "shell", "powershell", "zerolang", "bun", "deno", "quickjs", "kotlin-jvm", "coffeescript", "rescript", "purescript", "whitespace", "befunge", "brainfuck", "malbolge", "lolcode", "shakespeare", "piet", "unlambda", "lazyk", "intercal", "apecode", "wasm", "assemblyscript", "factor",
		"ocaml", "elixir", "csharp", "dart", "none",
	} {
		if _, ok := lookupCompiler(kind); !ok {
			t.Fatalf("missing compiler registry entry for %s", kind)
		}
	}
}

func TestChezSchemeCompilerReadsSourceWithTrustedHelper(t *testing.T) {
	compiler, ok := compileRegistry[chezSchemeCompileKind].(checkedSourcesCompiler)
	if !ok {
		t.Fatalf("Chez Scheme compiler = %T, want checkedSourcesCompiler", compileRegistry[chezSchemeCompileKind])
	}
	wantPrefix := []string{"--quiet", "--script", "/usr/local/lib/aonohako/chez_scheme_check.scm"}
	if compiler.bin != "/usr/bin/chezscheme" || !reflect.DeepEqual(compiler.exts, []string{".scm"}) || !reflect.DeepEqual(compiler.prefix, wantPrefix) {
		t.Fatalf("Chez Scheme compiler = %+v", compiler)
	}
}

func TestGuileCompilerReadsSourceWithTrustedHelper(t *testing.T) {
	compiler, ok := compileRegistry[guileCompileKind].(checkedSourcesCompiler)
	if !ok {
		t.Fatalf("Guile compiler = %T, want checkedSourcesCompiler", compileRegistry[guileCompileKind])
	}
	wantPrefix := []string{"--no-auto-compile", "--no-debug", "-q", "-s", "/usr/local/lib/aonohako/guile_check.scm"}
	if compiler.bin != "/usr/bin/guile-3.0" || !reflect.DeepEqual(compiler.exts, []string{".scm"}) || !reflect.DeepEqual(compiler.prefix, wantPrefix) || !reflect.DeepEqual(compiler.env, []string{"GUILE_AUTO_COMPILE=0"}) {
		t.Fatalf("Guile compiler = %+v", compiler)
	}
}

func TestChickenSchemeCompilerLinksChickenRuntimeStatically(t *testing.T) {
	compiler, ok := compileRegistry[chickenSchemeCompileKind].(singleSourceExecutableCompiler)
	if !ok {
		t.Fatalf("Chicken Scheme compiler = %T, want singleSourceExecutableCompiler", compileRegistry[chickenSchemeCompileKind])
	}
	if compiler.bin != "csc" || !reflect.DeepEqual(compiler.exts, []string{".scm"}) || !reflect.DeepEqual(compiler.preferredBases, []string{"Main.scm", "main.scm"}) {
		t.Fatalf("Chicken Scheme compiler = %+v", compiler)
	}
	job := CompileJob{WorkDir: "/tmp/aonohako-chicken", Target: "Main"}
	want := []string{"-O3", "-d0", "-no-trace", "-static", "-o", "/tmp/aonohako-chicken/Main", "/tmp/aonohako-chicken/Main.scm"}
	if got := compiler.args(job, "/tmp/aonohako-chicken/Main.scm"); !reflect.DeepEqual(got, want) {
		t.Fatalf("Chicken Scheme compiler args = %v, want %v", got, want)
	}
}

func TestBunCompilerUsesSyntaxOnlyTrustedCacheAndPublishesOnlySubmittedFiles(t *testing.T) {
	workDir := t.TempDir()
	for name, body := range map[string]string{
		"Main.ts":       "const answer: number = 42; console.log(answer);\n",
		"lib/helper.js": "export const helper = 1;\n",
		"data.json":     "{\"ok\":true}\n",
	} {
		path := filepath.Join(workDir, name)
		if err := os.MkdirAll(filepath.Dir(path), 0o755); err != nil {
			t.Fatal(err)
		}
		if err := os.WriteFile(path, []byte(body), 0o644); err != nil {
			t.Fatal(err)
		}
	}
	runner := &recordingCommandRunner{
		result: CommandResult{Status: model.CompileStatusOK},
		hook: func(workDir, _ string, args, _ []string) {
			for _, arg := range args {
				if !strings.HasPrefix(arg, "--outfile=") {
					continue
				}
				output := filepath.Join(workDir, strings.TrimPrefix(arg, "--outfile="))
				if err := os.MkdirAll(filepath.Dir(output), 0o755); err != nil {
					t.Fatal(err)
				}
				if err := os.WriteFile(output, []byte("validation output"), 0o644); err != nil {
					t.Fatal(err)
				}
			}
		},
	}

	resp := bunCompiler{}.Compile(context.Background(), CompileJob{
		WorkDir: workDir,
		Request: &model.CompileRequest{Sources: []model.Source{
			{Name: "Main.ts"},
			{Name: "lib/helper.js"},
			{Name: "data.json"},
		}},
		Runner: runner,
	})
	if resp.Status != model.CompileStatusOK {
		t.Fatalf("response = %+v", resp)
	}
	if len(runner.commands) != 2 {
		t.Fatalf("commands = %+v, want one syntax check per Bun source", runner.commands)
	}
	wantEnv := []string{"BUN_RUNTIME_TRANSPILER_CACHE_PATH=0", "BUN_OPTIONS="}
	wantSources := []string{filepath.Join(workDir, "Main.ts"), filepath.Join(workDir, "lib/helper.js")}
	for index, command := range runner.commands {
		wantArgs := []string{
			"--no-install",
			"--no-env-file",
			"--no-macros",
			"--config=/dev/null",
			"build",
			"--target=bun",
			"--no-bundle",
			fmt.Sprintf("--outfile=.cache/aonohako-bun-check-%03d.js", index),
			wantSources[index],
		}
		if command.bin != "bun" || !reflect.DeepEqual(command.args, wantArgs) || !reflect.DeepEqual(command.env, wantEnv) {
			t.Fatalf("command %d = %+v, want args %v env %v", index, command, wantArgs, wantEnv)
		}
	}
	wantArtifacts := []string{"Main.ts", "lib/helper.js", "data.json"}
	if len(resp.Artifacts) != len(wantArtifacts) {
		t.Fatalf("artifacts = %+v, want submitted files only", resp.Artifacts)
	}
	for index, want := range wantArtifacts {
		if resp.Artifacts[index].Name != want {
			t.Fatalf("artifact %d = %+v, want %q", index, resp.Artifacts[index], want)
		}
		if strings.HasPrefix(resp.Artifacts[index].Name, ".cache/") {
			t.Fatalf("validation artifact leaked into response: %+v", resp.Artifacts[index])
		}
	}
}

func TestFactorCompilerParsesSourceWithoutExecutingIt(t *testing.T) {
	compiler, ok := compileRegistry["factor"].(checkedSourcesCompiler)
	if !ok {
		t.Fatalf("factor compiler = %T, want checkedSourcesCompiler", compileRegistry["factor"])
	}
	wantPrefix := []string{"-no-user-init", "-no-signals", "-q", "-datastack=256", "-retainstack=256", "-callstack=1024", "-callbacks=256", "/usr/local/lib/aonohako/factor_check.factor"}
	if compiler.bin != "/opt/factor/factor" || !reflect.DeepEqual(compiler.exts, []string{".factor"}) || !reflect.DeepEqual(compiler.prefix, wantPrefix) {
		t.Fatalf("factor compiler = %+v", compiler)
	}
}

func TestMLtonCompilerRejectsInvalidSyntaxWithFixedCommand(t *testing.T) {
	compiler, ok := compileRegistry["sml"].(singleSourceExecutableCompiler)
	if !ok {
		t.Fatalf("sml compiler = %T, want singleSourceExecutableCompiler", compileRegistry["sml"])
	}
	workDir := t.TempDir()
	if err := os.WriteFile(filepath.Join(workDir, "Main.sml"), []byte("val _ = print (\n"), 0o644); err != nil {
		t.Fatal(err)
	}
	runner := &recordingCommandRunner{result: CommandResult{
		Status: model.CompileStatusCompileError,
		Stderr: "syntax error",
		Reason: "compiler exited with status 1",
	}}
	resp := compiler.Compile(context.Background(), CompileJob{
		WorkDir: workDir,
		Target:  "Main",
		Request: &model.CompileRequest{Sources: []model.Source{{Name: "Main.sml"}}},
		Runner:  runner,
	})
	if resp.Status != model.CompileStatusCompileError || len(resp.Artifacts) != 0 || resp.Stderr != "syntax error" {
		t.Fatalf("invalid MLton response = %+v", resp)
	}
	wantArgs := []string{"-output", filepath.Join(workDir, "Main"), filepath.Join(workDir, "Main.sml")}
	if len(runner.commands) != 1 || runner.commands[0].bin != "mlton" || !reflect.DeepEqual(runner.commands[0].args, wantArgs) {
		t.Fatalf("MLton command = %+v, want mlton %#v", runner.commands, wantArgs)
	}
}

func TestSMLNJCompilerPassesInvalidSyntaxToTrustedRuntime(t *testing.T) {
	compiler, ok := compileRegistry["smlnj"].(passThroughCompiler)
	if !ok {
		t.Fatalf("smlnj compiler = %T, want passThroughCompiler", compileRegistry["smlnj"])
	}
	workDir := t.TempDir()
	if err := os.WriteFile(filepath.Join(workDir, "Main.sml"), []byte("val _ = print (\n"), 0o644); err != nil {
		t.Fatal(err)
	}
	resp := compiler.Compile(context.Background(), CompileJob{
		WorkDir: workDir,
		Request: &model.CompileRequest{Sources: []model.Source{{Name: "Main.sml"}}},
	})
	if resp.Status != model.CompileStatusOK || len(resp.Artifacts) != 1 || resp.Artifacts[0].Name != "Main.sml" || resp.Artifacts[0].Mode != "" {
		t.Fatalf("SML/NJ pass-through response = %+v", resp)
	}
}

func TestGNUPrologCompilerRejectsInvalidSyntaxWithTrustedEntryWrapper(t *testing.T) {
	compiler, ok := compileRegistry["gnu-prolog"].(singleSourceExecutableCompiler)
	if !ok {
		t.Fatalf("gnu-prolog compiler = %T, want singleSourceExecutableCompiler", compileRegistry["gnu-prolog"])
	}
	workDir := t.TempDir()
	if err := os.WriteFile(filepath.Join(workDir, "Main.pl"), []byte("main :- write(ok\n"), 0o644); err != nil {
		t.Fatal(err)
	}
	runner := &recordingCommandRunner{result: CommandResult{
		Status: model.CompileStatusCompileError,
		Stderr: "syntax error",
		Reason: "compiler exited with status 1",
	}}
	resp := compiler.Compile(context.Background(), CompileJob{
		WorkDir: workDir,
		Target:  "Main",
		Request: &model.CompileRequest{Sources: []model.Source{{Name: "Main.pl"}}},
		Runner:  runner,
	})
	if resp.Status != model.CompileStatusCompileError || len(resp.Artifacts) != 0 || resp.Stderr != "syntax error" {
		t.Fatalf("invalid GNU Prolog response = %+v", resp)
	}
	wantArgs := []string{
		"--no-top-level", "--no-debugger", "-o", filepath.Join(workDir, "Main"),
		filepath.Join(workDir, "Main.pl"), "/usr/local/lib/aonohako/gnu_prolog_entry.pl",
	}
	if len(runner.commands) != 1 || runner.commands[0].bin != "gplc" || !reflect.DeepEqual(runner.commands[0].args, wantArgs) || len(runner.commands[0].env) != 0 {
		t.Fatalf("GNU Prolog command = %+v, want gplc %#v", runner.commands, wantArgs)
	}
}

func TestLuaJITCompilerOnlyEmitsDiscardedRawBytecode(t *testing.T) {
	compiler, ok := compileRegistry["luajit"].(checkedSourcesCompiler)
	if !ok {
		t.Fatalf("luajit compiler = %T, want checkedSourcesCompiler", compileRegistry["luajit"])
	}
	if compiler.bin != "luajit" || !reflect.DeepEqual(compiler.exts, []string{".lua"}) || !reflect.DeepEqual(compiler.prefix, []string{"-b", "-t", "raw"}) || !reflect.DeepEqual(compiler.suffix, []string{"/dev/null"}) || !reflect.DeepEqual(compiler.env, []string{"LUA_INIT="}) {
		t.Fatalf("luajit compiler = %+v", compiler)
	}
}

func TestDenoCompilerDisablesConfigurationAndRemoteResolution(t *testing.T) {
	workDir := t.TempDir()
	if err := os.WriteFile(filepath.Join(workDir, "Main.ts"), []byte("console.log('ok');\n"), 0o644); err != nil {
		t.Fatal(err)
	}
	runner := &recordingCommandRunner{result: CommandResult{Status: model.CompileStatusOK}}
	resp := denoCompiler{}.Compile(context.Background(), CompileJob{
		WorkDir: workDir,
		Request: &model.CompileRequest{Sources: []model.Source{{Name: "Main.ts"}}},
		Runner:  runner,
	})
	if resp.Status != model.CompileStatusOK || len(runner.commands) != 1 {
		t.Fatalf("Deno compile response = %+v, commands = %+v", resp, runner.commands)
	}
	command := runner.commands[0]
	if command.bin != "deno" || len(command.args) < 8 || command.args[0] != "check" || command.args[len(command.args)-1] != filepath.Join(workDir, "Main.ts") {
		t.Fatalf("Deno command = %+v", command)
	}
	for _, flag := range []string{"--no-config", "--no-lock", "--no-npm", "--no-remote", "--node-modules-dir=none"} {
		if !slices.Contains(command.args, flag) {
			t.Fatalf("Deno check args missing %q: %v", flag, command.args)
		}
	}
	if !reflect.DeepEqual(command.env, []string{
		"DENO_DIR=" + filepath.Join(workDir, ".cache", "deno"),
		"DENO_NO_PROMPT=1",
		"DENO_NO_UPDATE_CHECK=1",
	}) {
		t.Fatalf("Deno check env = %v", command.env)
	}
}

func TestQuickJSCompilerEmitsOnlyDiscardedCBytecode(t *testing.T) {
	workDir := t.TempDir()
	if err := os.WriteFile(filepath.Join(workDir, "Main.js"), []byte("console.log('ok');\n"), 0o644); err != nil {
		t.Fatal(err)
	}
	runner := &recordingCommandRunner{
		result: CommandResult{Status: model.CompileStatusOK},
		hook: func(_ string, bin string, args, _ []string) {
			if bin != "qjsc" || len(args) != 5 {
				return
			}
			if err := os.WriteFile(args[3], []byte("quickjs bytecode C output"), 0o600); err != nil {
				t.Fatal(err)
			}
		},
	}
	resp := quickJSCompiler{}.Compile(context.Background(), CompileJob{
		WorkDir: workDir,
		Request: &model.CompileRequest{Sources: []model.Source{{Name: "Main.js"}}},
		Runner:  runner,
	})
	if resp.Status != model.CompileStatusOK || len(resp.Artifacts) != 1 || resp.Artifacts[0].Name != "Main.js" {
		t.Fatalf("QuickJS response = %+v", resp)
	}
	if len(runner.commands) != 1 {
		t.Fatalf("QuickJS commands = %+v", runner.commands)
	}
	wantArgs := []string{"-s", "-c", "-o", os.DevNull, filepath.Join(workDir, "Main.js")}
	if got := runner.commands[0]; got.bin != "qjsc" || !reflect.DeepEqual(got.args, wantArgs) || len(got.env) != 0 {
		t.Fatalf("QuickJS command = %+v, want qjsc %#v", got, wantArgs)
	}
}

func TestAssemblyScriptCompilerUsesPinnedWASIWrapperAndValidatesArtifact(t *testing.T) {
	workDir := t.TempDir()
	if err := os.WriteFile(filepath.Join(workDir, "Main.ts"), []byte("console.log('ok');\n"), 0o644); err != nil {
		t.Fatal(err)
	}
	runner := &recordingCommandRunner{
		result: CommandResult{Status: model.CompileStatusOK},
		hook: func(_ string, bin string, args, _ []string) {
			if bin != "aonohako-assemblyscript-compile" {
				return
			}
			if err := os.WriteFile(args[1], []byte("wasm"), 0o600); err != nil {
				t.Fatal(err)
			}
		},
	}

	resp := assemblyScriptCompiler{}.Compile(context.Background(), CompileJob{
		WorkDir: workDir,
		Target:  "Main.wasm",
		Request: &model.CompileRequest{Sources: []model.Source{{Name: "Main.ts"}}},
		Runner:  runner,
	})
	if resp.Status != model.CompileStatusOK || len(resp.Artifacts) != 1 || resp.Artifacts[0].Name != "Main.wasm" || resp.Artifacts[0].Mode != "" {
		t.Fatalf("response = %+v", resp)
	}
	if len(runner.commands) != 2 {
		t.Fatalf("commands = %+v", runner.commands)
	}
	compileCommand := runner.commands[0]
	wantCompileArgs := []string{filepath.Join(workDir, "Main.ts"), filepath.Join(workDir, "Main.wasm")}
	if compileCommand.bin != "aonohako-assemblyscript-compile" || !reflect.DeepEqual(compileCommand.args, wantCompileArgs) {
		t.Fatalf("compile command = %+v, want wrapper %#v", compileCommand, wantCompileArgs)
	}
	validateCommand := runner.commands[1]
	if validateCommand.bin != "wasm-validate" || !reflect.DeepEqual(validateCommand.args, []string{filepath.Join(workDir, "Main.wasm")}) {
		t.Fatalf("validate command = %+v", validateCommand)
	}
}

func TestMoonBitCompilerUsesFrozenSingleJobNativeBuild(t *testing.T) {
	workDir := t.TempDir()
	if err := os.WriteFile(filepath.Join(workDir, "Main.mbt"), []byte("fn main { println(\"ok\") }\n"), 0o644); err != nil {
		t.Fatal(err)
	}
	runner := &recordingCommandRunner{
		result: CommandResult{Status: model.CompileStatusOK},
		hook: func(workDir, _ string, _ []string, _ []string) {
			outDir := filepath.Join(workDir, ".aonohako-moonbit-build", "native", "release", "build")
			if err := os.MkdirAll(outDir, 0o755); err != nil {
				t.Fatal(err)
			}
			if err := os.WriteFile(filepath.Join(outDir, "Main.exe"), []byte("native"), 0o755); err != nil {
				t.Fatal(err)
			}
		},
	}

	resp := moonBitCompiler{}.Compile(context.Background(), CompileJob{
		WorkDir: workDir,
		Target:  "Main",
		Request: &model.CompileRequest{Sources: []model.Source{{Name: "Main.mbt"}}},
		Runner:  runner,
	})
	if resp.Status != model.CompileStatusOK {
		t.Fatalf("response = %+v", resp)
	}
	if len(runner.commands) != 1 {
		t.Fatalf("commands = %+v", runner.commands)
	}
	wantArgs := []string{"build", "--target-dir", ".aonohako-moonbit-build", "--target", "native", "--release", "--strip", "--frozen", "--jobs", "1"}
	if got := runner.commands[0]; got.bin != "moon" || !reflect.DeepEqual(got.args, wantArgs) || !reflect.DeepEqual(got.env, []string{"MOON_HOME=/opt/moonbit"}) {
		t.Fatalf("command = %+v, want moon %#v with pinned MOON_HOME", got, wantArgs)
	}
	for _, manifest := range []string{"moon.mod", "moon.pkg"} {
		body, err := os.ReadFile(filepath.Join(workDir, manifest))
		if err != nil {
			t.Fatal(err)
		}
		if strings.Contains(string(body), "import") {
			t.Fatalf("%s unexpectedly permits dependencies: %q", manifest, body)
		}
	}
	if len(resp.Artifacts) != 1 || resp.Artifacts[0].Name != "Main" || resp.Artifacts[0].Mode != "exec" {
		t.Fatalf("artifacts = %+v", resp.Artifacts)
	}
}

func TestFennelCompilerUsesHardenedArtifactWriter(t *testing.T) {
	workDir := t.TempDir()
	if err := os.WriteFile(filepath.Join(workDir, "Main.fnl"), []byte("(print \"ok\")\n"), 0o644); err != nil {
		t.Fatal(err)
	}
	runner := &recordingCommandRunner{
		result: CommandResult{Status: model.CompileStatusOK},
		hook: func(_ string, _ string, args []string, _ []string) {
			if err := os.WriteFile(args[1], []byte("print(\"ok\")\n"), 0o600); err != nil {
				t.Fatal(err)
			}
		},
	}
	resp := fennelCompiler{}.Compile(context.Background(), CompileJob{
		WorkDir: workDir,
		Target:  "Main.lua",
		Request: &model.CompileRequest{Sources: []model.Source{{Name: "Main.fnl"}}},
		Runner:  runner,
	})
	if resp.Status != model.CompileStatusOK || len(resp.Artifacts) != 1 || resp.Artifacts[0].Name != "Main.lua" {
		t.Fatalf("response = %+v", resp)
	}
	wantArgs := []string{filepath.Join(workDir, "Main.fnl"), filepath.Join(workDir, "Main.lua")}
	if len(runner.commands) != 1 || runner.commands[0].bin != "aonohako-fennel-compile" || !reflect.DeepEqual(runner.commands[0].args, wantArgs) || !reflect.DeepEqual(runner.commands[0].env, []string{"NO_COLOR=1"}) {
		t.Fatalf("commands = %+v", runner.commands)
	}
}

func TestChapelCompilerUsesLocalPortableConfiguration(t *testing.T) {
	compiler, ok := compileRegistry["chapel"].(singleSourceExecutableCompiler)
	if !ok {
		t.Fatalf("chapel compiler = %T, want singleSourceExecutableCompiler", compileRegistry["chapel"])
	}
	job := CompileJob{WorkDir: "/work", Target: "Main"}
	wantArgs := []string{"--local", "--fast", "-o", "/work/Main", "/work/Main.chpl"}
	if got := compiler.args(job, "/work/Main.chpl"); !reflect.DeepEqual(got, wantArgs) {
		t.Fatalf("chapel args = %v, want %v", got, wantArgs)
	}
	wantEnv := []string{"CHPL_COMM=none", "CHPL_TASKS=qthreads", "CHPL_TARGET_CPU=none"}
	if compiler.bin != "chpl" || !reflect.DeepEqual(compiler.env, wantEnv) {
		t.Fatalf("chapel compiler = bin %q env %v, want chpl %v", compiler.bin, compiler.env, wantEnv)
	}
}

func TestAlgol68CompilerIgnoresAmbientOptionsAndDisablesCodeGeneration(t *testing.T) {
	compiler, ok := compileRegistry["algol68"].(checkedSourcesCompiler)
	if !ok {
		t.Fatalf("algol68 compiler = %T, want checkedSourcesCompiler", compileRegistry["algol68"])
	}
	wantPrefix := []string{"--quiet", "--no-compile", "-O0", "--check", "--file"}
	if compiler.bin != "a68g" || !reflect.DeepEqual(compiler.prefix, wantPrefix) || !reflect.DeepEqual(compiler.suffix, []string{"--no-pragmats"}) {
		t.Fatalf("algol68 compiler = bin %q prefix %v suffix %v", compiler.bin, compiler.prefix, compiler.suffix)
	}
}

func TestKokaCompilerNormalizesCanonicalSourceAndValidatesExecutable(t *testing.T) {
	workDir := t.TempDir()
	sourceBody := []byte("fun main() println(\"ok\")\n")
	if err := os.WriteFile(filepath.Join(workDir, "Main.kk"), sourceBody, 0o444); err != nil {
		t.Fatal(err)
	}
	testExecutable, err := os.Executable()
	if err != nil {
		t.Fatal(err)
	}
	executableBody, err := os.ReadFile(testExecutable)
	if err != nil {
		t.Fatal(err)
	}
	runner := &recordingCommandRunner{
		result: CommandResult{Status: model.CompileStatusOK},
		hook: func(_ string, _ string, args []string, _ []string) {
			normalized, readErr := os.ReadFile(args[len(args)-1])
			if readErr != nil {
				t.Fatal(readErr)
			}
			if !reflect.DeepEqual(normalized, sourceBody) {
				t.Fatalf("normalized source = %q, want %q", normalized, sourceBody)
			}
			if writeErr := os.WriteFile(filepath.Join(workDir, "Main"), executableBody, 0o644); writeErr != nil {
				t.Fatal(writeErr)
			}
		},
	}
	resp := kokaCompiler{}.Compile(context.Background(), CompileJob{
		WorkDir: workDir,
		Target:  "Main",
		Request: &model.CompileRequest{Sources: []model.Source{{Name: "Main.kk"}}},
		Runner:  runner,
	})
	if resp.Status != model.CompileStatusOK {
		t.Fatalf("response = %+v", resp)
	}
	wantArgs := []string{
		"--compile",
		"-O2",
		"--no-debug",
		"-j1",
		"-v0",
		"--console=raw",
		"--no-autoinstall",
		"--cc=/usr/bin/gcc-16",
		"--ccopts=-march=x86-64 -mtune=generic",
		"--cclinkopts=-march=x86-64 -mtune=generic",
		"--builddir=.aonohako-koka-build",
		"--output=" + filepath.Join(workDir, "Main"),
		filepath.Join(workDir, "main.kk"),
	}
	wantEnv := []string{"GHCRTS=-N1"}
	if len(runner.commands) != 1 || runner.commands[0].bin != "koka" || !reflect.DeepEqual(runner.commands[0].args, wantArgs) || !reflect.DeepEqual(runner.commands[0].env, wantEnv) {
		t.Fatalf("commands = %+v, want koka %#v with env %#v", runner.commands, wantArgs, wantEnv)
	}
	if len(resp.Artifacts) != 1 || resp.Artifacts[0].Name != "Main" || resp.Artifacts[0].Mode != "exec" {
		t.Fatalf("artifacts = %+v", resp.Artifacts)
	}
	if _, err := os.Stat(filepath.Join(workDir, "main.kk")); !os.IsNotExist(err) {
		t.Fatalf("private normalized source remains after compile: %v", err)
	}
}

func TestValidateKokaSourcesRejectsAmbiguousOrInvalidPaths(t *testing.T) {
	tests := []struct {
		name          string
		sources       []model.Source
		wantRoot      string
		wantNormalize bool
		wantError     string
	}{
		{name: "lowercase root", sources: []model.Source{{Name: "main.kk"}}, wantRoot: "main.kk"},
		{name: "canonical frontend root", sources: []model.Source{{Name: "Main.kk"}}, wantRoot: "Main.kk", wantNormalize: true},
		{name: "case-fold root collision", sources: []model.Source{{Name: "Main.kk"}, {Name: "main.kk"}}, wantError: "case-fold source path collision"},
		{name: "case-fold ancillary collision", sources: []model.Source{{Name: "main.kk"}, {Name: "Data.txt"}, {Name: "data.txt"}}, wantError: "case-fold source path collision"},
		{name: "uppercase module path", sources: []model.Source{{Name: "main.kk"}, {Name: "Lib/helper.kk"}}, wantError: "Koka source paths must be lowercase"},
		{name: "reserved build path", sources: []model.Source{{Name: "main.kk"}, {Name: ".aonohako-koka-build/injected.kk"}}, wantError: "reserved build directory"},
		{name: "nested root only", sources: []model.Source{{Name: "src/main.kk"}}, wantError: "no root main.kk source"},
	}
	for _, tc := range tests {
		t.Run(tc.name, func(t *testing.T) {
			root, normalize, err := validateKokaSources(tc.sources)
			if tc.wantError != "" {
				if err == nil || !strings.Contains(err.Error(), tc.wantError) {
					t.Fatalf("validateKokaSources() error = %v, want %q", err, tc.wantError)
				}
				return
			}
			if err != nil || root != tc.wantRoot || normalize != tc.wantNormalize {
				t.Fatalf("validateKokaSources() = (%q, %t, %v), want (%q, %t, nil)", root, normalize, err, tc.wantRoot, tc.wantNormalize)
			}
		})
	}
}

func TestValidateKokaDynamicEntriesRejectsLoaderPathInjection(t *testing.T) {
	if err := validateKokaDynamicEntries(nil, nil, []string{"libm.so.6", "libc.so.6"}); err != nil {
		t.Fatalf("safe dependencies rejected: %v", err)
	}
	for _, tc := range []struct {
		name     string
		rpaths   []string
		runpaths []string
		needed   []string
	}{
		{name: "rpath", rpaths: []string{"$ORIGIN"}},
		{name: "runpath", runpaths: []string{"/tmp"}},
		{name: "relative needed", needed: []string{"../../tmp/libevil.so"}},
		{name: "absolute needed", needed: []string{"/tmp/libevil.so"}},
	} {
		t.Run(tc.name, func(t *testing.T) {
			if err := validateKokaDynamicEntries(tc.rpaths, tc.runpaths, tc.needed); err == nil {
				t.Fatal("loader path injection was accepted")
			}
		})
	}
}

func TestKokaCompilerRejectsNonELFOutput(t *testing.T) {
	workDir := t.TempDir()
	if err := os.WriteFile(filepath.Join(workDir, "main.kk"), []byte("fun main() println(\"ok\")\n"), 0o444); err != nil {
		t.Fatal(err)
	}
	runner := &recordingCommandRunner{
		result: CommandResult{Status: model.CompileStatusOK},
		hook: func(_ string, _ string, _ []string, _ []string) {
			if err := os.WriteFile(filepath.Join(workDir, "Main"), []byte("not an ELF"), 0o644); err != nil {
				t.Fatal(err)
			}
		},
	}
	resp := kokaCompiler{}.Compile(context.Background(), CompileJob{
		WorkDir: workDir,
		Target:  "Main",
		Request: &model.CompileRequest{Sources: []model.Source{{Name: "main.kk"}}},
		Runner:  runner,
	})
	if resp.Status != model.CompileStatusInvalid || !strings.Contains(resp.Reason, "artifact ELF") {
		t.Fatalf("response = %+v", resp)
	}
}

func TestPonyCompilerUsesPortablePackageBuild(t *testing.T) {
	workDir := t.TempDir()
	runner := &recordingCommandRunner{
		result: CommandResult{Status: model.CompileStatusOK},
		hook: func(_ string, _ string, _ []string, _ []string) {
			if err := os.WriteFile(filepath.Join(workDir, "Main"), []byte("pony executable"), 0o755); err != nil {
				t.Fatal(err)
			}
		},
	}
	resp := ponyCompiler{}.Compile(context.Background(), CompileJob{
		WorkDir: workDir,
		Target:  "Main",
		Request: &model.CompileRequest{Sources: []model.Source{
			{Name: "main.pony"},
			{Name: "helper.pony"},
		}},
		Runner: runner,
	})
	if resp.Status != model.CompileStatusOK {
		t.Fatalf("status = %s reason=%q", resp.Status, resp.Reason)
	}
	wantArgs := []string{"--cpu=generic", "--output=.", "--bin-name=Main", "."}
	if len(runner.commands) != 1 || runner.commands[0].bin != "ponyc" || !reflect.DeepEqual(runner.commands[0].args, wantArgs) || len(runner.commands[0].env) != 0 {
		t.Fatalf("commands = %+v, want ponyc %#v", runner.commands, wantArgs)
	}
	if len(resp.Artifacts) != 1 || resp.Artifacts[0].Name != "Main" || resp.Artifacts[0].Mode != "exec" {
		t.Fatalf("artifacts = %+v", resp.Artifacts)
	}
}

func TestPonyCompilerRequiresPonySource(t *testing.T) {
	resp := ponyCompiler{}.Compile(context.Background(), CompileJob{
		WorkDir: t.TempDir(),
		Target:  "Main",
		Request: &model.CompileRequest{Sources: []model.Source{{Name: "Main.txt"}}},
		Runner:  &recordingCommandRunner{},
	})
	if resp.Status != model.CompileStatusInvalid || !strings.Contains(resp.Reason, "no Pony sources") {
		t.Fatalf("response = %+v", resp)
	}
}

func TestPonyCompilerRejectsMissingArtifactAfterSuccessfulCommand(t *testing.T) {
	resp := ponyCompiler{}.Compile(context.Background(), CompileJob{
		WorkDir: t.TempDir(),
		Target:  "Main",
		Request: &model.CompileRequest{Sources: []model.Source{{Name: "main.pony"}}},
		Runner:  &recordingCommandRunner{result: CommandResult{Status: model.CompileStatusOK}},
	})
	if resp.Status != model.CompileStatusInternal || !strings.Contains(resp.Reason, "artifact") {
		t.Fatalf("response = %+v", resp)
	}
}

func TestShellCompilerChecksEachRuntimeDialectWithoutExecutingSource(t *testing.T) {
	for _, tc := range []struct {
		name    string
		runLang string
		source  string
		bin     string
		args    []string
	}{
		{name: "bash", runLang: "bash", source: "Main.sh", bin: "bash", args: []string{"--noprofile", "--norc", "-n"}},
		{name: "POSIX sh", runLang: "posix-sh", source: "Main.sh", bin: "/bin/dash", args: []string{"-n"}},
		{name: "Zsh", runLang: "zsh", source: "Main.zsh", bin: "/usr/bin/zsh", args: []string{"-d", "-f", "-n"}},
		{name: "Fish", runLang: "fish", source: "Main.fish", bin: "/usr/bin/fish", args: []string{"--no-config", "--private", "--no-execute"}},
	} {
		t.Run(tc.name, func(t *testing.T) {
			workDir := t.TempDir()
			if err := os.WriteFile(filepath.Join(workDir, tc.source), []byte("printf 'ok\\n'\n"), 0o644); err != nil {
				t.Fatal(err)
			}
			runner := &recordingCommandRunner{result: CommandResult{Status: model.CompileStatusOK}}
			resp := shellCompiler{}.Compile(context.Background(), CompileJob{
				WorkDir: workDir,
				Profile: profiles.Profile{RunLang: tc.runLang},
				Request: &model.CompileRequest{Sources: []model.Source{{Name: tc.source}}},
				Runner:  runner,
			})
			if resp.Status != model.CompileStatusOK || len(resp.Artifacts) != 1 || resp.Artifacts[0].Name != tc.source {
				t.Fatalf("response = %+v", resp)
			}
			wantArgs := append(append([]string{}, tc.args...), filepath.Join(workDir, tc.source))
			if len(runner.commands) != 1 || runner.commands[0].bin != tc.bin || !reflect.DeepEqual(runner.commands[0].args, wantArgs) {
				t.Fatalf("commands = %+v, want %s %v", runner.commands, tc.bin, wantArgs)
			}
		})
	}
}

func TestPowerShellCompilerUsesParserAPIWithLockedRuntimeEnvironment(t *testing.T) {
	workDir := t.TempDir()
	if err := os.WriteFile(filepath.Join(workDir, "Main.ps1"), []byte("Write-Output 'ok'\n"), 0o644); err != nil {
		t.Fatal(err)
	}
	runner := &recordingCommandRunner{result: CommandResult{Status: model.CompileStatusOK}}
	compiler, ok := compileRegistry["powershell"].(checkedSourcesCompiler)
	if !ok {
		t.Fatalf("powershell compiler = %T, want checkedSourcesCompiler", compileRegistry["powershell"])
	}
	resp := compiler.Compile(context.Background(), CompileJob{
		WorkDir: workDir,
		Request: &model.CompileRequest{Sources: []model.Source{{Name: "Main.ps1"}}},
		Runner:  runner,
	})
	if resp.Status != model.CompileStatusOK || len(resp.Artifacts) != 1 || resp.Artifacts[0].Name != "Main.ps1" {
		t.Fatalf("response = %+v", resp)
	}
	if len(runner.commands) != 1 || runner.commands[0].bin != "pwsh" {
		t.Fatalf("commands = %+v", runner.commands)
	}
	command := runner.commands[0]
	if len(command.args) < 3 || command.args[len(command.args)-1] != filepath.Join(workDir, "Main.ps1") || !slices.Contains(command.args, "-Command") {
		t.Fatalf("PowerShell parser args = %v", command.args)
	}
	parserIndex := slices.Index(command.args, "-Command") + 1
	if parserIndex <= 0 || parserIndex >= len(command.args) || !strings.Contains(command.args[parserIndex], "Parser]::ParseFile") {
		t.Fatalf("PowerShell parser command = %v", command.args)
	}
	for _, want := range []string{
		"HOME=/var/empty",
		"XDG_CONFIG_HOME=/var/empty/.config",
		"XDG_DATA_HOME=/var/empty/.local/share",
		"PSModulePath=/opt/microsoft/powershell/7/Modules",
		"POWERSHELL_TELEMETRY_OPTOUT=1",
		"POWERSHELL_UPDATECHECK=Off",
		"TERM=dumb",
		"NO_COLOR=1",
	} {
		if !slices.Contains(command.env, want) {
			t.Fatalf("PowerShell compiler env missing %q in %v", want, command.env)
		}
	}
}

func TestZigCompilerTargetsPortableBaselineCPU(t *testing.T) {
	compiler, ok := compileRegistry["zig"].(singleSourceExecutableCompiler)
	if !ok {
		t.Fatalf("zig compiler = %T, want singleSourceExecutableCompiler", compileRegistry["zig"])
	}
	args := compiler.args(
		CompileJob{WorkDir: "/work", Target: "Main"},
		"/work/Main.zig",
	)
	if !slices.Contains(args, "-mcpu=baseline") {
		t.Fatalf("zig compiler args = %v, want portable CPU baseline", args)
	}
}

func TestAPECodeCompilerBuildsExecutable(t *testing.T) {
	workDir := t.TempDir()
	if err := os.WriteFile(filepath.Join(workDir, "Main.ape"), []byte("state main { return true; }\n"), 0o644); err != nil {
		t.Fatal(err)
	}
	runner := &recordingCommandRunner{
		result: CommandResult{Status: model.CompileStatusOK},
		hook: func(workDir, bin string, args, env []string) {
			if err := os.WriteFile(filepath.Join(workDir, "Main"), []byte("native"), 0o755); err != nil {
				t.Fatal(err)
			}
		},
	}

	resp := apeCodeCompiler{}.Compile(context.Background(), CompileJob{
		WorkDir: workDir,
		Target:  "Main",
		Request: &model.CompileRequest{Sources: []model.Source{{Name: "Main.ape"}}},
		Runner:  runner,
	})

	if resp.Status != model.CompileStatusOK {
		t.Fatalf("status = %s, reason = %s", resp.Status, resp.Reason)
	}
	if len(runner.commands) != 1 {
		t.Fatalf("runner commands = %+v", runner.commands)
	}
	wantArgs := []string{"-o", filepath.Join(workDir, "Main"), filepath.Join(workDir, "Main.ape")}
	if !reflect.DeepEqual(runner.commands[0].args, wantArgs) {
		t.Fatalf("runner args = %#v, want %#v", runner.commands[0].args, wantArgs)
	}
	if len(resp.Artifacts) != 1 || resp.Artifacts[0].Name != "Main" || resp.Artifacts[0].Mode != "exec" {
		t.Fatalf("artifacts = %+v", resp.Artifacts)
	}
}

func TestCarbonCompilerCompilesAndLinksExecutableWithPrebuiltCoreObjects(t *testing.T) {
	workDir := t.TempDir()
	for _, name := range []string{"Helper.carbon", "Main.carbon"} {
		if err := os.WriteFile(filepath.Join(workDir, name), []byte("fn Run() -> i32 { return 0; }\n"), 0o644); err != nil {
			t.Fatal(err)
		}
	}
	coreDir := filepath.Join(t.TempDir(), "core")
	if err := os.MkdirAll(filepath.Join(coreDir, "prelude"), 0o755); err != nil {
		t.Fatal(err)
	}
	for _, path := range []string{filepath.Join(coreDir, "io.o"), filepath.Join(coreDir, "prelude", "string.o")} {
		if err := os.WriteFile(path, []byte("core"), 0o644); err != nil {
			t.Fatal(err)
		}
	}
	runtimeDir := filepath.Join(t.TempDir(), "runtimes")
	if err := os.MkdirAll(filepath.Join(runtimeDir, "libcxx", "lib"), 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(runtimeDir, "libcxx", "lib", "libc++.a"), []byte("runtime"), 0o644); err != nil {
		t.Fatal(err)
	}

	runner := &recordingCommandRunner{
		result: CommandResult{Status: model.CompileStatusOK},
		hook: func(workDir, _ string, args, _ []string) {
			switch {
			case args[0] == "compile":
				if err := os.WriteFile(filepath.Join(workDir, "Main.o"), []byte("object"), 0o644); err != nil {
					t.Fatal(err)
				}
			case len(args) > 1 && args[1] == "link":
				if err := os.WriteFile(filepath.Join(workDir, "Main"), []byte("executable"), 0o755); err != nil {
					t.Fatal(err)
				}
			}
		},
	}

	resp := carbonCompiler{coreObjectDir: coreDir, prebuiltRuntimeDir: runtimeDir}.Compile(context.Background(), CompileJob{
		WorkDir: workDir,
		Target:  "Main",
		Request: &model.CompileRequest{Sources: []model.Source{{Name: "Helper.carbon"}, {Name: "Main.carbon"}}},
		Runner:  runner,
	})

	if resp.Status != model.CompileStatusOK {
		t.Fatalf("status = %s, reason = %s", resp.Status, resp.Reason)
	}
	if len(runner.commands) != 2 {
		t.Fatalf("runner commands = %+v", runner.commands)
	}
	wantCompile := []string{
		"compile",
		"--optimize=speed",
		"--no-debug-info",
		"--output-last-input-only",
		"--output=" + filepath.Join(workDir, "Main.o"),
		filepath.Join(workDir, "Main.carbon"),
	}
	if got := runner.commands[0]; got.bin != "carbon" || !reflect.DeepEqual(got.args, wantCompile) {
		t.Fatalf("compile command = %+v, want carbon %#v", got, wantCompile)
	}
	wantLink := []string{
		"--prebuilt-runtimes=" + runtimeDir,
		"link",
		"--output=" + filepath.Join(workDir, "Main"),
		filepath.Join(workDir, "Main.o"),
		filepath.Join(coreDir, "io.o"),
		filepath.Join(coreDir, "prelude", "string.o"),
	}
	if got := runner.commands[1]; got.bin != "carbon" || !reflect.DeepEqual(got.args, wantLink) {
		t.Fatalf("link command = %+v, want carbon %#v", got, wantLink)
	}
	if len(resp.Artifacts) != 1 || resp.Artifacts[0].Name != "Main" || resp.Artifacts[0].Mode != "exec" {
		t.Fatalf("artifacts = %+v", resp.Artifacts)
	}
}

func TestCarbonCompilerRequiresPrebuiltCoreObjects(t *testing.T) {
	workDir := t.TempDir()
	if err := os.WriteFile(filepath.Join(workDir, "Main.carbon"), []byte("fn Run() -> i32 { return 0; }\n"), 0o644); err != nil {
		t.Fatal(err)
	}
	runner := &recordingCommandRunner{result: CommandResult{Status: model.CompileStatusOK}}

	resp := carbonCompiler{coreObjectDir: t.TempDir()}.Compile(context.Background(), CompileJob{
		WorkDir: workDir,
		Target:  "Main",
		Request: &model.CompileRequest{Sources: []model.Source{{Name: "Main.carbon"}}},
		Runner:  runner,
	})

	if resp.Status != model.CompileStatusInternal || !strings.Contains(resp.Reason, "Core objects") {
		t.Fatalf("response = %+v", resp)
	}
	if len(runner.commands) != 0 {
		t.Fatalf("runner commands = %+v, want none", runner.commands)
	}
}

func TestCarbonCompilerRequiresPrebuiltRuntimes(t *testing.T) {
	workDir := t.TempDir()
	if err := os.WriteFile(filepath.Join(workDir, "Main.carbon"), []byte("fn Run() -> i32 { return 0; }\n"), 0o644); err != nil {
		t.Fatal(err)
	}
	coreDir := t.TempDir()
	if err := os.WriteFile(filepath.Join(coreDir, "core.o"), []byte("core"), 0o644); err != nil {
		t.Fatal(err)
	}
	runner := &recordingCommandRunner{result: CommandResult{Status: model.CompileStatusOK}}

	resp := carbonCompiler{coreObjectDir: coreDir, prebuiltRuntimeDir: filepath.Join(t.TempDir(), "missing")}.Compile(context.Background(), CompileJob{
		WorkDir: workDir,
		Target:  "Main",
		Request: &model.CompileRequest{Sources: []model.Source{{Name: "Main.carbon"}}},
		Runner:  runner,
	})

	if resp.Status != model.CompileStatusInternal || !strings.Contains(resp.Reason, "prebuilt runtimes") {
		t.Fatalf("response = %+v", resp)
	}
	if len(runner.commands) != 0 {
		t.Fatalf("runner commands = %+v, want none", runner.commands)
	}
}

func TestZerolangCompilerImportsGraphThenBuildsExecutable(t *testing.T) {
	workDir := t.TempDir()
	sourcePath := filepath.Join(workDir, "Main.0")
	if err := os.WriteFile(sourcePath, []byte(`pub fn main(world: World) -> Void raises { check world.out.write("ok\n") }`), 0o644); err != nil {
		t.Fatal(err)
	}
	runner := &recordingCommandRunner{
		result: CommandResult{Status: model.CompileStatusOK},
		hook: func(workDir, _ string, args, _ []string) {
			if len(args) > 0 && args[0] == "build" {
				if err := os.WriteFile(filepath.Join(workDir, "Main"), []byte("native"), 0o755); err != nil {
					t.Fatal(err)
				}
			}
		},
	}

	resp := zerolangCompiler{}.Compile(context.Background(), CompileJob{
		WorkDir: workDir,
		Target:  "Main",
		Request: &model.CompileRequest{Sources: []model.Source{{Name: "Main.0"}}},
		Runner:  runner,
	})

	if resp.Status != model.CompileStatusOK {
		t.Fatalf("status = %s, reason = %s", resp.Status, resp.Reason)
	}
	graphPath := filepath.Join(workDir, ".cache", "zerolang-Main.graph")
	cacheEnv := []string{"ZERO_CACHE_DIR=" + filepath.Join(workDir, ".cache", "zerolang-native")}
	wantCommands := []recordedCommand{
		{workDir: workDir, bin: "zero", args: []string{"import", "--out", graphPath, sourcePath}, env: cacheEnv},
		{workDir: workDir, bin: "zero", args: []string{"build", "--release", "release-fast", "--out", filepath.Join(workDir, "Main"), graphPath}, env: cacheEnv},
	}
	if !reflect.DeepEqual(runner.commands, wantCommands) {
		t.Fatalf("runner commands = %#v, want %#v", runner.commands, wantCommands)
	}
	if len(resp.Artifacts) != 1 || resp.Artifacts[0].Name != "Main" || resp.Artifacts[0].Mode != "exec" {
		t.Fatalf("artifacts = %+v", resp.Artifacts)
	}
}

func TestCompileRegistryCoversProfileCompileKinds(t *testing.T) {
	for language, profile := range profiles.All() {
		if profile.CompileKind == "" {
			t.Fatalf("profile %s has empty compile kind", language)
		}
		if _, ok := lookupCompiler(profile.CompileKind); !ok {
			t.Fatalf("profile %s references missing compiler kind %q", language, profile.CompileKind)
		}
	}
}

func TestGoCompilerBuildsSoleNestedModuleFromModuleRoot(t *testing.T) {
	workDir := t.TempDir()
	if err := os.MkdirAll(filepath.Join(workDir, "src"), 0o755); err != nil {
		t.Fatal(err)
	}
	runner := &recordingCommandRunner{
		result: CommandResult{Status: model.CompileStatusOK},
		hook: func(workDir, _ string, _ []string, _ []string) {
			if err := os.WriteFile(filepath.Join(workDir, "Main"), []byte("binary"), 0o755); err != nil {
				t.Fatal(err)
			}
		},
	}

	resp := goCompiler{}.Compile(context.Background(), CompileJob{
		WorkDir: workDir,
		Target:  "Main",
		Request: &model.CompileRequest{Sources: []model.Source{
			{Name: "src/go.mod"},
			{Name: "src/main.go"},
		}},
		Runner: runner,
	})

	if resp.Status != model.CompileStatusOK {
		t.Fatalf("response = %+v", resp)
	}
	if len(runner.commands) != 1 {
		t.Fatalf("commands = %+v, want one", runner.commands)
	}
	wantArgs := []string{
		"-C", filepath.Join(workDir, "src"),
		"build", "-mod=readonly", "-trimpath", "-buildvcs=false", "-tags=online_judge,ONLINE_JUDGE", "-ldflags=-buildid=",
		"-o", filepath.Join(workDir, "Main"), ".",
	}
	if !reflect.DeepEqual(runner.commands[0].args, wantArgs) {
		t.Fatalf("args = %#v, want %#v", runner.commands[0].args, wantArgs)
	}
	if runner.commands[0].workDir != workDir {
		t.Fatalf("sandbox workDir = %q, want workspace root %q", runner.commands[0].workDir, workDir)
	}
}

func TestGoCompilerRejectsMultipleModuleFiles(t *testing.T) {
	runner := &recordingCommandRunner{result: CommandResult{Status: model.CompileStatusOK}}
	resp := goCompiler{}.Compile(context.Background(), CompileJob{
		WorkDir: t.TempDir(),
		Target:  "Main",
		Request: &model.CompileRequest{Sources: []model.Source{
			{Name: "go.mod"},
			{Name: "main.go"},
			{Name: "nested/go.mod"},
		}},
		Runner: runner,
	})
	if resp.Status != model.CompileStatusInvalid || !strings.Contains(resp.Reason, "multiple go.mod") {
		t.Fatalf("response = %+v", resp)
	}
	if len(runner.commands) != 0 {
		t.Fatalf("compiler ran for ambiguous modules: %+v", runner.commands)
	}
}

func TestGoCompilerKeepsRootAndNoModuleBuildModes(t *testing.T) {
	tests := []struct {
		name    string
		sources []model.Source
		wantEnd []string
	}{
		{
			name:    "root module",
			sources: []model.Source{{Name: "go.mod"}, {Name: "main.go"}},
			wantEnd: []string{"build", "-mod=readonly", "-trimpath", "-buildvcs=false", "-tags=online_judge,ONLINE_JUDGE", "-ldflags=-buildid=", "-o", "Main", "."},
		},
		{
			name:    "no module",
			sources: []model.Source{{Name: "src/main.go"}},
			wantEnd: nil,
		},
	}
	for _, tc := range tests {
		t.Run(tc.name, func(t *testing.T) {
			workDir := t.TempDir()
			runner := &recordingCommandRunner{
				result: CommandResult{Status: model.CompileStatusOK},
				hook: func(workDir, _ string, _ []string, _ []string) {
					if err := os.WriteFile(filepath.Join(workDir, "Main"), []byte("binary"), 0o755); err != nil {
						t.Fatal(err)
					}
				},
			}
			resp := goCompiler{}.Compile(context.Background(), CompileJob{WorkDir: workDir, Target: "Main", Request: &model.CompileRequest{Sources: tc.sources}, Runner: runner})
			if resp.Status != model.CompileStatusOK || len(runner.commands) != 1 {
				t.Fatalf("response=%+v commands=%+v", resp, runner.commands)
			}
			want := tc.wantEnd
			if want == nil {
				want = []string{"build", "-trimpath", "-buildvcs=false", "-tags=online_judge,ONLINE_JUDGE", "-ldflags=-buildid=", "-o", "Main", filepath.Join(workDir, "src/main.go")}
			}
			if !reflect.DeepEqual(runner.commands[0].args, want) {
				t.Fatalf("args = %#v, want %#v", runner.commands[0].args, want)
			}
		})
	}
}

func TestGoCompilerInstalledModeUsesReadOnlyImageCache(t *testing.T) {
	workDir := t.TempDir()
	if err := os.MkdirAll(filepath.Join(workDir, "src"), 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(workDir, "src", "go.mod"), []byte("module example.com/submission\n\ngo 1.26.0\n\nrequire github.com/emirpasic/gods v1.18.1\n"), 0o644); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(workDir, "src", "go.sum"), []byte("locked\n"), 0o644); err != nil {
		t.Fatal(err)
	}
	runner := &recordingCommandRunner{
		result: CommandResult{Status: model.CompileStatusOK},
		hook: func(workDir, _ string, _ []string, _ []string) {
			if err := os.WriteFile(filepath.Join(workDir, "Main"), []byte("binary"), 0o755); err != nil {
				t.Fatal(err)
			}
		},
	}
	resp := goCompiler{}.Compile(context.Background(), CompileJob{
		WorkDir: workDir,
		Target:  "Main",
		Request: &model.CompileRequest{
			GoModuleMode: gomodulepolicy.ModeInstalled,
			Sources:      []model.Source{{Name: "src/go.mod"}, {Name: "src/go.sum"}, {Name: "src/main.go"}},
		},
		Runner: runner,
	})
	if resp.Status != model.CompileStatusOK || len(runner.commands) != 1 {
		t.Fatalf("response=%+v commands=%+v", resp, runner.commands)
	}
	command := runner.commands[0]
	for _, want := range []string{
		"GOMODCACHE=" + gomodulepolicy.InstalledCache,
		"GOPROXY=off",
		"GOSUMDB=off",
		"GOVCS=*:off",
		"GOWORK=off",
		"GOTOOLCHAIN=local",
	} {
		if !slices.Contains(command.env, want) {
			t.Fatalf("installed Go env missing %q in %v", want, command.env)
		}
	}
	if !slices.Contains(command.args, "-mod=readonly") {
		t.Fatalf("installed Go args = %v, want -mod=readonly", command.args)
	}
}

func TestGoCompilerInstalledModeRequiresLockedSafeModule(t *testing.T) {
	tests := []struct {
		name    string
		goMod   string
		sources []model.Source
		want    string
	}{
		{name: "missing sum", goMod: "module example.com/submission\n", sources: []model.Source{{Name: "go.mod"}, {Name: "main.go"}}, want: "exactly one go.mod and one go.sum"},
		{name: "replace", goMod: "module example.com/submission\nreplace example.com/x => ../x\n", sources: []model.Source{{Name: "go.mod"}, {Name: "go.sum"}, {Name: "main.go"}}, want: "replace directives"},
		{name: "replace block without whitespace", goMod: "module example.com/submission\nreplace(\nexample.com/x => ../x\n)\n", sources: []model.Source{{Name: "go.mod"}, {Name: "go.sum"}, {Name: "main.go"}}, want: "replace directives"},
		{name: "toolchain", goMod: "module example.com/submission\ntoolchain go1.99.0\n", sources: []model.Source{{Name: "go.mod"}, {Name: "go.sum"}, {Name: "main.go"}}, want: "toolchain directives"},
		{name: "invalid manifest", goMod: "module example.com/submission\ngo invalid\n", sources: []model.Source{{Name: "go.mod"}, {Name: "go.sum"}, {Name: "main.go"}}, want: "invalid go.mod"},
	}
	for _, tc := range tests {
		t.Run(tc.name, func(t *testing.T) {
			workDir := t.TempDir()
			if err := os.WriteFile(filepath.Join(workDir, "go.mod"), []byte(tc.goMod), 0o644); err != nil {
				t.Fatal(err)
			}
			if slices.ContainsFunc(tc.sources, func(source model.Source) bool { return source.Name == "go.sum" }) {
				if err := os.WriteFile(filepath.Join(workDir, "go.sum"), []byte("locked\n"), 0o644); err != nil {
					t.Fatal(err)
				}
			}
			runner := &recordingCommandRunner{result: CommandResult{Status: model.CompileStatusOK}}
			resp := goCompiler{}.Compile(context.Background(), CompileJob{
				WorkDir: workDir,
				Target:  "Main",
				Request: &model.CompileRequest{GoModuleMode: gomodulepolicy.ModeInstalled, Sources: tc.sources},
				Runner:  runner,
			})
			if resp.Status != model.CompileStatusInvalid || !strings.Contains(resp.Reason, tc.want) {
				t.Fatalf("response = %+v, want invalid containing %q", resp, tc.want)
			}
			if len(runner.commands) != 0 {
				t.Fatalf("unsafe installed module invoked compiler: %+v", runner.commands)
			}
		})
	}
}

func TestKFrameworkCompilerUsesMainDefinition(t *testing.T) {
	workDir := t.TempDir()
	for name, content := range map[string]string{
		"Helper.k": "module HELPER\nendmodule\n",
		"Main.k":   "module MAIN\nendmodule\n",
	} {
		if err := os.WriteFile(filepath.Join(workDir, name), []byte(content), 0o644); err != nil {
			t.Fatal(err)
		}
	}
	runner := &recordingCommandRunner{result: CommandResult{Status: model.CompileStatusOK}}

	resp := kFrameworkCompiler{}.Compile(context.Background(), CompileJob{
		WorkDir: workDir,
		Request: &model.CompileRequest{Sources: []model.Source{
			{Name: "Helper.k"},
			{Name: "Main.k"},
		}},
		Runner: runner,
	})

	if resp.Status != model.CompileStatusOK {
		t.Fatalf("status = %s, reason = %s", resp.Status, resp.Reason)
	}
	if len(runner.commands) != 1 {
		t.Fatalf("runner commands = %+v", runner.commands)
	}
	wantArgs := []string{filepath.Join(workDir, "Main.k")}
	if !reflect.DeepEqual(runner.commands[0].args, wantArgs) {
		t.Fatalf("runner args = %#v, want %#v", runner.commands[0].args, wantArgs)
	}
}

func TestSingleSourceExecutableCompilerUsesPreferredSource(t *testing.T) {
	workDir := t.TempDir()
	for _, name := range []string{"Helper.nim", "Main.nim"} {
		if err := os.WriteFile(filepath.Join(workDir, name), []byte("echo 1"), 0o644); err != nil {
			t.Fatal(err)
		}
	}
	runner := &recordingCommandRunner{
		result: CommandResult{Status: model.CompileStatusOK},
		hook: func(workDir, _ string, _ []string, _ []string) {
			if err := os.WriteFile(filepath.Join(workDir, "Main"), []byte("binary"), 0o755); err != nil {
				t.Fatal(err)
			}
		},
	}

	resp := singleSourceExecutableCompiler{
		exts:           []string{".nim"},
		preferredBases: []string{"Main.nim"},
		noSourceReason: "no nim sources",
		bin:            "nim",
		args: func(job CompileJob, sourcePath string) []string {
			return []string{"c", "--out:" + outputPath(job), sourcePath}
		},
	}.Compile(context.Background(), CompileJob{
		WorkDir: workDir,
		Target:  "Main",
		Request: &model.CompileRequest{Sources: []model.Source{{Name: "Helper.nim"}, {Name: "Main.nim"}}},
		Runner:  runner,
	})

	if resp.Status != model.CompileStatusOK {
		t.Fatalf("status = %s, reason = %s", resp.Status, resp.Reason)
	}
	if len(runner.commands) != 1 {
		t.Fatalf("runner commands = %+v", runner.commands)
	}
	wantSource := filepath.Join(workDir, "Main.nim")
	if got := runner.commands[0].args[len(runner.commands[0].args)-1]; got != wantSource {
		t.Fatalf("selected source = %q, want %q", got, wantSource)
	}
}

func TestIdris2CompilerCollectsChezExecutableBundle(t *testing.T) {
	workDir := t.TempDir()
	if err := os.WriteFile(filepath.Join(workDir, "Main.idr"), []byte("main : IO ()\nmain = putStrLn \"ok\"\n"), 0o644); err != nil {
		t.Fatal(err)
	}
	runner := &recordingCommandRunner{
		result: CommandResult{Status: model.CompileStatusOK},
		hook: func(workDir, _ string, _ []string, _ []string) {
			execDir := filepath.Join(workDir, "build", "exec")
			if err := os.MkdirAll(filepath.Join(execDir, "Main_app"), 0o755); err != nil {
				t.Fatal(err)
			}
			if err := os.WriteFile(filepath.Join(execDir, "Main"), []byte("#!/bin/sh\n"), 0o755); err != nil {
				t.Fatal(err)
			}
			if err := os.WriteFile(filepath.Join(execDir, "Main_app", "Main.so"), []byte("native"), 0o755); err != nil {
				t.Fatal(err)
			}
			if err := os.WriteFile(filepath.Join(execDir, "Main_app", "Main.ss"), []byte("(display \"ok\")"), 0o644); err != nil {
				t.Fatal(err)
			}
		},
	}

	resp := idris2Compiler{}.Compile(context.Background(), CompileJob{
		WorkDir: workDir,
		Target:  "Main",
		Request: &model.CompileRequest{Sources: []model.Source{{Name: "Main.idr"}}},
		Runner:  runner,
	})

	if resp.Status != model.CompileStatusOK {
		t.Fatalf("status = %s, reason = %s", resp.Status, resp.Reason)
	}
	if len(runner.commands) != 1 {
		t.Fatalf("runner commands = %+v", runner.commands)
	}
	wantArgs := []string{"--cg", "chez", "-o", "Main", filepath.Join(workDir, "Main.idr")}
	if !reflect.DeepEqual(runner.commands[0].args, wantArgs) {
		t.Fatalf("runner args = %#v, want %#v", runner.commands[0].args, wantArgs)
	}
	if len(resp.Artifacts) != 3 {
		t.Fatalf("artifacts = %+v", resp.Artifacts)
	}
	names := []string{resp.Artifacts[0].Name, resp.Artifacts[1].Name, resp.Artifacts[2].Name}
	if !reflect.DeepEqual(names, []string{"Main", "Main_app/Main.so", "Main_app/Main.ss"}) {
		t.Fatalf("artifact names = %#v", names)
	}
	modes := []string{resp.Artifacts[0].Mode, resp.Artifacts[1].Mode, resp.Artifacts[2].Mode}
	if !reflect.DeepEqual(modes, []string{"exec", "exec", ""}) {
		t.Fatalf("artifact modes = %#v", modes)
	}
	wrapper, err := util.DecodeB64(resp.Artifacts[0].DataB64)
	if err != nil {
		t.Fatalf("decode wrapper: %v", err)
	}
	if body := string(wrapper); !strings.Contains(body, `exec "./Main_app/Main.so" "$@"`) || strings.Contains(body, "readlink") {
		t.Fatalf("unexpected idris2 wrapper: %q", body)
	}
}

func TestIdris2CompilerAddsForkFreeWrapperWhenBackendSkipsIt(t *testing.T) {
	workDir := t.TempDir()
	if err := os.WriteFile(filepath.Join(workDir, "Main.idr"), []byte("main : IO ()\nmain = putStrLn \"ok\"\n"), 0o644); err != nil {
		t.Fatal(err)
	}
	runner := &recordingCommandRunner{
		result: CommandResult{Status: model.CompileStatusOK},
		hook: func(workDir, _ string, _ []string, _ []string) {
			execDir := filepath.Join(workDir, "build", "exec", "Main_app")
			if err := os.MkdirAll(execDir, 0o755); err != nil {
				t.Fatal(err)
			}
			if err := os.WriteFile(filepath.Join(execDir, "Main.so"), []byte("native"), 0o644); err != nil {
				t.Fatal(err)
			}
			if err := os.WriteFile(filepath.Join(execDir, "Main.ss"), []byte("(display \"ok\")"), 0o644); err != nil {
				t.Fatal(err)
			}
		},
	}

	resp := idris2Compiler{}.Compile(context.Background(), CompileJob{
		WorkDir: workDir,
		Target:  "Main",
		Request: &model.CompileRequest{Sources: []model.Source{{Name: "Main.idr"}}},
		Runner:  runner,
	})

	if resp.Status != model.CompileStatusOK {
		t.Fatalf("status = %s, reason = %s", resp.Status, resp.Reason)
	}
	if len(resp.Artifacts) != 3 {
		t.Fatalf("artifacts = %+v", resp.Artifacts)
	}
	if resp.Artifacts[0].Name != "Main" || resp.Artifacts[0].Mode != "exec" {
		t.Fatalf("wrapper artifact = %+v", resp.Artifacts[0])
	}
	if resp.Artifacts[1].Name != "Main_app/Main.so" || resp.Artifacts[1].Mode != "exec" {
		t.Fatalf("main shared object artifact = %+v", resp.Artifacts[1])
	}
}

func TestMercuryCompilerUsesModuleMakeTarget(t *testing.T) {
	workDir := t.TempDir()
	if err := os.WriteFile(filepath.Join(workDir, "main.m"), []byte(":- module main.\n"), 0o644); err != nil {
		t.Fatal(err)
	}
	runner := &recordingCommandRunner{
		result: CommandResult{Status: model.CompileStatusOK},
		hook: func(workDir, _ string, _ []string, _ []string) {
			if err := os.WriteFile(filepath.Join(workDir, "main"), []byte("binary"), 0o755); err != nil {
				t.Fatal(err)
			}
		},
	}

	compiler, ok := lookupCompiler("mercury")
	if !ok {
		t.Fatal("missing mercury compiler")
	}
	resp := compiler.Compile(context.Background(), CompileJob{
		WorkDir: workDir,
		Target:  "Main",
		Request: &model.CompileRequest{Sources: []model.Source{{Name: "main.m"}}},
		Runner:  runner,
	})

	if resp.Status != model.CompileStatusOK {
		t.Fatalf("status = %s, reason = %s", resp.Status, resp.Reason)
	}
	wantArgs := []string{"--make", "--grade", "hlc.gc", "main"}
	if !reflect.DeepEqual(runner.commands[0].args, wantArgs) {
		t.Fatalf("runner args = %#v, want %#v", runner.commands[0].args, wantArgs)
	}
	if len(resp.Artifacts) != 1 || resp.Artifacts[0].Name != "Main" || resp.Artifacts[0].Mode != "exec" {
		t.Fatalf("artifacts = %+v", resp.Artifacts)
	}
}

func TestValaCompilerDoesNotPassUnsupportedOptimizationFlag(t *testing.T) {
	workDir := t.TempDir()
	if err := os.WriteFile(filepath.Join(workDir, "Main.vala"), []byte("int main() { return 0; }\n"), 0o644); err != nil {
		t.Fatal(err)
	}
	runner := &recordingCommandRunner{
		result: CommandResult{Status: model.CompileStatusOK},
		hook: func(workDir, _ string, _ []string, _ []string) {
			if err := os.WriteFile(filepath.Join(workDir, "Main"), []byte("binary"), 0o755); err != nil {
				t.Fatal(err)
			}
		},
	}

	compiler, ok := lookupCompiler("vala")
	if !ok {
		t.Fatal("missing vala compiler")
	}
	resp := compiler.Compile(context.Background(), CompileJob{
		WorkDir: workDir,
		Target:  "Main",
		Request: &model.CompileRequest{Sources: []model.Source{{Name: "Main.vala"}}},
		Runner:  runner,
	})

	if resp.Status != model.CompileStatusOK {
		t.Fatalf("status = %s, reason = %s", resp.Status, resp.Reason)
	}
	for _, arg := range runner.commands[0].args {
		if arg == "-O" {
			t.Fatalf("vala args must not include unsupported -O flag: %#v", runner.commands[0].args)
		}
	}
}

func TestPythonLikeCompilerCollectsPythonArtifacts(t *testing.T) {
	workDir := t.TempDir()
	if err := os.WriteFile(filepath.Join(workDir, "Main.py"), []byte("print(1)"), 0o644); err != nil {
		t.Fatal(err)
	}
	runner := &recordingCommandRunner{
		result: CommandResult{Status: model.CompileStatusOK},
		hook: func(workDir, _ string, _ []string, _ []string) {
			if err := os.WriteFile(filepath.Join(workDir, "Main.pyc"), []byte("bytecode"), 0o644); err != nil {
				t.Fatal(err)
			}
		},
	}

	resp := pythonLikeCompiler{interpreter: "python3"}.Compile(context.Background(), CompileJob{
		WorkDir: workDir,
		Request: &model.CompileRequest{Sources: []model.Source{{Name: "Main.py"}}},
		Runner:  runner,
	})

	if resp.Status != model.CompileStatusOK {
		t.Fatalf("status = %s, reason = %s", resp.Status, resp.Reason)
	}
	if len(runner.commands) != 1 {
		t.Fatalf("runner commands = %+v", runner.commands)
	}
	if want := []string{"-I", "-S", "-m", "compileall", "-q", "-b", "--invalidation-mode", "checked-hash", "--", "Main.py"}; !reflect.DeepEqual(runner.commands[0].args, want) {
		t.Fatalf("runner args = %#v, want %#v", runner.commands[0].args, want)
	}
	if len(resp.Artifacts) != 2 {
		t.Fatalf("artifacts = %+v", resp.Artifacts)
	}
}

func TestElmCompilerWritesProjectAndNodeWrapper(t *testing.T) {
	workDir := t.TempDir()
	if err := os.WriteFile(filepath.Join(workDir, "Main.elm"), []byte("port module Main exposing (main)\n"), 0o644); err != nil {
		t.Fatal(err)
	}
	runner := &recordingCommandRunner{
		result: CommandResult{Status: model.CompileStatusOK},
		hook: func(_ string, _ string, args, _ []string) {
			if err := os.WriteFile(args[len(args)-1], []byte("var Elm = { Main: { init: function () { return { ports: {} }; } } };"), 0o644); err != nil {
				t.Fatal(err)
			}
		},
	}

	resp := elmCompiler{}.Compile(context.Background(), CompileJob{
		WorkDir: workDir,
		Target:  "Main",
		Request: &model.CompileRequest{Sources: []model.Source{{Name: "Main.elm"}}},
		Runner:  runner,
	})

	if resp.Status != model.CompileStatusOK {
		t.Fatalf("status = %s, reason = %s", resp.Status, resp.Reason)
	}
	if len(runner.commands) != 1 {
		t.Fatalf("runner commands = %+v", runner.commands)
	}
	wantArgs := []string{"make", filepath.Join(workDir, "Main.elm"), "--output", filepath.Join(workDir, "aonohako-elm-compiled.js")}
	if !reflect.DeepEqual(runner.commands[0].args, wantArgs) {
		t.Fatalf("runner args = %#v, want %#v", runner.commands[0].args, wantArgs)
	}
	if !reflect.DeepEqual(runner.commands[0].env, []string{"HOME=" + filepath.Join(workDir, ".home"), "GHCRTS=-N1"}) {
		t.Fatalf("runner env = %#v", runner.commands[0].env)
	}
	if _, err := os.Stat(filepath.Join(workDir, "elm.json")); err != nil {
		t.Fatalf("elm.json was not written: %v", err)
	}
	if len(resp.Artifacts) != 1 || resp.Artifacts[0].Name != "Main.js" {
		t.Fatalf("artifacts = %+v", resp.Artifacts)
	}
	body, err := util.DecodeB64(resp.Artifacts[0].DataB64)
	if err != nil {
		t.Fatal(err)
	}
	if !strings.Contains(string(body), `fs.readFileSync(0, "utf8")`) || !strings.Contains(string(body), "__aonohakoElm.Main.init") || !strings.Contains(string(body), "__aonohakoPorts.stdin.send") {
		t.Fatalf("elm wrapper missing runtime bridge: %s", string(body))
	}
}

func TestReScriptCompilerCollectsMainAndHelperJS(t *testing.T) {
	workDir := t.TempDir()
	if err := os.WriteFile(filepath.Join(workDir, "Main.res"), []byte("Console.log(\"ok\")\n"), 0o644); err != nil {
		t.Fatal(err)
	}
	runner := &recordingCommandRunner{
		result: CommandResult{Status: model.CompileStatusOK},
		hook: func(workDir, _ string, _ []string, _ []string) {
			outDir := filepath.Join(workDir, "lib", "js")
			if err := os.MkdirAll(outDir, 0o755); err != nil {
				t.Fatal(err)
			}
			if err := os.WriteFile(filepath.Join(outDir, "Main.js"), []byte("require('./Helper.js');\nconsole.log('ok');\n"), 0o644); err != nil {
				t.Fatal(err)
			}
			if err := os.WriteFile(filepath.Join(outDir, "Helper.js"), []byte("exports.value = 'ok';\n"), 0o644); err != nil {
				t.Fatal(err)
			}
		},
	}

	resp := reScriptCompiler{}.Compile(context.Background(), CompileJob{
		WorkDir: workDir,
		Target:  "Main",
		Request: &model.CompileRequest{Sources: []model.Source{{Name: "Main.res"}}},
		Runner:  runner,
	})

	if resp.Status != model.CompileStatusOK {
		t.Fatalf("status = %s, reason = %s", resp.Status, resp.Reason)
	}
	if len(runner.commands) != 1 {
		t.Fatalf("runner commands = %+v", runner.commands)
	}
	if !reflect.DeepEqual(runner.commands[0].args, []string{"build"}) {
		t.Fatalf("runner args = %#v", runner.commands[0].args)
	}
	if _, err := os.Stat(filepath.Join(workDir, "rescript.json")); err != nil {
		t.Fatalf("rescript.json was not written: %v", err)
	}
	if len(resp.Artifacts) != 2 {
		t.Fatalf("artifacts = %+v", resp.Artifacts)
	}
	if got := []string{resp.Artifacts[0].Name, resp.Artifacts[1].Name}; !reflect.DeepEqual(got, []string{"Main.js", "Helper.js"}) {
		t.Fatalf("artifact names = %#v", got)
	}
}

func TestPureScriptCompilerWritesSpagoProjectAndCollectsOutput(t *testing.T) {
	workDir := t.TempDir()
	if err := os.WriteFile(filepath.Join(workDir, "Main.purs"), []byte("module Main where\n"), 0o644); err != nil {
		t.Fatal(err)
	}
	runner := &recordingCommandRunner{
		result: CommandResult{Status: model.CompileStatusOK},
		hook: func(workDir, _ string, _ []string, _ []string) {
			if _, err := os.Stat(filepath.Join(workDir, "src", "Main.purs")); err != nil {
				t.Fatalf("Main.purs was not copied into src: %v", err)
			}
			for name, want := range map[string][]byte{"Judge.purs": pureScriptJudgeSource, "Judge.js": pureScriptJudgeFFI} {
				got, err := os.ReadFile(filepath.Join(workDir, "src", name))
				if err != nil || string(got) != string(want) {
					t.Fatalf("default project missing %s: %v", name, err)
				}
			}
			outDir := filepath.Join(workDir, "output", "Main")
			if err := os.MkdirAll(outDir, 0o755); err != nil {
				t.Fatal(err)
			}
			if err := os.WriteFile(filepath.Join(outDir, "index.js"), []byte("exports.main = function () {};\n"), 0o644); err != nil {
				t.Fatal(err)
			}
		},
	}

	resp := pureScriptCompiler{}.Compile(context.Background(), CompileJob{
		WorkDir: workDir,
		Target:  "Main",
		Request: &model.CompileRequest{Sources: []model.Source{{Name: "Main.purs"}}},
		Runner:  runner,
	})

	if resp.Status != model.CompileStatusOK {
		t.Fatalf("status = %s, reason = %s", resp.Status, resp.Reason)
	}
	if len(runner.commands) != 1 {
		t.Fatalf("runner commands = %+v", runner.commands)
	}
	if !reflect.DeepEqual(runner.commands[0].args, []string{"build"}) {
		t.Fatalf("runner args = %#v", runner.commands[0].args)
	}
	pureScriptHome := filepath.Join(workDir, ".purescript-home")
	if !reflect.DeepEqual(runner.commands[0].env, []string{"HOME=" + pureScriptHome, "XDG_CACHE_HOME=" + filepath.Join(pureScriptHome, ".cache")}) {
		t.Fatalf("runner env = %#v", runner.commands[0].env)
	}
	if _, err := os.Stat(filepath.Join(workDir, "spago.yaml")); err != nil {
		t.Fatalf("spago.yaml was not written: %v", err)
	}
	if len(resp.Artifacts) != 2 {
		t.Fatalf("artifacts = %+v", resp.Artifacts)
	}
	if got := []string{resp.Artifacts[0].Name, resp.Artifacts[1].Name}; !reflect.DeepEqual(got, []string{"Main.js", "output/Main/index.js"}) {
		t.Fatalf("artifact names = %#v", got)
	}
	body, err := util.DecodeB64(resp.Artifacts[0].DataB64)
	if err != nil {
		t.Fatal(err)
	}
	if !strings.Contains(string(body), `require("./output/Main/index.js").main();`) {
		t.Fatalf("wrapper body = %s", string(body))
	}
}

func TestNativeCompilerUsesRunnerAndReadsExecutable(t *testing.T) {
	workDir := t.TempDir()
	sourcePath := filepath.Join(workDir, "Main.c")
	if err := os.WriteFile(sourcePath, []byte("int main(void){return 0;}"), 0o644); err != nil {
		t.Fatal(err)
	}
	runner := &recordingCommandRunner{
		result: CommandResult{Status: model.CompileStatusOK},
		hook: func(workDir, _ string, _ []string, _ []string) {
			if err := os.WriteFile(filepath.Join(workDir, "Main"), []byte("binary"), 0o755); err != nil {
				t.Fatal(err)
			}
		},
	}

	resp := nativeCompiler{
		exts: []string{".c"},
		bin:  "gcc",
		flags: func(CompileJob) []string {
			return []string{"-O2", "-DONLINE_JUDGE=1"}
		},
	}.Compile(context.Background(), CompileJob{
		WorkDir: workDir,
		Target:  "Main",
		Request: &model.CompileRequest{Sources: []model.Source{{Name: "Main.c"}}},
		Runner:  runner,
	})

	if resp.Status != model.CompileStatusOK {
		t.Fatalf("status = %s, reason = %s", resp.Status, resp.Reason)
	}
	if len(resp.Artifacts) != 1 || resp.Artifacts[0].Name != "Main" || resp.Artifacts[0].Mode != "exec" {
		t.Fatalf("artifacts = %+v", resp.Artifacts)
	}
	if len(runner.commands) != 1 {
		t.Fatalf("runner commands = %+v", runner.commands)
	}
	wantArgs := []string{sourcePath, "-O2", "-DONLINE_JUDGE=1", "-o", "Main"}
	if got := runner.commands[0].args; !reflect.DeepEqual(got, wantArgs) {
		t.Fatalf("runner args = %#v, want %#v", got, wantArgs)
	}
}

func TestScriptCheckCompilerUsesRunnerForEverySource(t *testing.T) {
	workDir := t.TempDir()
	for _, name := range []string{"A.rb", "B.rb", "data.txt"} {
		if err := os.WriteFile(filepath.Join(workDir, name), []byte("puts 1"), 0o644); err != nil {
			t.Fatal(err)
		}
	}
	runner := &recordingCommandRunner{result: CommandResult{Status: model.CompileStatusOK}}

	resp := scriptCheckCompiler{exts: []string{".rb"}, noSourceReason: "no ruby sources", bin: "ruby", prefix: []string{"-c"}}.Compile(context.Background(), CompileJob{
		WorkDir: workDir,
		Request: &model.CompileRequest{Sources: []model.Source{{Name: "A.rb"}, {Name: "B.rb"}, {Name: "data.txt"}}},
		Runner:  runner,
	})

	if resp.Status != model.CompileStatusOK {
		t.Fatalf("status = %s, reason = %s", resp.Status, resp.Reason)
	}
	if len(runner.commands) != 2 {
		t.Fatalf("runner commands = %+v", runner.commands)
	}
	if len(resp.Artifacts) != 3 {
		t.Fatalf("artifacts = %+v, want source and data artifacts", resp.Artifacts)
	}
	if want := []string{"-c", filepath.Join(workDir, "A.rb")}; !reflect.DeepEqual(runner.commands[0].args, want) {
		t.Fatalf("first runner args = %#v, want %#v", runner.commands[0].args, want)
	}
	if want := []string{"-c", filepath.Join(workDir, "B.rb")}; !reflect.DeepEqual(runner.commands[1].args, want) {
		t.Fatalf("second runner args = %#v, want %#v", runner.commands[1].args, want)
	}
}

func TestCheckedSourcesCompilerUsesRunnerAndCollectsArtifacts(t *testing.T) {
	workDir := t.TempDir()
	sourcePath := filepath.Join(workDir, "Main.foo")
	if err := os.WriteFile(sourcePath, []byte("payload"), 0o644); err != nil {
		t.Fatal(err)
	}
	runner := &recordingCommandRunner{result: CommandResult{Status: model.CompileStatusOK, Stdout: "out", Stderr: "err"}}

	resp := checkedSourcesCompiler{
		exts:           []string{".foo"},
		noSourceReason: "no foo sources",
		bin:            "checker",
		prefix:         []string{"--lint"},
		env:            []string{"CHECKER_ENV=1"},
	}.Compile(context.Background(), CompileJob{
		WorkDir: workDir,
		Request: &model.CompileRequest{Sources: []model.Source{{Name: "Main.foo"}}},
		Runner:  runner,
	})

	if resp.Status != model.CompileStatusOK {
		t.Fatalf("status = %s, reason = %s", resp.Status, resp.Reason)
	}
	if resp.Stdout != "out" || resp.Stderr != "err" {
		t.Fatalf("captured output = (%q, %q)", resp.Stdout, resp.Stderr)
	}
	if len(resp.Artifacts) != 1 || resp.Artifacts[0].Name != "Main.foo" {
		t.Fatalf("artifacts = %+v", resp.Artifacts)
	}
	if len(runner.commands) != 1 {
		t.Fatalf("runner commands = %+v", runner.commands)
	}
	got := runner.commands[0]
	if got.workDir != workDir || got.bin != "checker" {
		t.Fatalf("runner command = %+v", got)
	}
	if want := []string{"--lint", sourcePath}; !reflect.DeepEqual(got.args, want) {
		t.Fatalf("runner args = %#v, want %#v", got.args, want)
	}
	if want := []string{"CHECKER_ENV=1"}; !reflect.DeepEqual(got.env, want) {
		t.Fatalf("runner env = %#v, want %#v", got.env, want)
	}
}

func TestPassThroughCompilerRequiresMatchingSource(t *testing.T) {
	workDir := t.TempDir()
	if err := os.WriteFile(filepath.Join(workDir, "Main.scm"), []byte("(display 1)"), 0o644); err != nil {
		t.Fatal(err)
	}

	resp := passThroughCompiler{exts: []string{".scm"}, noSourceReason: "no scheme sources"}.Compile(context.Background(), CompileJob{
		WorkDir: workDir,
		Request: &model.CompileRequest{Sources: []model.Source{{Name: "Main.scm"}}},
	})
	if resp.Status != model.CompileStatusOK {
		t.Fatalf("status = %s, reason = %s", resp.Status, resp.Reason)
	}
	if len(resp.Artifacts) != 1 || resp.Artifacts[0].Name != "Main.scm" {
		t.Fatalf("artifacts = %+v", resp.Artifacts)
	}

	resp = passThroughCompiler{exts: []string{".scm"}, noSourceReason: "no scheme sources"}.Compile(context.Background(), CompileJob{
		WorkDir: workDir,
		Request: &model.CompileRequest{Sources: []model.Source{{Name: "Main.txt"}}},
	})
	if resp.Status != model.CompileStatusInvalid || resp.Reason != "no scheme sources" {
		t.Fatalf("missing source response = %+v", resp)
	}
}

func TestPicoLispCompilerPassesThroughDotLSource(t *testing.T) {
	workDir := t.TempDir()
	if err := os.WriteFile(filepath.Join(workDir, "Main.l"), []byte("(prinl \"ok\")\n"), 0o644); err != nil {
		t.Fatal(err)
	}
	compiler, ok := compileRegistry["picolisp"]
	if !ok {
		t.Fatal("picolisp compiler missing from registry")
	}

	resp := compiler.Compile(context.Background(), CompileJob{
		WorkDir: workDir,
		Request: &model.CompileRequest{Sources: []model.Source{{Name: "Main.l"}}},
	})
	if resp.Status != model.CompileStatusOK || len(resp.Artifacts) != 1 || resp.Artifacts[0].Name != "Main.l" {
		t.Fatalf("picolisp compile response = %+v, want preserved Main.l artifact", resp)
	}

	resp = compiler.Compile(context.Background(), CompileJob{
		WorkDir: workDir,
		Request: &model.CompileRequest{Sources: []model.Source{{Name: "Main.lisp"}}},
	})
	if resp.Status != model.CompileStatusInvalid || resp.Reason != "no picolisp sources" {
		t.Fatalf("picolisp wrong-extension response = %+v", resp)
	}
}
