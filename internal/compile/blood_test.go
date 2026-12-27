package compile

import (
	"context"
	"os"
	"path/filepath"
	"reflect"
	"testing"

	"aonohako/internal/model"
	"aonohako/internal/profiles"
	"aonohako/internal/util"
)

func TestBloodEntryFollowsNamespaceHeader(t *testing.T) {
	for _, tc := range []struct{ name, source, want string }{
		{"no header", "pub fn main() -> u8 { 0 }\n", "main"},
		{"empty", "", "main"},
		{"header", "namespace main\n\npub fn main() -> u8 { 0 }\n", "main.main"},
		{"semicolon", "namespace solution;\n", "solution.main"},
		{"dotted", "namespace a.b\n", "a.b.main"},
		{"spaced", "namespace\n  a . b\n", "a.b.main"},
		{"raw identifier", "namespace r#fn.x\n", "r#fn.x.main"},
		{"byte order mark, shebang and comments", "\uFEFF#!/usr/bin/env blood\n// namespace wrong\n/// docs\n\nnamespace right\n", "right.main"},
		{"after a declaration", "const A: u8 = 1\nnamespace late\n", "main"},
		{"identifier prefix", "namespaced()\n", "main"},
	} {
		t.Run(tc.name, func(t *testing.T) {
			if got := bloodEntry([]byte(tc.source)); got != tc.want {
				t.Fatalf("bloodEntry = %q, want %q", got, tc.want)
			}
		})
	}
}

func TestBloodCompilerStagesPackageAndPublishesOnlyExecutable(t *testing.T) {
	const generated = "Package {\n    name: \"submission\"\n    version: \"0.1.0\"\n    entry: \"solution.main\"\n}\n"
	const submitted = "Package { name: \"mine\" version: \"1.0.0\" entry: \"app.run\" }\n"
	for _, tc := range []struct {
		name         string
		files        map[string]string
		wantManifest string
	}{
		{
			name:         "generated manifest",
			files:        map[string]string{"A.blood": "namespace a\n", "Main.blood": "namespace solution\n", "lib/b.blood": "namespace b\n", "notes.txt": "x"},
			wantManifest: generated,
		},
		{
			name:         "submitted manifest",
			files:        map[string]string{"app.blood": "namespace app\n", "package.blood": submitted},
			wantManifest: submitted,
		},
	} {
		t.Run(tc.name, func(t *testing.T) {
			workDir := t.TempDir()
			const target = "Answer"
			var sources []model.Source
			for name, body := range tc.files {
				path := filepath.Join(workDir, name)
				if err := os.MkdirAll(filepath.Dir(path), 0o755); err != nil {
					t.Fatal(err)
				}
				if err := os.WriteFile(path, []byte(body), 0o444); err != nil {
					t.Fatal(err)
				}
				sources = append(sources, model.Source{Name: name})
			}
			projectDir := filepath.Join(workDir, bloodProjectDir)
			staged := map[string]string{}
			runner := &recordingCommandRunner{
				result: CommandResult{Status: model.CompileStatusOK, Stdout: "compiler output", Stderr: "compiler diagnostic"},
				hook: func(workDir, _ string, _, _ []string) {
					if err := filepath.WalkDir(projectDir, func(path string, entry os.DirEntry, err error) error {
						if err != nil || entry.IsDir() {
							return err
						}
						data, err := os.ReadFile(path)
						if err != nil {
							return err
						}
						rel, err := filepath.Rel(projectDir, path)
						staged[filepath.ToSlash(rel)] = string(data)
						return err
					}); err != nil {
						t.Fatal(err)
					}
					if err := os.WriteFile(filepath.Join(workDir, target), []byte("native executable"), 0o755); err != nil {
						t.Fatal(err)
					}
				},
			}
			resp := bloodCompiler{}.Compile(context.Background(), CompileJob{
				WorkDir: workDir, Target: target,
				Request: &model.CompileRequest{Sources: sources}, Runner: runner,
			})
			if resp.Status != model.CompileStatusOK || resp.Stdout != "compiler output" || resp.Stderr != "compiler diagnostic" {
				t.Fatalf("response = %+v", resp)
			}
			want := map[string]string{bloodManifest: tc.wantManifest}
			for name, body := range tc.files {
				if filepath.Ext(name) == ".blood" && name != bloodManifest {
					want[name] = body
				}
			}
			if !reflect.DeepEqual(staged, want) {
				t.Fatalf("staged = %q, want %q", staged, want)
			}
			wantArgs := []string{projectDir, filepath.Join(workDir, target)}
			if len(runner.commands) != 1 || runner.commands[0].bin != "aonohako-blood-compile" || runner.commands[0].workDir != workDir || !reflect.DeepEqual(runner.commands[0].args, wantArgs) {
				t.Fatalf("commands = %+v, want aonohako-blood-compile %v", runner.commands, wantArgs)
			}
			if len(resp.Artifacts) != 1 || resp.Artifacts[0].Name != target || resp.Artifacts[0].Mode != "exec" || resp.Artifacts[0].DataB64 != util.EncodeB64([]byte("native executable")) {
				t.Fatalf("artifacts = %+v", resp.Artifacts)
			}
		})
	}
}

