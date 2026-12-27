package execute

import (
	"encoding/base64"
	"fmt"
	"os"
	"path/filepath"
	"strconv"
	"strings"

	"aonohako/internal/config"
	"aonohako/internal/model"
	"aonohako/internal/profiles"
	"aonohako/internal/pythonpolicy"
)

// The default launcher is part of existing Durante runtime option IDs. Keep
// its exact command intact when no override is requested. Both launchers use
// compileall's sibling bytecode when available and fall back to source.
const pythonLoadBytecode = `def _run_python_main(path):
    code = None
    if path.lower().endswith(".py"):
        try:
            code = importlib.machinery.SourcelessFileLoader("__main__", path + "c").get_code("__main__")
        except (ImportError, OSError, EOFError, ValueError):
            pass
    if code is None:
`

const pythonRelocateBytecode = `    # compileall and execution use different workspaces. Relocate nested code
    # as well so tracebacks and source inspection survive a later chdir().
    original_filename = code.co_filename
    def relocate_code(value):
        if not isinstance(value, types.CodeType) or value.co_filename != original_filename:
            return value
        return value.replace(co_filename=path, co_consts=tuple(relocate_code(item) for item in value.co_consts))
    code = relocate_code(code)
`

const pythonRunMain = pythonLoadBytecode + `        return runpy.run_path(path, run_name="__main__")
` + pythonRelocateBytecode + `    main = types.ModuleType("__main__")
    main.__file__ = path
    main.__package__ = ""
    main.__cached__ = None
    previous_main = sys.modules["__main__"]
    previous_argv0 = sys.argv[0]
    try:
        sys.modules["__main__"] = main
        sys.argv[0] = path
        exec(code, main.__dict__)
    finally:
        sys.modules["__main__"] = previous_main
        sys.argv[0] = previous_argv0
_run_python_main(path)
`

// The module name is a separate launcher argument, never Python source.
// Match runpy's temporary module and argv[0] for sibling bytecode too.
const pythonRunNamedModule = pythonLoadBytecode + `        return runpy.run_path(path, run_name=name)
` + pythonRelocateBytecode + `    module = types.ModuleType(name)
    module.__file__ = path
    module.__package__ = ""
    module.__cached__ = None
    missing = object()
    previous = sys.modules.get(name, missing)
    previous_argv0 = sys.argv[0]
    try:
        sys.modules[name] = module
        sys.argv[0] = path
        exec(code, module.__dict__)
    finally:
        if previous is missing:
            sys.modules.pop(name, None)
        else:
            sys.modules[name] = previous
        sys.argv[0] = previous_argv0
name = sys.argv.pop(1)
_run_python_main(path)
`

// Some contestant drivers inspect a sibling file before importing it. Keep
// normal import resolution and caching, changing only that file's execution.
const pythonOverrideImport = `run_name = sys.argv.pop(1)
target_name = sys.argv.pop(1)
target_base = os.path.join(os.path.dirname(os.path.abspath(path)), target_name)

class _TargetImport:
    def find_spec(self, fullname, path, target=None):
        if fullname != target_name or path is not None:
            return None
        spec = importlib.machinery.PathFinder.find_spec(fullname)
        if spec is not None and spec.origin in (target_base + ".py", target_base + ".pyc"):
            spec.loader.exec_module = self.exec_module
        return spec

    def exec_module(self, module):
        code = module.__spec__.loader.get_code(target_name)
        module.__name__ = run_name
        missing = object()
        previous = sys.modules.get(run_name, missing)
        try:
            sys.modules[run_name] = module
            exec(code, module.__dict__)
        finally:
            if previous is missing:
                sys.modules.pop(run_name, None)
            else:
                sys.modules[run_name] = previous

sys.meta_path.insert(sys.meta_path.index(importlib.machinery.PathFinder), _TargetImport())
`

