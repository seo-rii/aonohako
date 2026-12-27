package execute

import (
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"testing"

	"aonohako/internal/model"
	"aonohako/internal/pythonpolicy"
)

func TestPythonRunnerUsesPrecompiledBytecodeWithSourceIdentity(t *testing.T) {
	withPythonBytecodeRunners(t, func(t *testing.T, executable string, run func(string, ...string) ([]byte, error)) {
		dir := t.TempDir()
		path := filepath.Join(dir, "Main.py")
		body := "import sys, __main__, helper\n" +
			"assert __name__ == '__main__'\n" +
			"assert __main__.__dict__ is globals()\n" +
			"assert __main__.__file__ == __file__\n" +
			"assert sys.argv == [__file__, 'argument']\n" +
			"assert __file__.endswith('/Main.py')\n" +
			"assert 'runpy' not in globals() and 'path' not in globals()\n" +
			"assert helper.__name__ == 'helper' and helper.VALUE == 'local-import'\n" +
			"if __name__ == '__main__':\n    print('compiled-marker')\n"
		writePythonBytecode(t, executable, path, body)
		if err := os.WriteFile(filepath.Join(dir, "helper.py"), []byte("VALUE = 'local-import'\n"), 0o644); err != nil {
			t.Fatalf("write sibling module: %v", err)
		}
		// A source-only runner would execute this replacement instead of the
		// artifact compiled above, so this proves the bytecode branch is used.
		replacement := []byte("raise RuntimeError('source-must-not-run')\n")
		if err := os.WriteFile(path, replacement, 0o444); err != nil {
			t.Fatalf("replace source: %v", err)
		}
		out, err := run(path, "argument")
		if err != nil || string(out) != "compiled-marker\n" {
			t.Fatalf("precompiled run: err=%v output=%q", err, out)
		}
		preserved, err := os.ReadFile(path)
		if err != nil || string(preserved) != string(replacement) {
			t.Fatalf("source was not preserved: err=%v contents=%q", err, preserved)
		}
	})
}

func TestPythonRunnerModuleName(t *testing.T) {
	withPythonModuleRunners(t, "solution", "", func(t *testing.T, executable string, run func(string, ...string) ([]byte, error)) {
		dir := t.TempDir()
		path := filepath.Join(dir, "Main.py")
		const body = `import sys, helper
if __name__ == "__main__":
    raise AssertionError("standalone entry executed")
assert __name__ == "solution"
import solution
assert solution.__dict__ is globals()
assert helper.__name__ == "helper"
assert sys.argv == [__file__, "argument"]
print("module")
`
		write := func(name, source string) {
			t.Helper()
			if err := os.WriteFile(name, []byte(source), 0o644); err != nil {
				t.Fatal(err)
			}
		}
		check := func(stage, entry string) {
			t.Helper()
			out, err := run(entry, "argument")
			if err != nil || string(out) != "module\n" {
				t.Fatalf("%s: err=%v output=%q", stage, err, out)
			}
		}
		write(filepath.Join(dir, "helper.py"), "")
		write(path, body)
		check("source", path)
		writePythonBytecode(t, executable, path, body)
		write(path, "raise AssertionError('source executed')\n")
		check("sibling bytecode", path)
		if err := os.Remove(path); err != nil {
			t.Fatal(err)
		}
		check("explicit bytecode", path+"c")
		write(path, body)
		write(path+"c", "broken")
		check("damaged bytecode fallback", path)
	})
}

