package compile

import (
	"context"
	"os"
	"path/filepath"
	"slices"
	"testing"

	"aonohako/internal/model"
	"aonohako/internal/util"
)

func TestRattleBuild(t *testing.T) {
	compiler, ok := lookupCompiler("rattle")
	if !ok {
		t.Fatal("missing Rattle compiler")
	}
	for _, tc := range []struct{ entry, root string }{
		{"", "main.rt"},
		{"src/problem.rt", "src/problem.rt"},
	} {
		t.Run(tc.root, func(t *testing.T) {
			dir := t.TempDir()
			runner := &recordingCommandRunner{
				result: CommandResult{Status: model.CompileStatusOK},
				hook: func(workDir, bin string, args, env []string) {
					if err := os.WriteFile(filepath.Join(dir, "Answer"), []byte("program"), 0o755); err != nil {
						t.Fatal(err)
					}
				},
			}
			response := compiler.Compile(context.Background(), CompileJob{
				WorkDir: dir, Target: "Answer", Runner: runner,
				Request: &model.CompileRequest{
					Lang: "RATTLE", EntryPoint: tc.entry,
					Sources: []model.Source{{Name: "helper.rt"}, {Name: "main.rt"}, {Name: "src/problem.rt"}},
				},
			})
			if response.Status != model.CompileStatusOK || len(response.Artifacts) != 1 ||
				response.Artifacts[0].Name != "Answer" || response.Artifacts[0].Mode != "exec" ||
				response.Artifacts[0].DataB64 != util.EncodeB64([]byte("program")) {
				t.Fatalf("build response = %+v", response)
			}
			want := []string{
				"build", "--unproved", "--threads", "1", "--crate-name", "submission",
				"--output", filepath.Join(dir, "Answer"), "--library-crates", "core,os,access,heap,global,alloc,std",
				"core=/opt/rattle/lib/core.rti", "os=/opt/rattle/lib/os.rti", "access=/opt/rattle/lib/access.rti",
				"heap=/opt/rattle/lib/heap.rti", "global=/opt/rattle/lib/global.rti", "alloc=/opt/rattle/lib/alloc.rti",
				"std=/opt/rattle/lib/std.rti", "submission=" + filepath.Join(dir, tc.root) + ",core,std",
			}
			if len(runner.commands) != 1 || runner.commands[0].bin != "rattle" ||
				runner.commands[0].workDir != dir || !slices.Equal(runner.commands[0].args, want) {
				t.Fatalf("commands = %+v", runner.commands)
			}
		})
	}
}

func TestRattleRejectsInvalidRootBeforeRunningCompiler(t *testing.T) {
	compiler, ok := lookupCompiler("rattle")
	if !ok {
		t.Fatal("missing Rattle compiler")
	}
	for _, tc := range []struct{ source, entry string }{
		{"main.rs", ""}, {"main.rt", "main.rs"}, {"src/part,lib.rt", ""}, {"main.rt", "unlisted.rt"},
	} {
		runner := &recordingCommandRunner{}
		response := compiler.Compile(context.Background(), CompileJob{
			WorkDir: t.TempDir(), Target: "Main", Runner: runner,
			Request: &model.CompileRequest{Sources: []model.Source{{Name: tc.source}}, EntryPoint: tc.entry},
		})
		if response.Status != model.CompileStatusInvalid || len(runner.commands) != 0 {
			t.Errorf("%+v: response = %+v, commands = %+v", tc, response, runner.commands)
		}
	}
}

func TestRattleDoesNotPublishAfterCompileError(t *testing.T) {
	compiler, ok := lookupCompiler("rattle")
	if !ok {
		t.Fatal("missing Rattle compiler")
	}
	dir := t.TempDir()
	if err := os.WriteFile(filepath.Join(dir, "Main"), []byte("old"), 0o755); err != nil {
		t.Fatal(err)
	}
	runner := &recordingCommandRunner{result: CommandResult{
		Status: model.CompileStatusCompileError, Stderr: "type mismatch",
	}}
	response := compiler.Compile(context.Background(), CompileJob{
		WorkDir: dir, Target: "Main", Runner: runner,
		Request: &model.CompileRequest{Sources: []model.Source{{Name: "Main.rt"}}},
	})
	if response.Status != model.CompileStatusCompileError || response.Stderr != "type mismatch" || len(response.Artifacts) != 0 {
		t.Fatalf("response = %+v", response)
	}
}