const pythonStdlibSetup = `import importlib.machinery, os, runpy, site, sys, types
path = sys.argv.pop(1)
site.setquit()
site.setcopyright()
site.sethelper()
sys.path.insert(0, os.path.dirname(path))
`

const pythonTrustedSitecustomizePath = "/usr/local/lib/aonohako/python/sitecustomize.py"

// Octave only captures plots for the canonical image sidecar explicitly
// requested by the control plane. Other sidecar files do not opt in.
func octaveImageCaptureEnabled(req *model.RunRequest) bool {
	if req == nil {
		return false
	}
	for _, output := range req.SidecarOutputs {
		if output.Path == "__img__/images.jsonl" {
			return true
		}
	}
	return false
}

const pythonInstalledSetup = `import importlib.machinery, importlib.util, os, runpy, site, sys, types
path = sys.argv.pop(1)
trusted_sitecustomize_path = sys.argv.pop(1)
site.setquit()
site.setcopyright()
site.sethelper()
for system_site in site.getsitepackages():
    site.addsitedir(system_site)
site.addsitedir(os.path.dirname(trusted_sitecustomize_path))
spec = importlib.util.spec_from_file_location("sitecustomize", trusted_sitecustomize_path)
if spec is None or spec.loader is None:
    raise ImportError("cannot load trusted sitecustomize")
trusted_sitecustomize = importlib.util.module_from_spec(spec)
sys.modules["sitecustomize"] = trusted_sitecustomize
spec.loader.exec_module(trusted_sitecustomize)
sys.path.insert(0, os.path.dirname(path))
`

const (
	pythonStdlibRunner    = pythonStdlibSetup + pythonRunMain
	pythonInstalledRunner = pythonInstalledSetup + pythonRunMain
)

func buildCommand(primaryPath, lang string, req *model.RunRequest) []string {
	return buildCommandWithRuntimeTuning(primaryPath, lang, req, config.DefaultRuntimeTuningConfig())
}