func TestPythonRunnerModuleTarget(t *testing.T) {
	withPythonModuleRunners(t, "__main__", "solution", func(t *testing.T, executable string, run func(string, ...string) ([]byte, error)) {
		dir := t.TempDir()
		entry := filepath.Join(dir, "Main.py")
		solution := filepath.Join(dir, "solution.py")
		const source = `import sys, helper, solution, __main__
assert helper.__name__ == "helper"
assert solution is __main__ and solution.__dict__ is globals()
assert __file__.endswith(("/solution.py", "/solution.pyc"))
assert sys.argv == [helper.driver, "argument"]
if __name__ == "__main__":
    print("submitted main")
`
		driver := fmt.Sprintf(`import os, sys, helper
assert __name__ == "__main__"
helper.driver = __file__
if os.path.exists("solution.py"):
    with open("solution.py") as f:
        assert f.read() == %q
print("driver")
import solution
import solution
assert solution.__name__ == "__main__"
assert sys.modules["solution"] is solution
assert sys.modules["__main__"].__dict__ is globals()
assert sys.argv == [__file__, "argument"]
`, source)
		for name, body := range map[string]string{entry: driver, solution: source, filepath.Join(dir, "helper.py"): ""} {
			if err := os.WriteFile(name, []byte(body), 0o644); err != nil {
				t.Fatal(err)
			}
		}
		check := func(stage string) {
			t.Helper()
			out, err := run(entry, "argument")
			if err != nil || string(out) != "driver\nsubmitted main\n" {
				t.Fatalf("%s: err=%v output=%q", stage, err, out)
			}
		}
		check("source")
		writePythonBytecode(t, executable, entry, driver)
		writePythonBytecode(t, executable, solution, source)
		check("compiled driver with submission source")
		if err := os.Remove(solution); err != nil {
			t.Fatal(err)
		}
		check("compiled driver and bytecode-only import")
	})
}

func TestPythonRunnerModuleTargetScope(t *testing.T) {
	withPythonModuleRunners(t, "alternate", "solution", func(t *testing.T, _ string, run func(string, ...string) ([]byte, error)) {
		dir := t.TempDir()
		entry := filepath.Join(dir, "Main.py")
		driver := `import sys
assert __name__ == "__main__"
try:
    import solution
except ValueError:
    assert "alternate" not in sys.modules and "solution" not in sys.modules
else:
    raise AssertionError("expected the local import to raise")
sys.path.insert(0, "other")
import solution
print(solution.__name__)
`
		if err := os.Mkdir(filepath.Join(dir, "other"), 0o755); err != nil {
			t.Fatal(err)
		}
		for name, body := range map[string]string{
			"Main.py":           driver,
			"solution.py":       "import alternate\nassert __name__ == 'alternate'\nraise ValueError()\n",
			"other/solution.py": "",
		} {
			if err := os.WriteFile(filepath.Join(dir, name), []byte(body), 0o644); err != nil {
				t.Fatal(err)
			}
		}
		out, err := run(entry)
		if err != nil || string(out) != "solution\n" {
			t.Fatalf("failed import or unrelated module: err=%v output=%q", err, out)
		}
	})
}

func TestPythonRunnerFallsBackForMissingOrInvalidBytecode(t *testing.T) {
	withPythonBytecodeRunners(t, func(t *testing.T, executable string, run func(string, ...string) ([]byte, error)) {
		for _, failure := range []string{"missing", "incompatible-magic", "truncated-header", "truncated-code"} {
			t.Run(failure, func(t *testing.T) {
				path := filepath.Join(t.TempDir(), "Main.py")
				writePythonBytecode(t, executable, path, "print('fallback-marker')\n")
				bytecodePath := path + "c"
				if failure == "missing" {
					if err := os.Remove(bytecodePath); err != nil {
						t.Fatalf("remove bytecode: %v", err)
					}
				} else {
					bytecode, err := os.ReadFile(bytecodePath)
					if err != nil {
						t.Fatalf("read bytecode: %v", err)
					}
					switch failure {
					case "incompatible-magic":
						bytecode[0] ^= 0xff
					case "truncated-header":
						bytecode = bytecode[:3]
					case "truncated-code":
						bytecode = bytecode[:len(bytecode)-1]
					}
					if err := os.WriteFile(bytecodePath, bytecode, 0o644); err != nil {
						t.Fatalf("damage bytecode: %v", err)
					}
				}
				out, err := run(path)
				if err != nil || string(out) != "fallback-marker\n" {
					t.Fatalf("source fallback: err=%v output=%q", err, out)
				}
			})
		}
	})
}

