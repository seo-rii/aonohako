package compile

import (
	"context"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"testing"

	"aonohako/internal/model"
)

func TestPureScriptPreservesSubmittedProjectAndJudge(t *testing.T) {
	for _, file := range []string{"spago.yaml", "Judge.purs", "Judge.js", "src/Judge.purs", "src/local/Judge.js"} {
		t.Run(file, func(t *testing.T) {
			dir := t.TempDir()
			src := []model.Source{{Name: "Main.purs"}, {Name: file}}
			for _, item := range src {
				path := filepath.Join(dir, item.Name)
				if err := os.MkdirAll(filepath.Dir(path), 0o755); err != nil {
					t.Fatal(err)
				}
				if err := os.WriteFile(path, []byte("user content"), 0o644); err != nil {
					t.Fatal(err)
				}
			}
			runner := &recordingCommandRunner{result: CommandResult{Status: model.CompileStatusCompileError}}
			resp := pureScriptCompiler{}.Compile(context.Background(), CompileJob{
				WorkDir: dir, Target: "Main", Request: &model.CompileRequest{Sources: src}, Runner: runner,
			})
			if resp.Status != model.CompileStatusCompileError || len(runner.commands) != 1 {
				t.Fatalf("unexpected build response: %+v", resp)
			}
			for _, name := range []string{"src/Judge.purs", "src/Judge.js", file} {
				got, err := os.ReadFile(filepath.Join(dir, name))
				if name == file || name == "src/"+file {
					if err != nil || string(got) != "user content" {
						t.Fatalf("submission file %s changed: %q (%v)", name, got, err)
					}
				} else if !os.IsNotExist(err) {
					t.Fatalf("unexpected generated file %s", name)
				}
			}
		})
	}
}

func TestPureScriptJudgeStdin(t *testing.T) {
	node, err := exec.LookPath("node")
	if err != nil {
		t.Skip("Node.js unavailable")
	}
	for _, tc := range []struct {
		name, stdin, effects, want string
	}{
		{"mixed", " \t-2 +44\r\n한글\r\nrest\n", "readInt(), readInt(), readLine(), readAll(), readLine(), readAll()", `[-2,44,"한글","rest\n","",""]`},
		{"limits", "-2147483648\v2147483647\f-0", "readInt(), readInt(), readInt()", `[-2147483648,2147483647,0]`},
		{"split UTF-8", strings.Repeat("a", 16383) + "끝\nlast", "readLine().slice(-1), readLine(), readAll()", `["끝","last",""]`},
		{"remaining", "1  hello\n\nend\r", "readInt(), readLine(), readLine(), readAll()", `[1," hello","","end\r"]`},
	} {
		t.Run(tc.name, func(t *testing.T) {
			cmd := exec.Command(node, "--input-type=module", "-e", string(pureScriptJudgeFFI)+"\nconsole.log(JSON.stringify(["+tc.effects+"]));")
			cmd.Stdin = strings.NewReader(tc.stdin)
			if got, err := cmd.CombinedOutput(); err != nil || strings.TrimSpace(string(got)) != tc.want {
				t.Fatalf("read stdin: %v, got %s, want %s", err, got, tc.want)
			}
		})
	}
	for _, input := range []string{"", " \n", "-", "+", "12x", "0.5", "2147483648", "-2147483649"} {
		cmd := exec.Command(node, "--input-type=module", "-e", string(pureScriptJudgeFFI)+"\nreadInt()")
		cmd.Stdin = strings.NewReader(input)
		if got, err := cmd.CombinedOutput(); err == nil || !strings.Contains(string(got), "Judge.readInt:") {
			t.Errorf("expected readInt to reject %q: %v, %s", input, err, got)
		}
	}
}