func buildCommandWithRuntimeTuning(primaryPath, lang string, req *model.RunRequest, tuning config.RuntimeTuningConfig) []string {
	tuning = tuning.WithSafeDefaults()
	ertsBin := ""
	erlangRuntime := "erl"
	if matches, err := filepath.Glob("/usr/lib/erlang/erts-*/bin/erlexec"); err == nil && len(matches) > 0 {
		erlangRuntime = matches[len(matches)-1]
		ertsBin = filepath.Dir(erlangRuntime)
	}

	switch lang {
	case "binary", "go-binary", "mojo-binary", "chicken-scheme", "c3":
		return []string{primaryPath}
	case "pony-binary":
		return []string{primaryPath, "--ponymaxthreads=1"}
	case "bash":
		return []string{"/bin/bash", "--noprofile", "--norc", primaryPath}
	case "posix-sh":
		return []string{"/bin/dash", primaryPath}
	case "zsh":
		return []string{"/usr/bin/zsh", "-d", "-f", primaryPath}
	case "fish":
		return []string{"/usr/bin/fish", "--no-config", "--private", primaryPath}
	case "powershell":
		return []string{"pwsh", "-NoLogo", "-NoProfile", "-NonInteractive", "-File", primaryPath}
	case "chapel-binary":
		return []string{"env", "CHPL_RT_NUM_THREADS_PER_LOCALE=1", primaryPath, "-nl", "1"}
	case "algol68":
		return []string{"a68g", "--quiet", "--no-compile", "-O0", "--run", "--file", primaryPath, "--no-pragmats"}
	case "aheui":
		return []string{
			"python3",
			"-c",
			"import io, sys\n" +
				"from contextlib import redirect_stderr\n" +
				"from aheui.aheui import entry_point\n" +
				"stderr = io.StringIO()\n" +
				"with redirect_stderr(stderr):\n" +
				"    code = entry_point(['aheui', sys.argv[1]])\n" +
				"body = stderr.getvalue().replace('\\r', '')\n" +
				"sys.stderr.write(body)\n" +
				"trimmed = '\\n'.join(line for line in body.splitlines() if line.strip())\n" +
				"if code == 0 or trimmed in ('', '[Warning:VirtualMachine] Running without rlib/jit.'):\n" +
				"    raise SystemExit(0)\n" +
				"raise SystemExit(code)\n",
			primaryPath,
		}
	case "apecode":
		return []string{"apecc", "--run", primaryPath}
	case "clojure":
		xmx := jvmHeapMB(req.Limits.MemoryMB, tuning)
		directMB := jvmDirectMemoryMB(req.Limits.MemoryMB)
		return []string{
			"java",
			fmt.Sprintf("-Xmx%dm", xmx),
			"-Xss1m",
			"-XX:+UseSerialGC",
			"-XX:ReservedCodeCacheSize=32m",
			fmt.Sprintf("-XX:MaxDirectMemorySize=%dm", directMB),
			"-XX:MaxMetaspaceSize=192m",
			"-XX:CompressedClassSpaceSize=64m",
			"-Dfile.encoding=UTF-8",
			"-DONLINE_JUDGE=1",
			"-cp",
			"/usr/share/java/clojure-1.12.jar",
			"clojure.main",
			primaryPath,
		}
	case "python", "pypy":
		interpreter := "python3"
		if lang == "pypy" {
			interpreter = "pypy3"
		}
		setup := pythonStdlibSetup
		args := []string{primaryPath}
		if pythonpolicy.EffectiveLibraryMode(req.PythonLibraryMode) == pythonpolicy.LibraryModeInstalled {
			setup = pythonInstalledSetup
			args = append(args, pythonTrustedSitecustomizePath)
		}
		runner := pythonRunMain
		switch {
		case req.PythonModuleTarget != "":
			runner = pythonOverrideImport + pythonRunMain
			args = append(args, req.PythonModuleName, req.PythonModuleTarget)
		case req.PythonModuleName != "" && req.PythonModuleName != "__main__":
			runner = pythonRunNamedModule
			args = append(args, req.PythonModuleName)
		}
		return append([]string{interpreter, "-I", "-S", "-c", setup + runner}, args...)
	case "racket":
		return []string{"racket", primaryPath}
	case "scheme":
		return []string{"chibi-scheme", primaryPath}
	case "chez-scheme":
		return []string{"/usr/bin/chezscheme", "--quiet", "--script", primaryPath}
	case "guile":
		return []string{"env", "GUILE_AUTO_COMPILE=0", "/usr/bin/guile-3.0", "--no-auto-compile", "--no-debug", "-q", "-s", primaryPath}
	case "smlnj":
		return []string{
			"/opt/smlnj/bin/.run/run.amd64-linux",
			"@SMLquiet",
			"@SMLload=/usr/local/lib/aonohako/smlnj-run",
			primaryPath,
		}
	case "awk":
		return []string{"gawk", "--sandbox", "-f", primaryPath}
	case "tcl":
		return []string{"tclsh", primaryPath}
	case "gdl":
		entry := strings.TrimSpace(req.EntryPoint)
		if entry == "" {
			entry = "main"
		}
		return []string{"aonohako-gdl-run", primaryPath, entry}
	case "octave":
		if octaveImageCaptureEnabled(req) {
			// Pass the path as data and invoke a script, preserving empty argv.
			// Plotting needs the installed function path, but no startup files.
			return []string{"env", "AONOHAKO_OCTAVE_ENTRY=" + base64.StdEncoding.EncodeToString([]byte(primaryPath)),
				"octave-cli", "--quiet", "--no-gui", "--no-history", "--no-init-file", "--no-site-file",
				"/usr/local/lib/aonohako/octave/plot_capture.m"}
		}
		return []string{"octave-cli", "--quiet", "--no-gui", "--no-history", "--no-init-file", "--no-init-path", primaryPath}
	case "vhdl":
		top := strings.TrimSpace(req.EntryPoint)
		if top == "" {
			top = "main_tb"
		}
		return []string{"aonohako-vhdl-run", primaryPath, top}
	case "verilog":
		return []string{"vvp", primaryPath}
	case "erlang":
		schedulerArg := fmt.Sprintf("%d:%d", tuning.ErlangSchedulers, tuning.ErlangSchedulers)
		asyncThreadsArg := fmt.Sprintf("%d", tuning.ErlangAsyncThreads)
		module := "main"
		function := "main"
		entryPoint := strings.TrimSpace(req.EntryPoint)
		if entryPoint != "" {
			if left, right, ok := strings.Cut(entryPoint, ":"); ok {
				module = left
				function = right
			} else {
				module = entryPoint
			}
		}
		module = strings.TrimSuffix(filepath.Base(strings.TrimSpace(module)), filepath.Ext(strings.TrimSpace(module)))
		function = strings.TrimSpace(function)
		if module == "" {
			module = "main"
		}
		if function == "" {
			function = "main"
		}
		if ertsBin != "" {
			return []string{
				"env",
				"EMU=beam",
				"ROOTDIR=/usr/lib/erlang",
				"BINDIR=" + ertsBin,
				"PROGNAME=erl",
				"ERL_AFLAGS=" + erlangAFlags(tuning),
				erlangRuntime,
				"+S",
				schedulerArg,
				"+A",
				asyncThreadsArg,
				"-noshell",
				"-pa",
				primaryPath,
				"-s",
				module,
				function,
				"-s",
				"init",
				"stop",
			}
		}
		return []string{erlangRuntime, "+S", schedulerArg, "+A", asyncThreadsArg, "-noshell", "-pa", primaryPath, "-s", module, function, "-s", "init", "stop"}
	case "prolog":
		return []string{"swipl", "-q", "-f", primaryPath, "-g", "main", "-t", "halt"}
	case "picat":
		return []string{"env", "PICATPATH=", "picat", primaryPath}
	case "lisp":
		dynamicSpaceMB := max(64, req.Limits.MemoryMB/2)
		if dynamicSpaceMB > 512 {
			dynamicSpaceMB = 512
		}
		return []string{"sbcl", "--noinform", "--dynamic-space-size", fmt.Sprintf("%d", dynamicSpaceMB), "--script", primaryPath}
	case "picolisp":
		return []string{"pil", primaryPath, "-bye"}
	case "rocq", "coq", "lean4", "agda", "dafny", "why3", "isabelle", "fstar", "alloy", "acl2", "kframework":
		// These are proof/check profiles. The compile phase already performed
		// the verification step, so execute only preserves the compile/execute
		// API contract.
		return []string{"true"}
	case "vbnet":
		return []string{"dotnet", primaryPath}
	case "vb6":
		return []string{"aonohako-vb6-run", primaryPath}
	case "gleam":
		return []string{"aonohako-gleam-run", primaryPath}
	case "cuda-ocelot":
		return []string{"aonohako-cuda-ocelot-run", primaryPath}
	case "graphql":
		return []string{"aonohako-graphql-run", primaryPath}
	case "tla":
		return []string{"aonohako-tla-run", primaryPath}
	case "groovy":
		mainClass, err := normalizeJVMMainClass(req.EntryPoint, "Main")
		if err != nil {
			return nil
		}
		groovyClasspath := []string{primaryPath}
		for _, pattern := range []string{
			"/usr/share/groovy/embeddable/groovy-all*.jar",
			"/usr/share/java/groovy-all*.jar",
			"/usr/share/java/groovy*.jar",
		} {
			if matches, err := filepath.Glob(pattern); err == nil {
				groovyClasspath = append(groovyClasspath, matches...)
			}
		}
		if len(groovyClasspath) == 1 {
			groovyClasspath = append(groovyClasspath,
				"/usr/share/groovy/embeddable/groovy-all.jar",
				"/usr/share/java/groovy-all.jar",
				"/usr/share/java/groovy.jar",
			)
		}
		xmx := jvmHeapMB(req.Limits.MemoryMB, tuning)
		directMB := jvmDirectMemoryMB(req.Limits.MemoryMB)
		return []string{
			"java",
			fmt.Sprintf("-Xmx%dm", xmx),
			"-Xss1m",
			"-XX:+UseSerialGC",
			"-XX:ReservedCodeCacheSize=32m",
			fmt.Sprintf("-XX:MaxDirectMemorySize=%dm", directMB),
			"-XX:MaxMetaspaceSize=192m",
			"-XX:CompressedClassSpaceSize=64m",
			"-Dfile.encoding=UTF-8",
			"-DONLINE_JUDGE=1",
			"-cp",
			strings.Join(groovyClasspath, string(os.PathListSeparator)),
			mainClass,
		}
	case "scala", "scala3":
		mainClass, err := normalizeJVMMainClass(req.EntryPoint, "Main")
		if err != nil {
			return nil
		}
		scalaClasspath := []string{primaryPath}
		if lang == "scala3" {
			scalaClasspath = append(scalaClasspath, profiles.Scala3RuntimeClasspath)
		} else if matches, err := filepath.Glob("/usr/share/java/scala*.jar"); err == nil {
			scalaClasspath = append(scalaClasspath, matches...)
		}
		if len(scalaClasspath) == 1 {
			scalaClasspath = append(scalaClasspath, "/usr/share/java/scala-library.jar")
		}
		xmx := jvmHeapMB(req.Limits.MemoryMB, tuning)
		directMB := jvmDirectMemoryMB(req.Limits.MemoryMB)
		return []string{
			"java",
			fmt.Sprintf("-Xmx%dm", xmx),
			"-Xss1m",
			"-XX:+UseSerialGC",
			"-XX:ReservedCodeCacheSize=32m",
			fmt.Sprintf("-XX:MaxDirectMemorySize=%dm", directMB),
			"-XX:MaxMetaspaceSize=192m",
			"-XX:CompressedClassSpaceSize=64m",
			"-Dfile.encoding=UTF-8",
			"-DONLINE_JUDGE=1",
			"-cp",
			strings.Join(scalaClasspath, string(os.PathListSeparator)),
			mainClass,
		}
	case "java", "java25":
		xmx := jvmHeapMB(req.Limits.MemoryMB, tuning)
		directMB := jvmDirectMemoryMB(req.Limits.MemoryMB)
		metaspaceMB := jvmMetaspaceMB(req.Limits.MemoryMB)
		java := "java"
		// Java 21's shared archive raises resident memory near judge limits.
		// Keep its existing footprint unless the selected profile enables CDS.
		classSpace := "-XX:CompressedClassSpaceSize=64m"
		if lang == "java25" {
			java = filepath.Join(profiles.Java25Home, "bin", "java")
		} else if !tuning.Java21CDS {
			classSpace = "-XX:-UseCompressedClassPointers"
		}
		return []string{
			java,
			"-XX:ReservedCodeCacheSize=64m",
			classSpace,
			fmt.Sprintf("-Xmx%dm", xmx),
			fmt.Sprintf("-Xss%dk", tuning.JavaStackSizeKB),
			fmt.Sprintf("-XX:MaxDirectMemorySize=%dm", directMB),
			fmt.Sprintf("-XX:MaxMetaspaceSize=%dm", metaspaceMB),
			"-Dfile.encoding=UTF-8",
			"-XX:+UseSerialGC",
			"-DONLINE_JUDGE=1",
			"-jar",
			primaryPath,
		}
	case "javascript", "apl", "entry":
		limitMB := max(64, req.Limits.MemoryMB)
		oldSpaceMB := max(32, (limitMB*tuning.NodeOldSpacePercent)/100)
		semiSpaceMB := limitMB / 64
		if semiSpaceMB < 1 {
			semiSpaceMB = 1
		}
		if semiSpaceMB > tuning.NodeMaxSemiSpaceMB {
			semiSpaceMB = tuning.NodeMaxSemiSpaceMB
		}
		args := []string{
			"node",
			"--disable-wasm-trap-handler",
			fmt.Sprintf("--max-old-space-size=%d", oldSpaceMB),
			fmt.Sprintf("--max-semi-space-size=%d", semiSpaceMB),
			fmt.Sprintf("--stack-size=%d", tuning.NodeStackSizeKB),
		}
		switch lang {
		case "entry":
			return append(args, "--disallow-code-generation-from-strings", "--no-addons", "/usr/local/lib/aonohako/entry-runner.mjs", primaryPath, req.EntryMode)
		case "apl":
			return append(args, "/usr/local/bin/apl", "--script", "-f", primaryPath)
		default:
			return append(args, primaryPath)
		}
	case "julia":
		return []string{"julia", "--startup-file=no", "--history-file=no", "--compiled-modules=no", "--color=no", primaryPath}
	case "r":
		return []string{"/usr/lib/R/bin/exec/R", "--vanilla", "--slave", "-f", primaryPath}
	case "ruby":
		return []string{"ruby", primaryPath}
	case "php":
		return []string{"php", "-d", "display_errors=stderr", primaryPath}
	case "lua":
		return []string{"lua5.4", "-E", primaryPath}
	case "luajit":
		return []string{"luajit", "-E", primaryPath}
	case "quickjs":
		memoryBytes := int64(max(16, req.Limits.MemoryMB)) * 1024 * 1024
		return []string{
			"qjs",
			"--memory-limit", strconv.FormatInt(memoryBytes, 10),
			"--stack-size", "1048576",
			"--std",
			primaryPath,
		}
	case "perl":
		return []string{"perl", primaryPath}
	case "ocaml":
		return []string{"env", "OCAMLRUNPARAM=" + ocamlRunParam, primaryPath}
	case "elixir":
		elixirRoot := "/usr/lib/elixir/lib"
		if info, err := os.Stat(filepath.Join(elixirRoot, "elixir", "ebin")); err != nil || !info.IsDir() || ertsBin == "" {
			return []string{"env", "ERL_AFLAGS=" + erlangAFlags(tuning), "elixir", primaryPath}
		}
		return []string{
			"env",
			"EMU=beam",
			"ROOTDIR=/usr/lib/erlang",
			"BINDIR=" + ertsBin,
			"PROGNAME=erl",
			"ERL_AFLAGS=" + erlangAFlags(tuning),
			erlangRuntime,
			"-noshell",
			"-elixir_root",
			elixirRoot,
			"-pa",
			filepath.Join(elixirRoot, "elixir", "ebin"),
			"-s",
			"elixir",
			"start_cli",
			"-extra",
			primaryPath,
		}
	case "sqlite":
		dbPath := filepath.Join(filepath.Dir(primaryPath), ".aonohako.sqlite3")
		return []string{"sh", "-c", "exec sqlite3 \"$0\" \".read /dev/stdin\" \".read $1\"", dbPath, primaryPath}
	case "uhmlang":
		return []string{
			"env",
			fmt.Sprintf("GOMEMLIMIT=%dMiB", goMemoryLimitMB(req.Limits.MemoryMB, tuning)),
			fmt.Sprintf("GOGC=%d", tuning.GoGOGC),
			"/usr/bin/umjunsik-lang-go",
			primaryPath,
		}
	case "csharp", "fsharp":
		if strings.HasSuffix(strings.ToLower(primaryPath), ".dll") {
			return []string{"dotnet", primaryPath}
		}
		return []string{primaryPath}
	case "smalltalk":
		return []string{"gst", "-q", primaryPath}
	case "wren":
		return []string{"wren_cli", primaryPath}

	case "squirrel":
		return []string{"aonohako-squirrel", primaryPath}

	case "pari-gp":
		return []string{"aonohako-pari-gp", "-f", "-q", primaryPath}
	case "golfscript":
		// GolfScript string literals must not interpolate arbitrary Ruby code.
		return []string{"ruby", "/usr/local/lib/aonohako/golfscript.rb", "-n", primaryPath}
	case "haxe":
		return []string{"neko", primaryPath}
	case "raku":
		return []string{"raku", primaryPath}
	case "sed":
		return []string{"sed", "-f", primaryPath}
	case "bc":
		return []string{"bc", "-q", primaryPath}
	case "befunge":
		return []string{"python3", "/usr/local/lib/aonohako/befunge.py", primaryPath}
	case "j":
		return []string{"aonohako-j", primaryPath}
	case "lolcode":
		return []string{"lci", primaryPath}
	case "forth":
		return []string{"gforth", primaryPath, "-e", "bye"}
	case "deno":
		return []string{
			"deno",
			"run",
			"--cached-only",
			"--no-prompt",
			"--no-config",
			"--no-lock",
			"--no-npm",
			"--no-remote",
			"--node-modules-dir=none",
			"--deny-read",
			"--deny-write",
			"--deny-net",
			"--deny-env",
			"--deny-run",
			"--deny-ffi",
			"--deny-sys",
			"--deny-import",
			fmt.Sprintf("--v8-flags=--max-old-space-size=%d", config.DenoOldSpaceMB(req.Limits.MemoryMB, tuning)),
			primaryPath,
		}
	case "bun":
		return []string{
			"bun",
			"--smol",
			"--no-install",
			"--no-env-file",
			"--no-addons",
			"--no-macros",
			"--unhandled-rejections=strict",
			"--config=/dev/null",
			"run",
			primaryPath,
		}
	case "kotlin-jvm":
		directMB := jvmDirectMemoryMB(req.Limits.MemoryMB)
		metaspaceMB := jvmMetaspaceMB(req.Limits.MemoryMB)
		return []string{
			"java",
			"-Xms64m",
			fmt.Sprintf("-Xmx%dm", jvmHeapMB(req.Limits.MemoryMB, tuning)),
			"-Xss1m",
			"-XX:+UseSerialGC",
			fmt.Sprintf("-XX:MaxDirectMemorySize=%dm", directMB),
			fmt.Sprintf("-XX:MaxMetaspaceSize=%dm", metaspaceMB),
			"-XX:CompressedClassSpaceSize=64m",
			"-XX:ReservedCodeCacheSize=32m",
			"-DONLINE_JUDGE=1",
			"-jar",
			primaryPath,
		}
	case "duckdb":
		return []string{"aonohako-duckdb-run", primaryPath}
	case "bqn":
		return []string{"bqn", primaryPath}
	case "uiua":
		return []string{"uiua", "run", primaryPath, "--no-format"}
	case "janet":
		return []string{"janet", primaryPath}
	case "whitespace":
		return []string{"python3", "/usr/local/lib/aonohako/whitespace.py", primaryPath}
	case "brainfuck":
		return []string{"python3", "/usr/local/lib/aonohako/brainfuck.py", primaryPath}
	case "malbolge":
		return []string{"python3", "/usr/local/lib/aonohako/malbolge.py", primaryPath}
	case "unlambda":
		return []string{"python3", "/usr/local/lib/aonohako/unlambda.py", primaryPath}
	case "shakespeare":
		return []string{"/opt/shakespeare/bin/python3", "/usr/local/lib/aonohako/shakespeare_run.py", primaryPath}
	case "piet":
		return []string{"npiet", "-q", primaryPath}
	case "lazyk":
		return []string{"lazyk", primaryPath}
	case "wasm":
		limitMB := max(16, req.Limits.MemoryMB)
		guestMemoryMB := max(1, limitMB-64)
		if limitMB <= 128 {
			guestMemoryMB = max(1, limitMB/2)
		}
		guestMemoryBytes := int64(guestMemoryMB) * 1024 * 1024
		return []string{
			"wasmtime",
			"run",
			"--dir=.",
			"-O", fmt.Sprintf("memory-reservation=%d", guestMemoryBytes),
			"-O", "memory-reservation-for-growth=0",
			"-O", fmt.Sprintf("memory-guard-size=%d", tuning.WasmtimeMemoryGuardBytes),
			"-W", fmt.Sprintf("max-memory-size=%d", guestMemoryBytes),
			"-W", "max-memories=1",
			"-W", "max-instances=1",
			"-W", "max-tables=1",
			"-W", "max-table-elements=65536",
			"-W", fmt.Sprintf("max-wasm-stack=%d", tuning.WasmtimeMaxWasmStackBytes),
			"-W", "trap-on-grow-failure=y",
			primaryPath,
		}
	case "assemblyscript":
		limitMB := max(16, req.Limits.MemoryMB)
		guestMemoryMB := max(1, limitMB-64)
		if limitMB <= 128 {
			guestMemoryMB = max(1, limitMB/2)
		}
		guestMemoryBytes := int64(guestMemoryMB) * 1024 * 1024
		return []string{
			"wasmtime",
			"run",
			"-O", fmt.Sprintf("memory-reservation=%d", guestMemoryBytes),
			"-O", "memory-reservation-for-growth=0",
			"-O", fmt.Sprintf("memory-guard-size=%d", tuning.WasmtimeMemoryGuardBytes),
			"-W", fmt.Sprintf("max-memory-size=%d", guestMemoryBytes),
			"-W", "max-memories=1",
			"-W", "max-instances=1",
			"-W", "max-tables=1",
			"-W", "max-table-elements=65536",
			"-W", fmt.Sprintf("max-wasm-stack=%d", tuning.WasmtimeMaxWasmStackBytes),
			"-W", "trap-on-grow-failure=y",
			primaryPath,
		}
	case "factor":
		return []string{
			"/opt/factor/factor",
			"-no-user-init",
			"-no-signals",
			"-q",
			"-datastack=256",
			"-retainstack=256",
			"-callstack=1024",
			"-callbacks=256",
			"-young=2",
			"-aging=4",
			"-tenured=192",
			"-codeheap=96",
			primaryPath,
		}
	case "text":
		return []string{"cat", primaryPath}
	default:
		return []string{primaryPath}
	}
}

