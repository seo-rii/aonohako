package runvalidation

import (
	"fmt"
	"regexp"
	"strings"

	"aonohako/internal/model"
	"aonohako/internal/profiles"
)

var pythonModuleName = regexp.MustCompile(`^[A-Za-z_][A-Za-z0-9_]{0,127}$`)

func IsPythonLanguage(lang string) bool {
	normalized := profiles.NormalizeRunLang(lang)
	return normalized == "python" || normalized == "pypy"
}

// ValidatePythonModuleName limits the override to contestant programs.
// A Python interactor or checker alone does not make the option applicable.
func ValidatePythonModuleName(req *model.RunRequest) error {
	if target := req.PythonModuleTarget; target != "" {
		if target == "__main__" || !pythonModuleName.MatchString(target) {
			return fmt.Errorf("python_module_target must match %s and cannot be __main__", pythonModuleName)
		}
		if req.PythonModuleName == "" {
			return fmt.Errorf("python_module_target requires an explicit python_module_name")
		}
	}
	if req.PythonModuleName == "" {
		return nil
	}
	if !pythonModuleName.MatchString(req.PythonModuleName) {
		return fmt.Errorf("python_module_name must match %s", pythonModuleName)
	}
	if IsPythonLanguage(req.Lang) {
		return nil
	}
	for _, program := range req.Programs {
		if IsPythonLanguage(program.Lang) {
			return nil
		}
	}
	if p := req.Pipeline; p != nil {
		participants := make(map[string]bool)
		for _, step := range p.Steps {
			id := step.Executor.ProgramID
			if strings.EqualFold(strings.TrimSpace(step.Executor.Kind), "interactive") {
				id = step.Executor.ParticipantProgramID
			}
			participants[strings.TrimSpace(id)] = true
		}
		for _, program := range p.Programs {
			if participants[program.ID] && IsPythonLanguage(program.Lang) {
				return nil
			}
		}
	}
	return fmt.Errorf("python_module_name requires a Python or PyPy contestant")
}
