package api

import (
	"io/fs"
	"net/http"
	"net/http/httptest"
	"runtime"
	"strings"
	"testing"
	"testing/fstest"

	"aonohako/internal/config"
	"aonohako/internal/model"
	"aonohako/internal/platform"
)

const milanCPUs = "processor : 0\nvendor_id : AuthenticAMD\nmodel name : AMD EPYC 7B13\n\n" +
	"processor : 1\nvendor_id : AuthenticAMD\nmodel name : AMD EPYC 7B13\n"

func clockProcFixture(info, mainMask, otherMask string) fstest.MapFS {
	status := func(mask string) *fstest.MapFile {
		return &fstest.MapFile{Data: []byte("Name:\tserver\nCpus_allowed_list:\t" + mask + "\n")}
	}
	return fstest.MapFS{
		"cpuinfo":              &fstest.MapFile{Data: []byte(info)},
		"self/task/100/status": status(mainMask),
		"self/task/101/status": status(otherMask),
	}
}

func TestWorkerClockProfileRequiresVerifiedMilanPlacement(t *testing.T) {
	for _, tc := range []struct{ name, cpuinfo, first, second, want string }{
		{"Milan pinned away from CPU zero", milanCPUs, "1", "1", model.Milan7B13PinnedProfile},
		{"mask range", milanCPUs, "0-1", "1", ""},
		{"mask list", milanCPUs, "0,1", "0,1", ""},
		{"one unpinned thread", milanCPUs, "1", "0-1", ""},
		{"different single CPUs", milanCPUs, "0", "1", ""},
		{"pinned CPU absent", milanCPUs, "2", "2", ""},
		{"mixed host despite pinned CPU matching", strings.Replace(milanCPUs, "7B13", "9B14", 1), "1", "1", ""},
		{"unrecognized model", strings.ReplaceAll(milanCPUs, "7B13", "7B13 extra"), "1", "1", ""},
		{"unknown vendor", strings.ReplaceAll(milanCPUs, "AuthenticAMD", "GenuineIntel"), "1", "1", ""},
		{"missing processor", strings.ReplaceAll(milanCPUs, "processor", "package"), "1", "1", ""},
		{"ambiguous mask", milanCPUs, "1", "1\nCpus_allowed_list:\t1", ""},
		{"missing mask", milanCPUs, "1", "", ""},
	} {
		t.Run(tc.name, func(t *testing.T) {
			if got := workerClockProfile(clockProcFixture(tc.cpuinfo, tc.first, tc.second)); got != tc.want {
				t.Fatalf("got profile %q, want %q", got, tc.want)
			}
		})
	}
	proc := clockProcFixture(milanCPUs, "1", "1")
	delete(proc, "cpuinfo")
	if got := workerClockProfile(proc); got != "" {
		t.Fatalf("absent CPU metadata yielded %q", got)
	}
	if got := workerClockProfile(fstest.MapFS{}); got != "" {
		t.Fatalf("absent task metadata yielded %q", got)
	}
}

// Emulate a thread appearing between the two directory reads.
type growingThreadSet struct {
	fstest.MapFS
	reads int
}

func (proc *growingThreadSet) ReadDir(path string) ([]fs.DirEntry, error) {
	proc.reads++
	entries, err := proc.MapFS.ReadDir(path)
	if path == "self/task" && proc.reads == 1 && err == nil {
		return entries[:1], nil
	}
	return entries, err
}

func TestWorkerClockProfileOmitsChangingThreadSet(t *testing.T) {
	proc := &growingThreadSet{MapFS: clockProcFixture(milanCPUs, "0", "0")}
	if got := workerClockProfile(proc); got != "" {
		t.Fatalf("changing worker thread set yielded %q", got)
	}
}

func TestOptionalClockProfileOnWorkerDiscovery(t *testing.T) {
	const instance = "00000000000000000000000000000001"
	s := Server{cfg: configForTest(t), workerInstance: instance}
	s.cfg.Execution.Platform.DeploymentTarget = platform.DeploymentTargetCloudRun
	s.cfg.MaxActiveRuns = 1
	s.cfg.Execution.CPUNormalization.Enabled = false
	for _, key := range []string{"K_SERVICE", "K_REVISION", "K_CONFIGURATION"} {
		t.Setenv(key, "test-worker")
	}
	proc := clockProcFixture(milanCPUs, "1", "1")
	want := model.Milan7B13PinnedProfile
	if runtime.GOOS != "linux" || runtime.GOARCH != "amd64" {
		want = ""
	}
	check := func(want string) {
		t.Helper()
		w := httptest.NewRecorder()
		s.writeWorkerInstance(w, proc)
		if w.Code != http.StatusNoContent || w.Body.Len() != 0 || w.Header().Get(model.WorkerInstanceHeader) != instance ||
			w.Header().Get(model.WorkerClockProfileHeader) != want {
			t.Fatalf("unexpected discovery response: %d %v %q", w.Code, w.Header(), w.Body.String())
		}
	}
	check(want)
	s.cfg.Execution.RuntimeTuning.NativeCPUProfile = config.NativeCPUProfileStandardV1
	check("")
	s.cfg.Execution.RuntimeTuning.NativeCPUProfile = ""
	s.cfg.Execution.CPUNormalization.Enabled = true
	check("")
	s.cfg.Execution.CPUNormalization.Enabled = false
	s.cfg.Execution.Platform.DeploymentTarget = platform.DeploymentTargetSelfHosted
	check("")
	s.cfg.Execution.Platform.DeploymentTarget = platform.DeploymentTargetCloudRun
	s.cfg.MaxActiveRuns = 2
	check("")
	s.cfg.MaxActiveRuns = 1
	for _, key := range []string{"K_SERVICE", "K_REVISION", "K_CONFIGURATION"} {
		t.Setenv(key, "")
		check("")
		t.Setenv(key, "test-worker")
	}
	proc["self/task/101/status"] = &fstest.MapFile{Data: []byte("Cpus_allowed_list: 0-1\n")}
	check("")
	proc = clockProcFixture(milanCPUs, "1", "1")
	delete(proc, "cpuinfo")
	check("")
}