func jvmHeapMB(memoryMB int, tuning config.RuntimeTuningConfig) int {
	tuning = tuning.WithSafeDefaults()
	return max(32, (max(0, memoryMB)*tuning.JVMHeapPercent)/100)
}

func jvmDirectMemoryMB(memoryMB int) int {
	return max(16, max(0, memoryMB)/8)
}

func jvmMetaspaceMB(memoryMB int) int {
	metaspaceMB := max(64, max(0, memoryMB)/4)
	if metaspaceMB > 192 {
		return 192
	}
	return metaspaceMB
}

func goMemoryLimitMB(memoryMB int, tuning config.RuntimeTuningConfig) int {
	tuning = tuning.WithSafeDefaults()
	return max(16, max(0, memoryMB)-tuning.GoMemoryReserveMB)
}

func dotnetGCHeapHardLimitHex(memoryMB int, tuning config.RuntimeTuningConfig) string {
	if memoryMB <= 0 {
		return ""
	}
	tuning = tuning.WithSafeDefaults()
	heapMB := max(16, (memoryMB*tuning.DotnetGCHeapPercent)/100)
	return fmt.Sprintf("%X", uint64(heapMB)*1024*1024)
}

func erlangAFlags(tuning config.RuntimeTuningConfig) string {
	tuning = tuning.WithSafeDefaults()
	return fmt.Sprintf("+MIscs 128 +S %d:%d +A %d +MMscs 0", tuning.ErlangSchedulers, tuning.ErlangSchedulers, tuning.ErlangAsyncThreads)
}
