package compile

import (
	"context"
	"path/filepath"
	"slices"
	"strings"

	"aonohako/internal/model"
	"aonohako/internal/util"
)

type rattleCompiler struct{}

func (rattleCompiler) Compile(ctx context.Context, job CompileJob) model.CompileResponse {
	if job.Request == nil {
		return model.CompileResponse{Status: model.CompileStatusInvalid, Reason: "nil request"}
	}
	sources := job.Request.Sources
	root := selectPrimarySource(job.WorkDir, sources, []string{".rt"}, "main.rt")
	if entry := strings.TrimSpace(job.Request.EntryPoint); entry != "" {
		rel, err := util.ValidateRelativePath(entry)
		root = filepath.Join(job.WorkDir, rel)
		if err != nil || !slices.Contains(sourcePathsByExt(job.WorkDir, sources, ".rt"), root) {
			return model.CompileResponse{Status: model.CompileStatusInvalid, Reason: "Rattle entry_point must name a submitted .rt source"}
		}
	}
	if root == "" {
		return model.CompileResponse{Status: model.CompileStatusInvalid, Reason: "no Rattle sources"}
	}
	// The compiler splits NAME=PATH,DEPENDENCIES on commas without escaping.
	if strings.Contains(root, ",") {
		return model.CompileResponse{Status: model.CompileStatusInvalid, Reason: "Rattle root path cannot contain a comma"}
	}

	// Only the image-owned standard library may declare intrinsics and system calls.
	const libraries = "core,os,access,heap,global,alloc,std"
	args := []string{
		"build", "--unproved", "--threads", "1", "--crate-name", "submission",
		"--output", outputPath(job), "--library-crates", libraries,
	}
	for name := range strings.SplitSeq(libraries, ",") {
		args = append(args, name+"=/opt/rattle/lib/"+name+".rti")
	}
	args = append(args, "submission="+root+",core,std")
	return runExecutableCompiler(ctx, job, "rattle", args, nil)
}
