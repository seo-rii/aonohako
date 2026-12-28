package compile

import (
	"context"
	"fmt"
	"os"
	"path/filepath"
	"regexp"
	"strings"

	"aonohako/internal/model"
	"aonohako/internal/util"
)

const (
	bloodProjectDir = ".aonohako-blood"
	bloodManifest   = "package.blood"
)

type bloodCompiler struct{}

func (bloodCompiler) Compile(ctx context.Context, job CompileJob) model.CompileResponse {
	if job.Request == nil {
		return model.CompileResponse{Status: model.CompileStatusInvalid, Reason: "nil request"}
	}
	var programs []model.Source
	hasManifest := false
	for _, source := range job.Request.Sources {
		clean, err := util.ValidateRelativePath(source.Name)
		if err != nil {
			return model.CompileResponse{Status: model.CompileStatusInvalid, Reason: err.Error()}
		}
		if clean == bloodProjectDir || strings.HasPrefix(clean, bloodProjectDir+string(filepath.Separator)) {
			return model.CompileResponse{Status: model.CompileStatusInvalid, Reason: "blood source path uses reserved build directory: " + clean}
		}
		if filepath.Ext(clean) != ".blood" {
			continue
		}
		if clean == bloodManifest {
			hasManifest = true
		}
		if base := filepath.Base(clean); base != bloodManifest && base != "workspace.blood" {
			programs = append(programs, source)
		}
	}
	rootSource := selectPrimarySource(job.WorkDir, programs, []string{".blood"}, "Main.blood", "main.blood")
	if rootSource == "" {
		return model.CompileResponse{Status: model.CompileStatusInvalid, Reason: "no blood sources"}
	}

	projectDir := filepath.Join(job.WorkDir, bloodProjectDir)
	if err := stageBloodProject(job, projectDir, rootSource, hasManifest); err != nil {
		return model.CompileResponse{Status: model.CompileStatusInternal, Reason: "prepare blood project: " + err.Error()}
	}
	return runExecutableCompiler(ctx, job, "aonohako-blood-compile", []string{projectDir, outputPath(job)}, nil)
}

// stageBloodProject copies the submitted sources into their own package. A
// submission that brings its own package.blood keeps the entry it names there.
func stageBloodProject(job CompileJob, projectDir, rootSource string, hasManifest bool) error {
	for _, source := range job.Request.Sources {
		clean := filepath.Clean(source.Name)
		if filepath.Ext(clean) != ".blood" {
			continue
		}
		data, err := os.ReadFile(filepath.Join(job.WorkDir, clean))
		if err != nil {
			return err
		}
		target := filepath.Join(projectDir, clean)
		if err := os.MkdirAll(filepath.Dir(target), 0o755); err != nil {
			return err
		}
		if err := os.WriteFile(target, data, 0o644); err != nil {
			return err
		}
	}
	if hasManifest {
		return nil
	}
	root, err := os.ReadFile(rootSource)
	if err != nil {
		return err
	}
	manifest := fmt.Sprintf("Package {\n    name: \"submission\"\n    version: \"0.1.0\"\n    entry: %q\n}\n", bloodEntry(root))
	return os.WriteFile(filepath.Join(projectDir, bloodManifest), []byte(manifest), 0o644)
}

// The namespace header is optional and may only follow a byte order mark, a
// shebang line and line comments.
var bloodNamespace = regexp.MustCompile(`^(?:\x{FEFF})?(?:#![^\n]*(?:\n|$))?(?:\s|//[^\n]*(?:\n|$))*namespace\s+((?:r#)?[A-Za-z_][A-Za-z0-9_]*(?:\s*\.\s*(?:r#)?[A-Za-z_][A-Za-z0-9_]*)*)`)

func bloodEntry(source []byte) string {
	match := bloodNamespace.FindSubmatch(source)
	if match == nil {
		return "main"
	}
	return strings.Join(strings.Fields(string(match[1])), "") + ".main"
}
