package runvalidation

import (
	"strings"
	"testing"

	"aonohako/internal/model"
)

func TestValidatePythonModuleName(t *testing.T) {
	req := &model.RunRequest{
		Lang:     "python",
		Binaries: []model.Binary{{Name: "Main.py", DataB64: "cGFzcw=="}},
		Limits:   model.Limits{TimeMs: 1000, MemoryMB: 64},
	}
	for _, name := range []string{"", "__main__", "solution", "_driver2", strings.Repeat("s", 128)} {
		req.PythonModuleName = name
		if err := Validate(req); err != nil {
			t.Fatalf("name %q: %v", name, err)
		}
	}
	for _, name := range []string{"2bad", "x.py", "x/y", "a\x00b", "a\n", " x", "x'", strings.Repeat("s", 129)} {
		req.PythonModuleName = name
		if err := Validate(req); err == nil || !strings.Contains(err.Error(), "python_module_name") {
			t.Errorf("invalid name %q: %v", name, err)
		}
	}
}

func TestPythonModuleNameRequiresContestant(t *testing.T) {
	steps := validTwoStepPipelineRequest()
	steps.Programs[0].Lang = "PYPY3"
	pipeline := validPipelineRequest()
	for _, req := range []*model.RunRequest{steps, pipeline} {
		req.PythonModuleName = "solution"
		if err := Validate(req); err != nil {
			t.Fatalf("Python contestant: %v", err)
		}
	}
	pipeline.Pipeline.Programs[0].Lang = "binary"
	for _, req := range []*model.RunRequest{
		pipeline,
		{Lang: "binary", Interactor: &model.InteractorSpec{Lang: "python"}},
		{Lang: "binary", SPJ: &model.SPJSpec{Lang: "pypy"}},
	} {
		req.PythonModuleName = "solution"
		if err := Validate(req); err == nil || !strings.Contains(err.Error(), "python_module_name") {
			t.Fatalf("accepted Python judge without Python contestant: %v", err)
		}
	}
}
