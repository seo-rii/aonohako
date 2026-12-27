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

func TestValidatePythonModuleTarget(t *testing.T) {
	req := &model.RunRequest{Lang: "pypy", PythonModuleTarget: "solution"}
	if err := ValidatePythonModuleName(req); err == nil || !strings.Contains(err.Error(), "python_module_name") {
		t.Fatalf("target without name: %v", err)
	}
	req.PythonModuleName = "__main__"
	for _, target := range []string{"solution", "_file2", strings.Repeat("s", 128)} {
		req.PythonModuleTarget = target
		if err := ValidatePythonModuleName(req); err != nil {
			t.Errorf("valid target %q: %v", target, err)
		}
	}
	for _, target := range []string{"__main__", "3bad", "solution.py", "a/b", "a\x00b", " a", strings.Repeat("s", 129)} {
		req.PythonModuleTarget = target
		if err := ValidatePythonModuleName(req); err == nil || !strings.Contains(err.Error(), "python_module_target") {
			t.Errorf("invalid target %q: %v", target, err)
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