func TestPythonRunnerBytecodePreservesTracebackAndDoesNotRetrySource(t *testing.T) {
	withPythonBytecodeRunners(t, func(t *testing.T, executable string, run func(string, ...string) ([]byte, error)) {
		path := filepath.Join(t.TempDir(), "Main.py")
		body := "print('execution-started', flush=True)\n" +
			"def fail():\n" +
			"    raise ImportError('contestant-error')\n" +
			"import os, inspect\n" +
			fmt.Sprintf("os.chdir(%q)\n", t.TempDir()) +
			"assert fail.__code__.co_filename == __file__\n" +
			"assert inspect.getsource(fail).strip() == \"def fail():\\n    raise ImportError('contestant-error')\"\n" +
			"fail()\n"
		writePythonBytecode(t, executable, path, body)
		out, err := run(path)
		if err == nil {
			t.Fatalf("expected contestant failure, got output %q", out)
		}
		text := string(out)
		if strings.Count(text, "execution-started") != 1 {
			t.Fatalf("submission ran more than once: %s", text)
		}
		for _, expected := range []string{
			fmt.Sprintf("File %q, line 3, in fail", path),
			"raise ImportError('contestant-error')",
			"ImportError: contestant-error",
		} {
			if !strings.Contains(text, expected) {
				t.Fatalf("traceback missing %q: %s", expected, text)
			}
		}
	})
}

func TestPythonRunnerAcceptsExplicitBytecodeEntry(t *testing.T) {
	withPythonBytecodeRunners(t, func(t *testing.T, executable string, run func(string, ...string) ([]byte, error)) {
		path := filepath.Join(t.TempDir(), "Main.py")
		body := "import sys\n" +
			"assert __file__.endswith('/Main.pyc')\n" +
			"assert sys.argv == [__file__]\n" +
			"print('explicit-bytecode')\n"
		writePythonBytecode(t, executable, path, body)
		if err := os.Remove(path); err != nil {
			t.Fatalf("remove source: %v", err)
		}
		out, err := run(path + "c")
		if err != nil || string(out) != "explicit-bytecode\n" {
			t.Fatalf("explicit bytecode entry: err=%v output=%q", err, out)
		}
	})
}

func writePythonBytecode(t *testing.T, executable, path, source string) {
	t.Helper()
	if err := os.WriteFile(path, []byte(source), 0o644); err != nil {
		t.Fatalf("write source: %v", err)
	}
	// Match the compile service: compileall records a relative co_filename,
	// whereas execution materializes these artifacts in a different directory.
	cmd := exec.Command(executable, "-I", "-S", "-m", "compileall", "-q", "-b", "--invalidation-mode", "checked-hash", filepath.Base(path))
	cmd.Dir = filepath.Dir(path)
	if out, err := cmd.CombinedOutput(); err != nil {
		t.Fatalf("compile bytecode: %v\n%s", err, out)
	}
}

func withPythonBytecodeRunners(t *testing.T, test func(*testing.T, string, func(string, ...string) ([]byte, error))) {
	t.Helper()
	withPythonModuleRunners(t, "", "", test)
}

func withPythonModuleRunners(t *testing.T, moduleName, target string, test func(*testing.T, string, func(string, ...string) ([]byte, error))) {
	t.Helper()
	for _, lang := range []string{"python", "pypy"} {
		interpreter := lang + "3"
		t.Run(interpreter, func(t *testing.T) {
			executable, err := exec.LookPath(interpreter)
			if err != nil {
				t.Skipf("%s is unavailable", interpreter)
			}
			for _, mode := range []pythonpolicy.LibraryMode{pythonpolicy.LibraryModeStdlib, pythonpolicy.LibraryModeInstalled} {
				t.Run(string(mode), func(t *testing.T) {
					req := &model.RunRequest{Lang: lang, PythonLibraryMode: mode, PythonModuleName: moduleName, PythonModuleTarget: target}
					var trustedPath string
					if mode == pythonpolicy.LibraryModeInstalled {
						trustedPath = filepath.Join(t.TempDir(), "sitecustomize.py")
						if err := os.WriteFile(trustedPath, []byte("SOURCE = 'trusted'\n"), 0o644); err != nil {
							t.Fatalf("write trusted sitecustomize: %v", err)
						}
					}
					test(t, executable, func(path string, submissionArgs ...string) ([]byte, error) {
						args := buildCommand(path, lang, req)
						for i, arg := range args {
							if arg == pythonTrustedSitecustomizePath {
								args[i] = trustedPath
							}
						}
						args = append(args, submissionArgs...)
						cmd := exec.Command(args[0], args[1:]...)
						cmd.Dir = filepath.Dir(path)
						return cmd.CombinedOutput()
					})
				})
			}
		})
	}
}
