package sandbox

import (
	"encoding/binary"
	"fmt"
	"io"

	"aonohako/internal/model"
)

const (
	HelperModeEnv      = "AONOHAKO_INTERNAL_MODE"
	HelperModeExec     = "sandbox-exec"
	RequestPathEnv     = "AONOHAKO_SANDBOX_REQUEST"
	RequestFDEnv       = "AONOHAKO_SANDBOX_REQUEST_FD"
	TargetReadyFDEnv   = "AONOHAKO_SANDBOX_TARGET_READY_FD"
	TargetReleaseFDEnv = "AONOHAKO_SANDBOX_TARGET_RELEASE_FD"
)

type ExecRequest struct {
	Command                  []string     `json:"command"`
	Dir                      string       `json:"dir"`
	Env                      []string     `json:"env"`
	Limits                   model.Limits `json:"limits"`
	CPUTimeLimitMs           int          `json:"cpu_time_limit_ms,omitempty"`
	ReportRusageComponents   bool         `json:"report_rusage_components,omitempty"`
	ThreadLimit              int          `json:"thread_limit"`
	OpenFileLimit            int          `json:"open_file_limit,omitempty"`
	StackLimitBytes          uint64       `json:"stack_limit_bytes,omitempty"`
	AddressSpaceLimitBytes   uint64       `json:"address_space_limit_bytes,omitempty"`
	FileSizeLimitBytes       uint64       `json:"file_size_limit_bytes,omitempty"`
	EnableNetwork            bool         `json:"enable_network"`
	AllowUnixSockets         bool         `json:"allow_unix_sockets,omitempty"`
	AllowUnixSocketMessages  bool         `json:"allow_unix_socket_messages,omitempty"`
	AllowSocketBind          bool         `json:"allow_socket_bind,omitempty"`
	AllowSocketConnect       bool         `json:"allow_socket_connect,omitempty"`
	AllowSocketServer        bool         `json:"allow_socket_server,omitempty"`
	AllowProcesses           bool         `json:"allow_processes,omitempty"`
	AllowFIFOs               bool         `json:"allow_fifos,omitempty"`
	DenyThreads              bool         `json:"deny_threads,omitempty"`
	AllowProcessGroups       bool         `json:"allow_process_groups,omitempty"`
	AllowPositiveKillProbe   bool         `json:"allow_positive_kill_probe,omitempty"`
	AllowThreadSignals       bool         `json:"allow_thread_signals,omitempty"`
	AllowMemfdCreate         bool         `json:"allow_memfd_create,omitempty"`
	AllowNumaPolicy          bool         `json:"allow_numa_policy,omitempty"`
	AllowChmod               bool         `json:"allow_chmod,omitempty"`
	AllowExecveat            bool         `json:"allow_execveat,omitempty"`
	PreserveFDs              []int        `json:"preserve_fds,omitempty"`
	DisableFileSizeLimit     bool         `json:"disable_file_size_limit,omitempty"`
	DisableAddressSpaceLimit bool         `json:"disable_address_space_limit,omitempty"`
}

// TargetReady carries one pre-exec RUSAGE_SELF observation from the helper.
// V1 carries only the total. A requested V2 appends the user share of that total.
type TargetReady struct {
	TotalNs  uint64
	UserNs   *uint64
	SystemNs *uint64
}

func writeTargetReady(w io.Writer, user, system int64, components bool) error {
	total := user + system
	if user < 0 || system < 0 || total < 0 {
		return fmt.Errorf("invalid helper rusage baseline")
	}
	var message [17]byte
	message[0] = 1
	binary.LittleEndian.PutUint64(message[1:9], uint64(total))
	size := 9
	if components {
		message[0] = 2
		binary.LittleEndian.PutUint64(message[9:], uint64(user))
		size = len(message)
	}
	n, err := w.Write(message[:size])
	if err == nil && n != size {
		return io.ErrShortWrite
	}
	return err
}

func ReadTargetReady(r io.Reader, componentsRequested bool) (TargetReady, error) {
	var prefix [9]byte
	if _, err := io.ReadFull(r, prefix[:]); err != nil {
		return TargetReady{}, err
	}
	total := binary.LittleEndian.Uint64(prefix[1:])
	if prefix[0] == 1 {
		return TargetReady{TotalNs: total}, nil
	}
	if prefix[0] != 2 || !componentsRequested {
		return TargetReady{}, fmt.Errorf("unsupported target ready message version %d", prefix[0])
	}
	var suffix [8]byte
	if _, err := io.ReadFull(r, suffix[:]); err != nil {
		return TargetReady{}, err
	}
	user := binary.LittleEndian.Uint64(suffix[:])
	if user > total {
		return TargetReady{}, fmt.Errorf("helper rusage user baseline exceeds total")
	}
	system := total - user
	return TargetReady{TotalNs: total, UserNs: &user, SystemNs: &system}, nil
}

func cpuTimeLimitMillis(req ExecRequest) int {
	if req.CPUTimeLimitMs > 0 {
		return req.CPUTimeLimitMs
	}
	if req.Limits.TimeMs > 0 {
		return req.Limits.TimeMs
	}
	return 1
}