func TestBloodCompilerRejectsUnusableSources(t *testing.T) {
	for _, tc := range []struct{ name, source, reason string }{
		{"no source", "README.txt", "no blood sources"},
		{"manifest only", "package.blood", "no blood sources"},
		{"reserved directory", bloodProjectDir + "/Main.blood", "blood source path uses reserved build directory: " + bloodProjectDir + "/Main.blood"},
	} {
		t.Run(tc.name, func(t *testing.T) {
			runner := &recordingCommandRunner{}
			resp := bloodCompiler{}.Compile(context.Background(), CompileJob{
				WorkDir: t.TempDir(), Target: "Main", Request: &model.CompileRequest{Sources: []model.Source{{Name: tc.source}}}, Runner: runner,
			})
			if resp.Status != model.CompileStatusInvalid || resp.Reason != tc.reason || len(runner.commands) != 0 {
				t.Fatalf("response = %+v, commands = %+v", resp, runner.commands)
			}
		})
	}
}

func TestBloodCompilerPreservesFailure(t *testing.T) {
	workDir := t.TempDir()
	if err := os.WriteFile(filepath.Join(workDir, "Main.blood"), []byte("fn ("), 0o444); err != nil {
		t.Fatal(err)
	}
	runner := &recordingCommandRunner{result: CommandResult{Status: model.CompileStatusCompileError, Reason: "compile failed", Stderr: "syntax error"}}
	resp := bloodCompiler{}.Compile(context.Background(), CompileJob{
		WorkDir: workDir, Target: "Main", Request: &model.CompileRequest{Sources: []model.Source{{Name: "Main.blood"}}}, Runner: runner,
	})
	if resp.Status != model.CompileStatusCompileError || resp.Reason != "compile failed" || resp.Stderr != "syntax error" || len(resp.Artifacts) != 0 {
		t.Fatalf("response = %+v", resp)
	}
}

func TestBloodProfileUsesNativeExecution(t *testing.T) {
	for _, lang := range []string{"BLOOD", "blood", " Blood "} {
		profile, ok := profiles.Resolve(lang)
		if !ok || profile.SourceLang != "BLOOD" || profile.Extension != "blood" || profile.CompileKind != "blood" || profile.DefaultTarget != "Main" || profile.RunLang != "binary" {
			t.Fatalf("Resolve(%q) = %+v, %v", lang, profile, ok)
		}
		if got := profiles.NormalizeRunLang(lang); got != "binary" {
			t.Fatalf("NormalizeRunLang(%q) = %q", lang, got)
		}
	}
}
