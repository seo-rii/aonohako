package config

import (
	"bufio"
	"encoding/json"
	"fmt"
	"net"
	"net/url"
	"os"
	"path/filepath"
	"runtime"
	"strconv"
	"strings"
	"syscall"
	"time"

	"aonohako/internal/durante"
	"aonohako/internal/gomodulepolicy"
	"aonohako/internal/isolation/cgroup"
	"aonohako/internal/platform"
	"aonohako/internal/pythonpolicy"
	"aonohako/internal/remoteio"
	"aonohako/internal/runtimeidentity"
	"aonohako/internal/runtimepolicy"
	"aonohako/internal/runvalidation"
	"aonohako/internal/rustpolicy"
	"aonohako/internal/security"
	"aonohako/internal/timing"
)

type RemoteAuthMode string

const DefaultMaxRetainedRequestBytes = 256 << 20

const (
	RemoteAuthNone            RemoteAuthMode = "none"
	RemoteAuthBearer          RemoteAuthMode = "bearer"
	RemoteAuthCloudRunIDToken RemoteAuthMode = "cloudrun-idtoken"
)

type InboundAuthMode string

const (
	InboundAuthNone     InboundAuthMode = "none"
	InboundAuthBearer   InboundAuthMode = "bearer"
	InboundAuthPlatform InboundAuthMode = "platform"
)

type RemoteExecutorConfig struct {
	URL            string
	Auth           RemoteAuthMode
	BearerToken    string
	Audience       string
	SSEIdleTimeout time.Duration
	StrictProtocol bool
}

type InboundAuthConfig struct {
	Mode                        InboundAuthMode
	BearerToken                 string
	PlatformPrincipalHMACSecret string
}

type ExecutionConfig struct {
	WorkMeasurement        durante.Config
	Platform               platform.RuntimeOptions
	Remote                 RemoteExecutorConfig
	CPUNormalization       CPUNormalizationConfig
	RuntimeTuning          RuntimeTuningConfig
	RuntimeTuningProfiles  map[string]RuntimeTuningConfig
	ProblemRuntimeProfiles map[string]string
	Cgroup                 CgroupConfig
}

type CPUNormalizationConfig struct {
	Enabled           bool
	ReferenceTimeNs   uint64
	ShortCaseSampling bool
}

type CgroupConfig struct {
	ParentDir string
}

const NativeCPUProfileStandardV1 = "standard-v1"

// NativeCPUProfile is the worker-wide policy, including for named runtime settings.
func (c ExecutionConfig) NativeCPUProfile() string { return c.RuntimeTuning.NativeCPUProfile }

func parseNativeCPUProfile(value string, target platform.RuntimeOptions) (string, error) {
	switch value {
	case "":
		return "", nil
	case NativeCPUProfileStandardV1:
		if target.ExecutionTransport != platform.ExecutionTransportEmbedded || target.SandboxBackend != platform.SandboxBackendHelper {
			return "", fmt.Errorf("AONOHAKO_NATIVE_CPU_PROFILE requires an embedded helper worker")
		}
		return value, nil
	default:
		return "", fmt.Errorf("unknown AONOHAKO_NATIVE_CPU_PROFILE %q", value)
	}
}

type RuntimeTuningConfig struct {
	NativeCPUProfile           string
	JVMHeapPercent             int
	JavaStackSizeKB            int
	Java21CDS                  bool
	GoMemoryReserveMB          int
	GoGOGC                     int
	ErlangSchedulers           int
	ErlangAsyncThreads         int
	DotnetGCHeapPercent        int
	KotlinNativeCompilerHeapMB int
	DenoOldSpacePercent        int
	NodeOldSpacePercent        int
	NodeMaxSemiSpaceMB         int
	NodeStackSizeKB            int
	WasmtimeMemoryGuardBytes   int
	WasmtimeMaxWasmStackBytes  int

	goMemoryReserveExplicitZero    bool
	erlangAsyncThreadsExplicitZero bool
}

const (
	defaultMaxPendingQueue       = 16
	defaultMaxActiveStreams      = 64
	defaultMaxActiveUploads      = 4
	defaultMaxPrincipalUploads   = 2
	defaultPlatformBodyHashSlots = 4
	maxPlatformBodyHashSlots     = 64

	defaultJVMHeapPercent             = 50
	minJVMHeapPercent                 = 25
	maxJVMHeapPercent                 = 75
	defaultJavaStackSizeKB            = 16 * 1024
	minJavaStackSizeKB                = 1024
	maxJavaStackSizeKB                = 64 * 1024
	defaultGoMemoryReserveMB          = 32
	minGoMemoryReserveMB              = 0
	maxGoMemoryReserveMB              = 256
	defaultGoGOGC                     = 50
	minGoGOGC                         = 10
	maxGoGOGC                         = 200
	defaultErlangSchedulers           = 1
	minErlangSchedulers               = 1
	maxErlangSchedulers               = 4
	defaultErlangAsyncThreads         = 1
	minErlangAsyncThreads             = 0
	maxErlangAsyncThreads             = 4
	defaultDotnetGCHeapPercent        = 60
	minDotnetGCHeapPercent            = 25
	maxDotnetGCHeapPercent            = 80
	defaultKotlinNativeCompilerHeapMB = 1024
	minKotlinNativeCompilerHeapMB     = 256
	maxKotlinNativeCompilerHeapMB     = 1536
	defaultDenoOldSpacePercent        = 60
	minDenoOldSpacePercent            = 30
	maxDenoOldSpacePercent            = 75
	defaultNodeOldSpacePercent        = 60
	minNodeOldSpacePercent            = 30
	maxNodeOldSpacePercent            = 75
	defaultNodeMaxSemiSpaceMB         = 8
	minNodeMaxSemiSpaceMB             = 1
	maxNodeMaxSemiSpaceMB             = 16
	defaultNodeStackSizeKB            = 2048
	minNodeStackSizeKB                = 512
	maxNodeStackSizeKB                = 8192
	defaultWasmtimeMemoryGuardBytes   = 64 << 10
	minWasmtimeMemoryGuardBytes       = 64 << 10
	maxWasmtimeMemoryGuardBytes       = 16 << 20
	defaultWasmtimeMaxWasmStackBytes  = 1 << 20
	minWasmtimeMaxWasmStackBytes      = 256 << 10
	maxWasmtimeMaxWasmStackBytes      = 8 << 20
	maxAuthoritativeWorkRootBytes     = 1 << 30
	maxAuthoritativeWorkRootFiles     = 1 << 20
)

const maxCloudRunCommunicationWorkRootFiles = 1 << 22

const clockProbeDigest = "sha256:4300ef9276d94a8fd549e8720c6e47f950829dd8c661bd5a6c51082de3a57f77"

const ClockProbeImage = "aonohako@" + clockProbeDigest

// The same frozen image may be mirrored under different registry names.
func matchesClockProbeImage(image string) bool {
	name, digest, ok := strings.Cut(image, "@")
	return ok && name != "" && digest == clockProbeDigest
}

type Config struct {
	ClockProbeDir                        string
	Port                                 string
	MaxActiveRuns                        int
	MaxPendingQueue                      int
	MaxActiveStreams                     int
	MaxActiveUploads                     int
	MaxPrincipalUploads                  int
	MaxRetainedRequestBytes              int64
	PlatformBodyHashConcurrency          int
	MaxPrincipalStreams                  int
	MaxPrincipalRequestsPerMinute        int
	HeartbeatInterval                    time.Duration
	BodyReadTimeout                      time.Duration
	CommunicationEnabled                 bool
	CompetitiveRuntimeFingerprint        string
	CommunicationMaxParticipants         int
	CommunicationMemoryBudgetMB          int
	CommunicationCPUCount                int
	CommunicationWallBudgetMs            int
	AllowRequestNetwork                  bool
	NetworkEgressIsolated                bool
	AllowRequestRuntimeProfile           bool
	DefaultGoModuleMode                  gomodulepolicy.Mode
	AllowRequestGoInstalledModules       bool
	ProblemGoModuleModes                 map[string]gomodulepolicy.Mode
	DefaultPythonLibraryMode             pythonpolicy.LibraryMode
	AllowRequestPythonInstalledLibraries bool
	ProblemPythonLibraryModes            map[string]pythonpolicy.LibraryMode
	DefaultRustCrateMode                 rustpolicy.CrateMode
	AllowRequestRustInstalledCrates      bool
	ProblemRustCrateModes                map[string]rustpolicy.CrateMode
	RequireWorkRootTmpfs                 bool
	WorkRootMaxBytes                     int
	WorkRootMaxFiles                     int
	TrustedRunnerIngress                 bool
	TrustedPlatformHeaders               bool
	TrustedPlatformHeaderCIDRs           []string
	Execution                            ExecutionConfig
	InboundAuth                          InboundAuthConfig
}

func Load() (Config, error) {
	competitiveRuntimeFingerprint := os.Getenv("AONOHAKO_COMPETITIVE_RUNTIME_FINGERPRINT")
	if competitiveRuntimeFingerprint != "" && !runtimeidentity.ValidImageDigest(competitiveRuntimeFingerprint) {
		return Config{}, fmt.Errorf("AONOHAKO_COMPETITIVE_RUNTIME_FINGERPRINT must be the deployed immutable sha256 image digest")
	}
	port := getenv("PORT", "8080")
	runtimePlatform, err := platform.CurrentRuntimeOptions()
	if err != nil {
		return Config{}, err
	}
	maxActive, err := parsePositiveIntEnv("AONOHAKO_MAX_ACTIVE_RUNS", os.Getenv("AONOHAKO_MAX_ACTIVE_RUNS"), defaultMaxActiveRuns(runtimePlatform))
	if err != nil {
		return Config{}, err
	}
	probeDir := os.Getenv("AONOHAKO_CLOCK_PROBE_DIR")
	if probeDir != "" && (!filepath.IsAbs(probeDir) || maxActive != 1 ||
		runtimePlatform.ExecutionTransport != platform.ExecutionTransportEmbedded ||
		runtimePlatform.SandboxBackend != platform.SandboxBackendHelper ||
		!matchesClockProbeImage(os.Getenv("AONOHAKO_CLOCK_PROBE_IMAGE"))) {
		return Config{}, fmt.Errorf("AONOHAKO_CLOCK_PROBE_DIR requires an absolute directory, one active run, embedded helper execution and the registered AONOHAKO_CLOCK_PROBE_IMAGE")
	}
	maxPending, err := parseNonNegativeIntEnv("AONOHAKO_MAX_PENDING_QUEUE", os.Getenv("AONOHAKO_MAX_PENDING_QUEUE"), defaultMaxPendingQueue)
	if err != nil {
		return Config{}, err
	}
	maxActiveStreams, err := parseNonNegativeIntEnv("AONOHAKO_MAX_ACTIVE_STREAMS", os.Getenv("AONOHAKO_MAX_ACTIVE_STREAMS"), defaultMaxActiveStreams)
	if err != nil {
		return Config{}, err
	}
	maxActiveUploads, err := parseNonNegativeIntEnv("AONOHAKO_MAX_ACTIVE_UPLOADS", os.Getenv("AONOHAKO_MAX_ACTIVE_UPLOADS"), defaultUploadLimit(runtimePlatform, defaultMaxActiveUploads))
	if err != nil {
		return Config{}, err
	}
	maxPrincipalUploads, err := parseNonNegativeIntEnv("AONOHAKO_MAX_PRINCIPAL_ACTIVE_UPLOADS", os.Getenv("AONOHAKO_MAX_PRINCIPAL_ACTIVE_UPLOADS"), defaultUploadLimit(runtimePlatform, defaultMaxPrincipalUploads))
	if err != nil {
		return Config{}, err
	}
	maxRetainedRequestBytes, err := parsePositiveIntEnv("AONOHAKO_MAX_RETAINED_REQUEST_BYTES", os.Getenv("AONOHAKO_MAX_RETAINED_REQUEST_BYTES"), DefaultMaxRetainedRequestBytes)
	if err != nil {
		return Config{}, err
	}
	platformBodyHashConcurrency, err := parseBoundedIntEnv("AONOHAKO_PLATFORM_BODY_HASH_CONCURRENCY", os.Getenv("AONOHAKO_PLATFORM_BODY_HASH_CONCURRENCY"), defaultPlatformBodyHashConcurrency(maxActiveStreams, maxActive), 1, maxPlatformBodyHashSlots)
	if err != nil {
		return Config{}, err
	}
	maxPrincipalStreams, err := parseNonNegativeIntEnv("AONOHAKO_MAX_PRINCIPAL_ACTIVE_STREAMS", os.Getenv("AONOHAKO_MAX_PRINCIPAL_ACTIVE_STREAMS"), defaultMaxPrincipalStreams(runtimePlatform))
	if err != nil {
		return Config{}, err
	}
	maxPrincipalRequestsPerMinute, err := parseNonNegativeIntEnv("AONOHAKO_MAX_PRINCIPAL_REQUESTS_PER_MINUTE", os.Getenv("AONOHAKO_MAX_PRINCIPAL_REQUESTS_PER_MINUTE"), defaultMaxPrincipalRequestsPerMinute(runtimePlatform))
	if err != nil {
		return Config{}, err
	}
	if runtimePlatform.DeploymentTarget != platform.DeploymentTargetDev {
		if maxPending == 0 {
			return Config{}, fmt.Errorf("AONOHAKO_MAX_PENDING_QUEUE=0 is only allowed with AONOHAKO_DEPLOYMENT_TARGET=dev")
		}
		if maxActiveStreams == 0 {
			return Config{}, fmt.Errorf("AONOHAKO_MAX_ACTIVE_STREAMS=0 is only allowed with AONOHAKO_DEPLOYMENT_TARGET=dev")
		}
		if maxActiveUploads == 0 {
			return Config{}, fmt.Errorf("AONOHAKO_MAX_ACTIVE_UPLOADS=0 is only allowed with AONOHAKO_DEPLOYMENT_TARGET=dev")
		}
		if maxPrincipalUploads == 0 {
			return Config{}, fmt.Errorf("AONOHAKO_MAX_PRINCIPAL_ACTIVE_UPLOADS=0 is only allowed with AONOHAKO_DEPLOYMENT_TARGET=dev")
		}
		if maxPrincipalStreams == 0 {
			return Config{}, fmt.Errorf("AONOHAKO_MAX_PRINCIPAL_ACTIVE_STREAMS=0 is only allowed with AONOHAKO_DEPLOYMENT_TARGET=dev")
		}
	}
	maxDurationSeconds64 := int64(^uint64(0)>>1) / int64(time.Second)
	maxDurationSeconds := int(^uint(0) >> 1)
	if int64(maxDurationSeconds) > maxDurationSeconds64 {
		maxDurationSeconds = int(maxDurationSeconds64)
	}
	heartbeatSec, err := parseBoundedIntEnv("AONOHAKO_HEARTBEAT_INTERVAL_SEC", os.Getenv("AONOHAKO_HEARTBEAT_INTERVAL_SEC"), 10, 1, maxDurationSeconds)
	if err != nil {
		return Config{}, err
	}
	bodyReadTimeoutSec, err := parseBoundedIntEnv("AONOHAKO_BODY_READ_TIMEOUT_SEC", os.Getenv("AONOHAKO_BODY_READ_TIMEOUT_SEC"), 30, 1, maxDurationSeconds)
	if err != nil {
		return Config{}, err
	}
	remoteSSEIdleTimeoutSec, err := parseBoundedIntEnv("AONOHAKO_REMOTE_SSE_IDLE_TIMEOUT_SEC", os.Getenv("AONOHAKO_REMOTE_SSE_IDLE_TIMEOUT_SEC"), int(remoteio.DefaultSSEIdleTimeout/time.Second), 1, maxDurationSeconds)
	if err != nil {
		return Config{}, err
	}
	remoteStrictProtocol, err := parseBoolEnv("AONOHAKO_REMOTE_STRICT_PROTOCOL", os.Getenv("AONOHAKO_REMOTE_STRICT_PROTOCOL"), defaultRemoteStrictProtocol(runtimePlatform))
	if err != nil {
		return Config{}, err
	}
	cpuNormalization, err := loadCPUNormalization()
	if err != nil {
		return Config{}, err
	}
	communicationEnabled, err := parseBoolEnv("AONOHAKO_COMMUNICATION_ENABLED", os.Getenv("AONOHAKO_COMMUNICATION_ENABLED"), false)
	if err != nil {
		return Config{}, err
	}
	communicationMaxParticipants, err := parseBoundedIntEnv(
		"AONOHAKO_COMMUNICATION_MAX_PARTICIPANTS",
		os.Getenv("AONOHAKO_COMMUNICATION_MAX_PARTICIPANTS"),
		runvalidation.MaxCommunicationParticipants,
		runvalidation.MinCommunicationParticipants,
		runvalidation.MaxCommunicationParticipants,
	)
	if err != nil {
		return Config{}, err
	}
	communicationMemoryBudgetMB, err := parseNonNegativeIntEnv("AONOHAKO_COMMUNICATION_MEMORY_BUDGET_MB", os.Getenv("AONOHAKO_COMMUNICATION_MEMORY_BUDGET_MB"), 0)
	if err != nil {
		return Config{}, err
	}
	if err := validateCommunicationMemoryBudget(runtimePlatform, communicationEnabled, communicationMemoryBudgetMB); err != nil {
		return Config{}, err
	}
	communicationCPUCount, err := parseNonNegativeIntEnv("AONOHAKO_COMMUNICATION_CPU_COUNT", os.Getenv("AONOHAKO_COMMUNICATION_CPU_COUNT"), 0)
	if err != nil {
		return Config{}, err
	}
	if err := validateCommunicationCPUCount(runtimePlatform, communicationEnabled, communicationCPUCount, runtime.GOMAXPROCS(0)); err != nil {
		return Config{}, err
	}
	communicationWallBudgetMs, err := parseNonNegativeIntEnv("AONOHAKO_COMMUNICATION_WALL_BUDGET_MS", os.Getenv("AONOHAKO_COMMUNICATION_WALL_BUDGET_MS"), 0)
	if err != nil {
		return Config{}, err
	}
	if err := validateCommunicationWallBudget(runtimePlatform, communicationEnabled, communicationWallBudgetMs); err != nil {
		return Config{}, err
	}
	allowRequestNetwork, err := parseBoolEnv("AONOHAKO_ALLOW_REQUEST_NETWORK", os.Getenv("AONOHAKO_ALLOW_REQUEST_NETWORK"), defaultAllowRequestNetwork(runtimePlatform))
	if err != nil {
		return Config{}, err
	}
	networkEgressIsolated, err := parseBoolEnv("AONOHAKO_NETWORK_EGRESS_ISOLATED", os.Getenv("AONOHAKO_NETWORK_EGRESS_ISOLATED"), false)
	if err != nil {
		return Config{}, err
	}
	if err := validateNetworkEgressPolicy(runtimePlatform, allowRequestNetwork, networkEgressIsolated); err != nil {
		return Config{}, err
	}
	allowRequestRuntimeProfile, err := parseBoolEnv("AONOHAKO_ALLOW_REQUEST_RUNTIME_PROFILE", os.Getenv("AONOHAKO_ALLOW_REQUEST_RUNTIME_PROFILE"), defaultAllowRequestRuntimeProfile(runtimePlatform))
	if err != nil {
		return Config{}, err
	}
	defaultGoModuleMode, err := gomodulepolicy.ParseMode(getenv("AONOHAKO_DEFAULT_GO_MODULE_MODE", string(gomodulepolicy.ModeStdlib)))
	if err != nil {
		return Config{}, fmt.Errorf("AONOHAKO_DEFAULT_GO_MODULE_MODE %w", err)
	}
	allowRequestGoInstalledModules, err := parseBoolEnv("AONOHAKO_ALLOW_REQUEST_GO_INSTALLED_MODULES", os.Getenv("AONOHAKO_ALLOW_REQUEST_GO_INSTALLED_MODULES"), defaultAllowRequestGoInstalledModules(runtimePlatform))
	if err != nil {
		return Config{}, err
	}
	defaultPythonLibraryMode, err := pythonpolicy.ParseLibraryMode(getenv("AONOHAKO_DEFAULT_PYTHON_LIBRARY_MODE", string(pythonpolicy.LibraryModeStdlib)))
	if err != nil {
		return Config{}, fmt.Errorf("AONOHAKO_DEFAULT_PYTHON_LIBRARY_MODE %w", err)
	}
	allowRequestPythonLibraries, err := parseBoolEnv("AONOHAKO_ALLOW_REQUEST_PYTHON_INSTALLED_LIBRARIES", os.Getenv("AONOHAKO_ALLOW_REQUEST_PYTHON_INSTALLED_LIBRARIES"), defaultAllowRequestPythonLibraries(runtimePlatform))
	if err != nil {
		return Config{}, err
	}
	defaultRustCrateMode, err := rustpolicy.ParseCrateMode(getenv("AONOHAKO_DEFAULT_RUST_CRATE_MODE", string(rustpolicy.CrateModeStdlib)))
	if err != nil {
		return Config{}, fmt.Errorf("AONOHAKO_DEFAULT_RUST_CRATE_MODE %w", err)
	}
	allowRequestRustInstalledCrates, err := parseBoolEnv("AONOHAKO_ALLOW_REQUEST_RUST_INSTALLED_CRATES", os.Getenv("AONOHAKO_ALLOW_REQUEST_RUST_INSTALLED_CRATES"), defaultAllowRequestRustCrates(runtimePlatform))
	if err != nil {
		return Config{}, err
	}
	requireWorkRootTmpfs, err := parseBoolEnv("AONOHAKO_REQUIRE_WORK_ROOT_TMPFS", os.Getenv("AONOHAKO_REQUIRE_WORK_ROOT_TMPFS"), false)
	if err != nil {
		return Config{}, err
	}
	workRootMaxBytes, err := parseNonNegativeIntEnv("AONOHAKO_WORK_ROOT_MAX_BYTES", os.Getenv("AONOHAKO_WORK_ROOT_MAX_BYTES"), 0)
	if err != nil {
		return Config{}, err
	}
	workRootMaxFiles, err := parseNonNegativeIntEnv("AONOHAKO_WORK_ROOT_MAX_FILES", os.Getenv("AONOHAKO_WORK_ROOT_MAX_FILES"), 0)
	if err != nil {
		return Config{}, err
	}
	trustedRunnerIngress, err := parseBoolEnv("AONOHAKO_TRUSTED_RUNNER_INGRESS", os.Getenv("AONOHAKO_TRUSTED_RUNNER_INGRESS"), defaultTrustedRunnerIngress(runtimePlatform))
	if err != nil {
		return Config{}, err
	}
	trustedPlatformHeaders, err := parseBoolEnv("AONOHAKO_TRUSTED_PLATFORM_HEADERS", os.Getenv("AONOHAKO_TRUSTED_PLATFORM_HEADERS"), defaultTrustedPlatformHeaders(runtimePlatform))
	if err != nil {
		return Config{}, err
	}
	trustedPlatformHeaderCIDRs := []string(nil)
	if rawCIDRs := strings.TrimSpace(os.Getenv("AONOHAKO_PLATFORM_TRUSTED_PROXY_CIDRS")); rawCIDRs != "" {
		for _, rawCIDR := range strings.Split(rawCIDRs, ",") {
			cidr := strings.TrimSpace(rawCIDR)
			if cidr == "" {
				continue
			}
			_, parsed, err := net.ParseCIDR(cidr)
			if err != nil {
				return Config{}, fmt.Errorf("AONOHAKO_PLATFORM_TRUSTED_PROXY_CIDRS contains invalid CIDR %q: %w", cidr, err)
			}
			trustedPlatformHeaderCIDRs = append(trustedPlatformHeaderCIDRs, parsed.String())
		}
		if len(trustedPlatformHeaderCIDRs) == 0 {
			return Config{}, fmt.Errorf("AONOHAKO_PLATFORM_TRUSTED_PROXY_CIDRS must contain at least one CIDR when set")
		}
	}
	runtimeTuning := DefaultRuntimeTuningConfig()
	runtimeTuning.NativeCPUProfile, err = parseNativeCPUProfile(os.Getenv("AONOHAKO_NATIVE_CPU_PROFILE"), runtimePlatform)
	if err != nil {
		return Config{}, err
	}
	runtimeTuning.JVMHeapPercent, err = parseBoundedIntEnv("AONOHAKO_JVM_HEAP_PERCENT", os.Getenv("AONOHAKO_JVM_HEAP_PERCENT"), runtimeTuning.JVMHeapPercent, minJVMHeapPercent, maxJVMHeapPercent)
	if err != nil {
		return Config{}, err
	}
	runtimeTuning.JavaStackSizeKB, err = parseBoundedIntEnv("AONOHAKO_JAVA_STACK_SIZE_KB", os.Getenv("AONOHAKO_JAVA_STACK_SIZE_KB"), runtimeTuning.JavaStackSizeKB, minJavaStackSizeKB, maxJavaStackSizeKB)
	if err != nil {
		return Config{}, err
	}
	goMemoryReserveRaw := os.Getenv("AONOHAKO_GO_MEMORY_RESERVE_MB")
	runtimeTuning.GoMemoryReserveMB, err = parseBoundedIntEnv("AONOHAKO_GO_MEMORY_RESERVE_MB", goMemoryReserveRaw, runtimeTuning.GoMemoryReserveMB, minGoMemoryReserveMB, maxGoMemoryReserveMB)
	if err != nil {
		return Config{}, err
	}
	runtimeTuning.goMemoryReserveExplicitZero = strings.TrimSpace(goMemoryReserveRaw) != "" && runtimeTuning.GoMemoryReserveMB == 0
	runtimeTuning.GoGOGC, err = parseBoundedIntEnv("AONOHAKO_GO_GOGC", os.Getenv("AONOHAKO_GO_GOGC"), runtimeTuning.GoGOGC, minGoGOGC, maxGoGOGC)
	if err != nil {
		return Config{}, err
	}
	runtimeTuning.ErlangSchedulers, err = parseBoundedIntEnv("AONOHAKO_ERLANG_SCHEDULERS", os.Getenv("AONOHAKO_ERLANG_SCHEDULERS"), runtimeTuning.ErlangSchedulers, minErlangSchedulers, maxErlangSchedulers)
	if err != nil {
		return Config{}, err
	}
	erlangAsyncThreadsRaw := os.Getenv("AONOHAKO_ERLANG_ASYNC_THREADS")
	runtimeTuning.ErlangAsyncThreads, err = parseBoundedIntEnv("AONOHAKO_ERLANG_ASYNC_THREADS", erlangAsyncThreadsRaw, runtimeTuning.ErlangAsyncThreads, minErlangAsyncThreads, maxErlangAsyncThreads)
	if err != nil {
		return Config{}, err
	}
	runtimeTuning.erlangAsyncThreadsExplicitZero = strings.TrimSpace(erlangAsyncThreadsRaw) != "" && runtimeTuning.ErlangAsyncThreads == 0
	runtimeTuning.DotnetGCHeapPercent, err = parseBoundedIntEnv("AONOHAKO_DOTNET_GC_HEAP_PERCENT", os.Getenv("AONOHAKO_DOTNET_GC_HEAP_PERCENT"), runtimeTuning.DotnetGCHeapPercent, minDotnetGCHeapPercent, maxDotnetGCHeapPercent)
	if err != nil {
		return Config{}, err
	}
	runtimeTuning.KotlinNativeCompilerHeapMB, err = parseBoundedIntEnv("AONOHAKO_KOTLIN_NATIVE_COMPILER_HEAP_MB", os.Getenv("AONOHAKO_KOTLIN_NATIVE_COMPILER_HEAP_MB"), runtimeTuning.KotlinNativeCompilerHeapMB, minKotlinNativeCompilerHeapMB, maxKotlinNativeCompilerHeapMB)
	if err != nil {
		return Config{}, err
	}
	runtimeTuning.DenoOldSpacePercent, err = parseBoundedIntEnv("AONOHAKO_DENO_OLD_SPACE_PERCENT", os.Getenv("AONOHAKO_DENO_OLD_SPACE_PERCENT"), runtimeTuning.DenoOldSpacePercent, minDenoOldSpacePercent, maxDenoOldSpacePercent)
	if err != nil {
		return Config{}, err
	}
	runtimeTuning.NodeOldSpacePercent, err = parseBoundedIntEnv("AONOHAKO_NODE_OLD_SPACE_PERCENT", os.Getenv("AONOHAKO_NODE_OLD_SPACE_PERCENT"), runtimeTuning.NodeOldSpacePercent, minNodeOldSpacePercent, maxNodeOldSpacePercent)
	if err != nil {
		return Config{}, err
	}
	runtimeTuning.NodeMaxSemiSpaceMB, err = parseBoundedIntEnv("AONOHAKO_NODE_MAX_SEMI_SPACE_MB", os.Getenv("AONOHAKO_NODE_MAX_SEMI_SPACE_MB"), runtimeTuning.NodeMaxSemiSpaceMB, minNodeMaxSemiSpaceMB, maxNodeMaxSemiSpaceMB)
	if err != nil {
		return Config{}, err
	}
	runtimeTuning.NodeStackSizeKB, err = parseBoundedIntEnv("AONOHAKO_NODE_STACK_SIZE_KB", os.Getenv("AONOHAKO_NODE_STACK_SIZE_KB"), runtimeTuning.NodeStackSizeKB, minNodeStackSizeKB, maxNodeStackSizeKB)
	if err != nil {
		return Config{}, err
	}
	runtimeTuning.WasmtimeMemoryGuardBytes, err = parseBoundedIntEnv("AONOHAKO_WASMTIME_MEMORY_GUARD_BYTES", os.Getenv("AONOHAKO_WASMTIME_MEMORY_GUARD_BYTES"), runtimeTuning.WasmtimeMemoryGuardBytes, minWasmtimeMemoryGuardBytes, maxWasmtimeMemoryGuardBytes)
	if err != nil {
		return Config{}, err
	}
	runtimeTuning.WasmtimeMaxWasmStackBytes, err = parseBoundedIntEnv("AONOHAKO_WASMTIME_MAX_WASM_STACK_BYTES", os.Getenv("AONOHAKO_WASMTIME_MAX_WASM_STACK_BYTES"), runtimeTuning.WasmtimeMaxWasmStackBytes, minWasmtimeMaxWasmStackBytes, maxWasmtimeMaxWasmStackBytes)
	if err != nil {
		return Config{}, err
	}
	runtimeTuningProfiles := map[string]RuntimeTuningConfig(nil)
	if rawProfiles := strings.TrimSpace(os.Getenv("AONOHAKO_RUNTIME_TUNING_PROFILES")); rawProfiles != "" {
		parsedProfiles := map[string]map[string]int{}
		if err := json.Unmarshal([]byte(rawProfiles), &parsedProfiles); err != nil {
			return Config{}, fmt.Errorf("AONOHAKO_RUNTIME_TUNING_PROFILES must be a JSON object of numeric profile overrides: %w", err)
		}
		if len(parsedProfiles) == 0 {
			return Config{}, fmt.Errorf("AONOHAKO_RUNTIME_TUNING_PROFILES must define at least one profile when set")
		}
		runtimeTuningProfiles = make(map[string]RuntimeTuningConfig, len(parsedProfiles))
		for profileName, values := range parsedProfiles {
			if profileName == "" {
				return Config{}, fmt.Errorf("AONOHAKO_RUNTIME_TUNING_PROFILES contains an empty profile name")
			}
			if err := runtimepolicy.ValidateProfileName(profileName); err != nil {
				return Config{}, fmt.Errorf("AONOHAKO_RUNTIME_TUNING_PROFILES profile %q is invalid: %w", profileName, err)
			}
			profileTuning := runtimeTuning
			for key, value := range values {
				envName := "AONOHAKO_RUNTIME_TUNING_PROFILES." + profileName + "." + key
				rawValue := strconv.Itoa(value)
				switch key {
				case "jvm_heap_percent":
					profileTuning.JVMHeapPercent, err = parseBoundedIntEnv(envName, rawValue, profileTuning.JVMHeapPercent, minJVMHeapPercent, maxJVMHeapPercent)
				case "java21_cds":
					profileTuning.Java21CDS, err = parseBoolEnv(envName, rawValue, profileTuning.Java21CDS)
				case "java_stack_size_kb":
					profileTuning.JavaStackSizeKB, err = parseBoundedIntEnv(envName, rawValue, profileTuning.JavaStackSizeKB, minJavaStackSizeKB, maxJavaStackSizeKB)
				case "go_memory_reserve_mb":
					profileTuning.GoMemoryReserveMB, err = parseBoundedIntEnv(envName, rawValue, profileTuning.GoMemoryReserveMB, minGoMemoryReserveMB, maxGoMemoryReserveMB)
					profileTuning.goMemoryReserveExplicitZero = value == 0
				case "go_gogc":
					profileTuning.GoGOGC, err = parseBoundedIntEnv(envName, rawValue, profileTuning.GoGOGC, minGoGOGC, maxGoGOGC)
				case "erlang_schedulers":
					profileTuning.ErlangSchedulers, err = parseBoundedIntEnv(envName, rawValue, profileTuning.ErlangSchedulers, minErlangSchedulers, maxErlangSchedulers)
				case "erlang_async_threads":
					profileTuning.ErlangAsyncThreads, err = parseBoundedIntEnv(envName, rawValue, profileTuning.ErlangAsyncThreads, minErlangAsyncThreads, maxErlangAsyncThreads)
					profileTuning.erlangAsyncThreadsExplicitZero = value == 0
				case "dotnet_gc_heap_percent":
					profileTuning.DotnetGCHeapPercent, err = parseBoundedIntEnv(envName, rawValue, profileTuning.DotnetGCHeapPercent, minDotnetGCHeapPercent, maxDotnetGCHeapPercent)
				case "kotlin_native_compiler_heap_mb":
					profileTuning.KotlinNativeCompilerHeapMB, err = parseBoundedIntEnv(envName, rawValue, profileTuning.KotlinNativeCompilerHeapMB, minKotlinNativeCompilerHeapMB, maxKotlinNativeCompilerHeapMB)
				case "deno_old_space_percent":
					profileTuning.DenoOldSpacePercent, err = parseBoundedIntEnv(envName, rawValue, profileTuning.DenoOldSpacePercent, minDenoOldSpacePercent, maxDenoOldSpacePercent)
				case "node_old_space_percent":
					profileTuning.NodeOldSpacePercent, err = parseBoundedIntEnv(envName, rawValue, profileTuning.NodeOldSpacePercent, minNodeOldSpacePercent, maxNodeOldSpacePercent)
				case "node_max_semi_space_mb":
					profileTuning.NodeMaxSemiSpaceMB, err = parseBoundedIntEnv(envName, rawValue, profileTuning.NodeMaxSemiSpaceMB, minNodeMaxSemiSpaceMB, maxNodeMaxSemiSpaceMB)
				case "node_stack_size_kb":
					profileTuning.NodeStackSizeKB, err = parseBoundedIntEnv(envName, rawValue, profileTuning.NodeStackSizeKB, minNodeStackSizeKB, maxNodeStackSizeKB)
				case "wasmtime_memory_guard_bytes":
					profileTuning.WasmtimeMemoryGuardBytes, err = parseBoundedIntEnv(envName, rawValue, profileTuning.WasmtimeMemoryGuardBytes, minWasmtimeMemoryGuardBytes, maxWasmtimeMemoryGuardBytes)
				case "wasmtime_max_wasm_stack_bytes":
					profileTuning.WasmtimeMaxWasmStackBytes, err = parseBoundedIntEnv(envName, rawValue, profileTuning.WasmtimeMaxWasmStackBytes, minWasmtimeMaxWasmStackBytes, maxWasmtimeMaxWasmStackBytes)
				default:
					return Config{}, fmt.Errorf("AONOHAKO_RUNTIME_TUNING_PROFILES profile %q contains unsupported key %q", profileName, key)
				}
				if err != nil {
					return Config{}, err
				}
			}
			runtimeTuningProfiles[profileName] = profileTuning.WithSafeDefaults()
		}
	}
	problemRuntimeProfiles := map[string]string(nil)
	if rawProblemProfiles := strings.TrimSpace(os.Getenv("AONOHAKO_PROBLEM_RUNTIME_PROFILES")); rawProblemProfiles != "" {
		parsedProblemProfiles := map[string]string{}
		if err := json.Unmarshal([]byte(rawProblemProfiles), &parsedProblemProfiles); err != nil {
			return Config{}, fmt.Errorf("AONOHAKO_PROBLEM_RUNTIME_PROFILES must be a JSON object mapping problem IDs to runtime profile names: %w", err)
		}
		if len(parsedProblemProfiles) == 0 {
			return Config{}, fmt.Errorf("AONOHAKO_PROBLEM_RUNTIME_PROFILES must define at least one problem mapping when set")
		}
		problemRuntimeProfiles = make(map[string]string, len(parsedProblemProfiles))
		for problemID, profileName := range parsedProblemProfiles {
			if problemID == "" {
				return Config{}, fmt.Errorf("AONOHAKO_PROBLEM_RUNTIME_PROFILES contains an empty problem_id")
			}
			if err := runtimepolicy.ValidateProblemID(problemID); err != nil {
				return Config{}, fmt.Errorf("AONOHAKO_PROBLEM_RUNTIME_PROFILES problem_id %q is invalid: %w", problemID, err)
			}
			if profileName == "" {
				return Config{}, fmt.Errorf("AONOHAKO_PROBLEM_RUNTIME_PROFILES problem_id %q maps to an empty runtime_profile", problemID)
			}
			if err := runtimepolicy.ValidateProfileName(profileName); err != nil {
				return Config{}, fmt.Errorf("AONOHAKO_PROBLEM_RUNTIME_PROFILES problem_id %q maps to invalid runtime_profile %q: %w", problemID, profileName, err)
			}
			if _, ok := runtimeTuningProfiles[profileName]; !ok {
				return Config{}, fmt.Errorf("AONOHAKO_PROBLEM_RUNTIME_PROFILES problem_id %q maps to unknown runtime_profile %q", problemID, profileName)
			}
			problemRuntimeProfiles[problemID] = profileName
		}
	}
	problemPythonLibraryModes := map[string]pythonpolicy.LibraryMode(nil)
	problemGoModuleModes := map[string]gomodulepolicy.Mode(nil)
	if rawProblemModes := strings.TrimSpace(os.Getenv("AONOHAKO_PROBLEM_GO_MODULE_MODES")); rawProblemModes != "" {
		parsedProblemModes := map[string]string{}
		if err := json.Unmarshal([]byte(rawProblemModes), &parsedProblemModes); err != nil {
			return Config{}, fmt.Errorf("AONOHAKO_PROBLEM_GO_MODULE_MODES must be a JSON object mapping problem IDs to Go module modes: %w", err)
		}
		if len(parsedProblemModes) == 0 {
			return Config{}, fmt.Errorf("AONOHAKO_PROBLEM_GO_MODULE_MODES must define at least one problem mapping when set")
		}
		problemGoModuleModes = make(map[string]gomodulepolicy.Mode, len(parsedProblemModes))
		for problemID, rawMode := range parsedProblemModes {
			if problemID == "" {
				return Config{}, fmt.Errorf("AONOHAKO_PROBLEM_GO_MODULE_MODES contains an empty problem_id")
			}
			if err := runtimepolicy.ValidateProblemID(problemID); err != nil {
				return Config{}, fmt.Errorf("AONOHAKO_PROBLEM_GO_MODULE_MODES problem_id %q is invalid: %w", problemID, err)
			}
			mode, err := gomodulepolicy.ParseMode(rawMode)
			if err != nil {
				return Config{}, fmt.Errorf("AONOHAKO_PROBLEM_GO_MODULE_MODES problem_id %q %w", problemID, err)
			}
			problemGoModuleModes[problemID] = mode
		}
	}
	if rawProblemModes := strings.TrimSpace(os.Getenv("AONOHAKO_PROBLEM_PYTHON_LIBRARY_MODES")); rawProblemModes != "" {
		parsedProblemModes := map[string]string{}
		if err := json.Unmarshal([]byte(rawProblemModes), &parsedProblemModes); err != nil {
			return Config{}, fmt.Errorf("AONOHAKO_PROBLEM_PYTHON_LIBRARY_MODES must be a JSON object mapping problem IDs to Python library modes: %w", err)
		}
		if len(parsedProblemModes) == 0 {
			return Config{}, fmt.Errorf("AONOHAKO_PROBLEM_PYTHON_LIBRARY_MODES must define at least one problem mapping when set")
		}
		problemPythonLibraryModes = make(map[string]pythonpolicy.LibraryMode, len(parsedProblemModes))
		for problemID, rawMode := range parsedProblemModes {
			if problemID == "" {
				return Config{}, fmt.Errorf("AONOHAKO_PROBLEM_PYTHON_LIBRARY_MODES contains an empty problem_id")
			}
			if err := runtimepolicy.ValidateProblemID(problemID); err != nil {
				return Config{}, fmt.Errorf("AONOHAKO_PROBLEM_PYTHON_LIBRARY_MODES problem_id %q is invalid: %w", problemID, err)
			}
			mode, err := pythonpolicy.ParseLibraryMode(rawMode)
			if err != nil {
				return Config{}, fmt.Errorf("AONOHAKO_PROBLEM_PYTHON_LIBRARY_MODES problem_id %q %w", problemID, err)
			}
			problemPythonLibraryModes[problemID] = mode
		}
	}
	problemRustCrateModes := map[string]rustpolicy.CrateMode(nil)
	if rawProblemModes := strings.TrimSpace(os.Getenv("AONOHAKO_PROBLEM_RUST_CRATE_MODES")); rawProblemModes != "" {
		parsedProblemModes := map[string]string{}
		if err := json.Unmarshal([]byte(rawProblemModes), &parsedProblemModes); err != nil {
			return Config{}, fmt.Errorf("AONOHAKO_PROBLEM_RUST_CRATE_MODES must be a JSON object mapping problem IDs to Rust crate modes: %w", err)
		}
		if len(parsedProblemModes) == 0 {
			return Config{}, fmt.Errorf("AONOHAKO_PROBLEM_RUST_CRATE_MODES must define at least one problem mapping when set")
		}
		problemRustCrateModes = make(map[string]rustpolicy.CrateMode, len(parsedProblemModes))
		for problemID, rawMode := range parsedProblemModes {
			if problemID == "" {
				return Config{}, fmt.Errorf("AONOHAKO_PROBLEM_RUST_CRATE_MODES contains an empty problem_id")
			}
			if err := runtimepolicy.ValidateProblemID(problemID); err != nil {
				return Config{}, fmt.Errorf("AONOHAKO_PROBLEM_RUST_CRATE_MODES problem_id %q is invalid: %w", problemID, err)
			}
			mode, err := rustpolicy.ParseCrateMode(rawMode)
			if err != nil {
				return Config{}, fmt.Errorf("AONOHAKO_PROBLEM_RUST_CRATE_MODES problem_id %q %w", problemID, err)
			}
			problemRustCrateModes[problemID] = mode
		}
	}
	workMeasurement, err := durante.ParseConfig(os.Getenv("AONOHAKO_DURANTE_FAMILIES"), os.Getenv("AONOHAKO_DURANTE_DRRUN"), os.Getenv("AONOHAKO_DURANTE_CLIENT"), os.Getenv("AONOHAKO_DURANTE_DISPATCH_PROFILE"))
	if err != nil {
		return Config{}, err
	}
	workMeasurement.ResourcePolicy, err = durante.ParseResourcePolicy(os.Getenv("AONOHAKO_DURANTE_RESOURCE_POLICY"))
	if err != nil {
		return Config{}, fmt.Errorf("AONOHAKO_DURANTE_RESOURCE_POLICY: %w", err)
	}
	workMeasurement.Observe, err = parseBoolEnv("AONOHAKO_DURANTE_OBSERVE", os.Getenv("AONOHAKO_DURANTE_OBSERVE"), false)
	if err != nil {
		return Config{}, err
	}
	if workMeasurement.Observe && workMeasurement.ResourcePolicy == nil {
		return Config{}, fmt.Errorf("AONOHAKO_DURANTE_OBSERVE requires AONOHAKO_DURANTE_RESOURCE_POLICY for bounded diagnostic replays")
	}
	if workMeasurement.ResourcePolicy != nil {
		// Raw envelopes apply to every compatible enabled family. Keep the
		// runtime and dispatch exclusions used during request admission.
		usableFamily := false
		for _, family := range workMeasurement.Families {
			if durante.ValidateMeasurementFamily(family) != nil {
				continue
			}
			if workMeasurement.DispatchProfile == durante.DispatchGLIBC241 && family != "cpp" {
				continue
			}
			usableFamily = true
			break
		}
		if !usableFamily {
			return Config{}, fmt.Errorf("AONOHAKO_DURANTE_RESOURCE_POLICY requires an enabled, supported family compatible with its dispatch profile")
		}
		if err := workMeasurement.ResourcePolicy.ValidateAdmission(maxActive, workRootMaxBytes); err != nil {
			return Config{}, fmt.Errorf("AONOHAKO_DURANTE_RESOURCE_POLICY: %w", err)
		}
	}
	workMeasurement.TimePolicy, err = durante.ParseTimePolicy(os.Getenv("AONOHAKO_DURANTE_TIME_POLICY"))
	if err != nil {
		return Config{}, fmt.Errorf("AONOHAKO_DURANTE_TIME_POLICY: %w", err)
	}
	workMeasurement.TimeModels, err = durante.ParseTimeModels(os.Getenv("AONOHAKO_DURANTE_TIME_MODELS"))
	if err != nil {
		return Config{}, fmt.Errorf("AONOHAKO_DURANTE_TIME_MODELS: %w", err)
	}
	workMeasurement.RuntimeImage = os.Getenv("AONOHAKO_DURANTE_RUNTIME_IMAGE")
	switch strings.TrimSpace(os.Getenv("AONOHAKO_DURANTE_LATENCY_BOUND")) {
	case "", "off":
	case "v1":
		if len(workMeasurement.Families) == 0 {
			return Config{}, fmt.Errorf("AONOHAKO_DURANTE_LATENCY_BOUND requires an enabled measurement family")
		}
		workMeasurement.LatencyBound = true
	default:
		return Config{}, fmt.Errorf("AONOHAKO_DURANTE_LATENCY_BOUND must be empty, off or v1")
	}
	switch strings.TrimSpace(os.Getenv("AONOHAKO_DURANTE_MEMORY_OPERAND_BYTES")) {
	case "", "off":
	case "v1":
		workMeasurement.MemoryOperandBytes = true
	default:
		return Config{}, fmt.Errorf("AONOHAKO_DURANTE_MEMORY_OPERAND_BYTES must be empty, off or v1")
	}
	if err := workMeasurement.ValidateCounters(); err != nil {
		return Config{}, fmt.Errorf("AONOHAKO_DURANTE_MEMORY_OPERAND_BYTES: %w", err)
	}
	workMeasurement.CPUIDProfile, err = durante.ParseCPUIDProfile(os.Getenv("AONOHAKO_DURANTE_CPUID_PROFILE"))
	if err != nil {
		return Config{}, fmt.Errorf("AONOHAKO_DURANTE_CPUID_PROFILE: %w", err)
	}
	if workMeasurement.CPUIDProfile != "" && len(workMeasurement.Families) == 0 {
		return Config{}, fmt.Errorf("AONOHAKO_DURANTE_CPUID_PROFILE requires an enabled measurement family")
	}
	workMeasurement.RuntimeDeterminism, err = durante.ParseRuntimeDeterminism(os.Getenv("AONOHAKO_DURANTE_RUNTIME_DETERMINISM"))
	if err != nil {
		return Config{}, fmt.Errorf("AONOHAKO_DURANTE_RUNTIME_DETERMINISM: %w", err)
	}
	if workMeasurement.RuntimeDeterminism != "" && len(workMeasurement.Families) == 0 {
		return Config{}, fmt.Errorf("AONOHAKO_DURANTE_RUNTIME_DETERMINISM requires an enabled measurement family")
	}
	// Legacy time models cannot bind the standardized process environment.
	if runtimeTuning.NativeCPUProfile != "" && (workMeasurement.TimePolicy != nil || (workMeasurement.TimeModels != nil && workMeasurement.TimeModels.Schema != 2)) {
		return Config{}, fmt.Errorf("AONOHAKO_NATIVE_CPU_PROFILE requires schema 2 runtime options for Durante time estimates")
	}
	if err := workMeasurement.ValidateTimeConfiguration(); err != nil {
		return Config{}, fmt.Errorf("durante time configuration (AONOHAKO_DURANTE_TIME_POLICY, AONOHAKO_DURANTE_TIME_MODELS, AONOHAKO_DURANTE_RUNTIME_IMAGE, AONOHAKO_DURANTE_RUNTIME_DETERMINISM): %w", err)
	}
	workMeasurement.Judge, err = durante.ParseJudgePolicy(os.Getenv("AONOHAKO_DURANTE_JUDGE_MODE"), os.Getenv("AONOHAKO_DURANTE_JUDGE_FAMILIES"), os.Getenv("AONOHAKO_DURANTE_JUDGE_INTEGRITY"), os.Getenv("AONOHAKO_DURANTE_JUDGE_INTEGRITY_RATIO"))
	if err != nil {
		return Config{}, fmt.Errorf("AONOHAKO_DURANTE_JUDGE_MODE (AONOHAKO_DURANTE_JUDGE_FAMILIES, AONOHAKO_DURANTE_JUDGE_INTEGRITY, AONOHAKO_DURANTE_JUDGE_INTEGRITY_RATIO): %w", err)
	}
	if err := workMeasurement.Judge.Validate(workMeasurement); err != nil {
		return Config{}, fmt.Errorf("durante judge configuration: %w", err)
	}
	if raw, present := os.LookupEnv("AONOHAKO_DURANTE_JUDGE_CASES"); present {
		workMeasurement.JudgeCases, err = durante.ParseJudgeCases(raw)
		if err == nil {
			err = workMeasurement.ValidateJudgeCases()
		}
		if err != nil {
			return Config{}, fmt.Errorf("AONOHAKO_DURANTE_JUDGE_CASES: %w", err)
		}
	}
	workMeasurement.AutoJudge, err = parseBoolEnv("AONOHAKO_DURANTE_JUDGE_AUTO", os.Getenv("AONOHAKO_DURANTE_JUDGE_AUTO"), false)
	if err != nil {
		return Config{}, err
	}
	if workMeasurement.AutoJudge && (!workMeasurement.Judge.VerdictsAllowed || !workMeasurement.JudgeCases.BindsNominalLimits()) {
		return Config{}, fmt.Errorf("AONOHAKO_DURANTE_JUDGE_AUTO requires judge mode on and AONOHAKO_DURANTE_JUDGE_CASES schema 2 with qualified wall_time_ms and memory_mb")
	}
	workMeasurement.ConfirmAutoTimeout, err = parseBoolEnv("AONOHAKO_DURANTE_JUDGE_AUTO_CONFIRM_TIMEOUT", os.Getenv("AONOHAKO_DURANTE_JUDGE_AUTO_CONFIRM_TIMEOUT"), false)
	if err != nil {
		return Config{}, err
	}
	if workMeasurement.ConfirmAutoTimeout && !workMeasurement.AutoJudge {
		return Config{}, fmt.Errorf("AONOHAKO_DURANTE_JUDGE_AUTO_CONFIRM_TIMEOUT requires AONOHAKO_DURANTE_JUDGE_AUTO")
	}
	if workMeasurement.JudgeCases.RequiresCPUConfirmation() && !workMeasurement.ConfirmAutoTimeout {
		return Config{}, fmt.Errorf("judge cases with confirm_completed_cpu require AONOHAKO_DURANTE_JUDGE_AUTO_CONFIRM_TIMEOUT")
	}
	execution := ExecutionConfig{
		WorkMeasurement: workMeasurement,
		Platform:        runtimePlatform,
		Remote: RemoteExecutorConfig{
			URL:            strings.TrimSpace(os.Getenv("AONOHAKO_REMOTE_RUNNER_URL")),
			Auth:           parseRemoteAuth(os.Getenv("AONOHAKO_REMOTE_RUNNER_AUTH")),
			BearerToken:    strings.TrimSpace(os.Getenv("AONOHAKO_REMOTE_RUNNER_TOKEN")),
			Audience:       strings.TrimSpace(os.Getenv("AONOHAKO_REMOTE_RUNNER_AUDIENCE")),
			SSEIdleTimeout: time.Duration(remoteSSEIdleTimeoutSec) * time.Second,
			StrictProtocol: remoteStrictProtocol,
		},
		CPUNormalization:       cpuNormalization,
		RuntimeTuning:          runtimeTuning,
		RuntimeTuningProfiles:  runtimeTuningProfiles,
		ProblemRuntimeProfiles: problemRuntimeProfiles,
		Cgroup: CgroupConfig{
			ParentDir: strings.TrimSpace(os.Getenv("AONOHAKO_CGROUP_PARENT")),
		},
	}
	inboundAuth := InboundAuthConfig{
		Mode:                        parseInboundAuth(os.Getenv("AONOHAKO_INBOUND_AUTH"), runtimePlatform),
		BearerToken:                 strings.TrimSpace(os.Getenv("AONOHAKO_API_BEARER_TOKEN")),
		PlatformPrincipalHMACSecret: strings.TrimSpace(os.Getenv("AONOHAKO_PLATFORM_PRINCIPAL_HMAC_SECRET")),
	}
	workRoot := strings.TrimSpace(os.Getenv("AONOHAKO_WORK_ROOT"))

	if platform.CloudRunMarkersPresent() && execution.Platform.DeploymentTarget != platform.DeploymentTargetCloudRun {
		return Config{}, fmt.Errorf("AONOHAKO_DEPLOYMENT_TARGET=cloudrun is required when Cloud Run markers are present")
	}
	if probeDir != "" && (cpuNormalization.Enabled || cpuNormalization.ShortCaseSampling || workMeasurement.Observe || workMeasurement.AutoJudge) {
		return Config{}, fmt.Errorf("AONOHAKO_CLOCK_PROBE_DIR requires ordinary native execution without CPU normalization, short-case sampling or automatic Durante observation/judging")
	}
	if execution.CPUNormalization.Enabled && !supportsCPUNormalization(execution.Platform) {
		return Config{}, fmt.Errorf("AONOHAKO_CPU_NORMALIZATION=true requires cloudrun embedded helper execution")
	}
	contract, err := execution.Platform.SecurityContract()
	if err != nil {
		return Config{}, err
	}
	if !contract.Implemented {
		return Config{}, fmt.Errorf("sandbox contract %s is reserved and is not implemented", contract.Name)
	}

	if execution.Platform.ExecutionTransport == platform.ExecutionTransportRemote {
		if execution.Remote.URL == "" {
			return Config{}, fmt.Errorf("AONOHAKO_REMOTE_RUNNER_URL is required for remote execution")
		}
		parsedURL, err := url.Parse(execution.Remote.URL)
		if err != nil {
			return Config{}, fmt.Errorf("AONOHAKO_REMOTE_RUNNER_URL is invalid: %w", err)
		}
		if !parsedURL.IsAbs() || parsedURL.Host == "" {
			return Config{}, fmt.Errorf("AONOHAKO_REMOTE_RUNNER_URL must be an absolute http(s) URL")
		}
		if parsedURL.Scheme != "http" && parsedURL.Scheme != "https" {
			return Config{}, fmt.Errorf("AONOHAKO_REMOTE_RUNNER_URL must use http or https")
		}
		if parsedURL.User != nil {
			return Config{}, fmt.Errorf("AONOHAKO_REMOTE_RUNNER_URL must not include credentials")
		}
		if parsedURL.RawQuery != "" || parsedURL.Fragment != "" {
			return Config{}, fmt.Errorf("AONOHAKO_REMOTE_RUNNER_URL must not include query or fragment components")
		}
		if runtimePlatform.DeploymentTarget != platform.DeploymentTargetDev && execution.Remote.Auth != RemoteAuthNone && parsedURL.Scheme != "https" {
			return Config{}, fmt.Errorf("AONOHAKO_REMOTE_RUNNER_URL must use https for authenticated remote execution outside dev")
		}
		switch execution.Remote.Auth {
		case RemoteAuthNone:
			if runtimePlatform.DeploymentTarget != platform.DeploymentTargetDev {
				return Config{}, fmt.Errorf("AONOHAKO_REMOTE_RUNNER_AUTH=none is only allowed with AONOHAKO_DEPLOYMENT_TARGET=dev; use bearer or cloudrun-idtoken")
			}
		case RemoteAuthBearer:
			if execution.Remote.BearerToken == "" {
				return Config{}, fmt.Errorf("AONOHAKO_REMOTE_RUNNER_TOKEN is required for bearer remote auth")
			}
		case RemoteAuthCloudRunIDToken:
			if execution.Remote.Audience == "" {
				execution.Remote.Audience = execution.Remote.URL
			}
		default:
			return Config{}, fmt.Errorf("unsupported remote auth mode: %s", execution.Remote.Auth)
		}
	}

	switch inboundAuth.Mode {
	case InboundAuthNone, InboundAuthPlatform:
	case InboundAuthBearer:
		if inboundAuth.BearerToken == "" {
			return Config{}, fmt.Errorf("AONOHAKO_API_BEARER_TOKEN is required for bearer inbound auth")
		}
	default:
		return Config{}, fmt.Errorf("unsupported inbound auth mode: %s", inboundAuth.Mode)
	}
	if inboundAuth.Mode == InboundAuthNone && runtimePlatform.DeploymentTarget != platform.DeploymentTargetDev {
		return Config{}, fmt.Errorf("AONOHAKO_INBOUND_AUTH=none is only allowed with AONOHAKO_DEPLOYMENT_TARGET=dev; use bearer or platform")
	}
	if inboundAuth.Mode == InboundAuthPlatform && runtimePlatform.DeploymentTarget != platform.DeploymentTargetDev && inboundAuth.PlatformPrincipalHMACSecret == "" {
		return Config{}, fmt.Errorf("AONOHAKO_INBOUND_AUTH=platform outside dev requires AONOHAKO_PLATFORM_PRINCIPAL_HMAC_SECRET")
	}

	if contract.RequiresRootParent && runtimePlatform.DeploymentTarget != platform.DeploymentTargetDev && !trustedRunnerIngress {
		return Config{}, fmt.Errorf("embedded helper execution outside dev requires AONOHAKO_TRUSTED_RUNNER_INGRESS=true")
	}

	selfHostedHelper := runtimePlatform.DeploymentTarget == platform.DeploymentTargetSelfHosted &&
		runtimePlatform.ExecutionTransport == platform.ExecutionTransportEmbedded &&
		runtimePlatform.SandboxBackend == platform.SandboxBackendHelper
	if execution.Cgroup.ParentDir != "" {
		if runtimePlatform.DeploymentTarget != platform.DeploymentTargetSelfHosted || runtimePlatform.ExecutionTransport != platform.ExecutionTransportEmbedded || runtimePlatform.SandboxBackend != platform.SandboxBackendHelper {
			return Config{}, fmt.Errorf("AONOHAKO_CGROUP_PARENT is supported only with selfhosted embedded helper execution")
		}
		if err := cgroup.ValidateParent(execution.Cgroup.ParentDir, []string{"cpu", "memory", "pids"}); err != nil {
			return Config{}, fmt.Errorf("AONOHAKO_CGROUP_PARENT validation failed: %w", err)
		}
	}

	if contract.RequiresSingleActiveRun && maxActive != 1 {
		return Config{}, fmt.Errorf("embedded helper execution requires AONOHAKO_MAX_ACTIVE_RUNS=1")
	}
	if contract.RequiresRootParent && (runtime.GOOS != "linux" || runtime.GOARCH != "amd64") {
		return Config{}, fmt.Errorf("embedded helper execution supports only linux/amd64; got %s/%s", runtime.GOOS, runtime.GOARCH)
	}
	if contract.RequiresRootParent && os.Geteuid() != 0 {
		return Config{}, fmt.Errorf("execution backend %s/%s requires root; for non-root development set AONOHAKO_EXECUTION_TRANSPORT=remote and AONOHAKO_SANDBOX_BACKEND=none with AONOHAKO_REMOTE_RUNNER_URL pointing at a hardened runner", execution.Platform.ExecutionTransport, execution.Platform.SandboxBackend)
	}
	if err := validateSelfHostedCgroupPolicy(selfHostedHelper, execution.Cgroup.ParentDir); err != nil {
		return Config{}, err
	}

	requiresAuthoritativeWorkRoot := contract.RequiresRootParent && runtimePlatform.DeploymentTarget != platform.DeploymentTargetDev
	cloudRunCommunication := runtimePlatform.DeploymentTarget == platform.DeploymentTargetCloudRun &&
		platform.SupportsCommunicationV1(runtimePlatform, execution.Cgroup.ParentDir, communicationEnabled)
	if err := validateAuthoritativeWorkRootPolicy(requiresAuthoritativeWorkRoot, requireWorkRootTmpfs, cloudRunCommunication, workRootMaxBytes, workRootMaxFiles); err != nil {
		return Config{}, err
	}

	if contract.RequiresDedicatedWorkRoot {
		if workRoot == "" {
			return Config{}, fmt.Errorf("AONOHAKO_WORK_ROOT is required for %s target", execution.Platform.DeploymentTarget)
		}
		info, err := os.Stat(workRoot)
		if err != nil {
			return Config{}, fmt.Errorf("AONOHAKO_WORK_ROOT validation failed: %w", err)
		}
		if !info.IsDir() {
			return Config{}, fmt.Errorf("AONOHAKO_WORK_ROOT is not a directory: %s", workRoot)
		}
		if info.Mode().Perm()&0o022 != 0 {
			return Config{}, fmt.Errorf("AONOHAKO_WORK_ROOT must not be group/world writable: %s", workRoot)
		}
		if stat, ok := info.Sys().(*syscall.Stat_t); ok && int(stat.Uid) != os.Geteuid() {
			return Config{}, fmt.Errorf("AONOHAKO_WORK_ROOT must be owned by uid %d", os.Geteuid())
		}
		probe, err := os.MkdirTemp(workRoot, ".aonohako-contract-*")
		if err != nil {
			return Config{}, fmt.Errorf("AONOHAKO_WORK_ROOT is not writable: %w", err)
		}
		_ = os.RemoveAll(probe)
		if requireWorkRootTmpfs {
			mount, err := workRootMountAt(workRoot, "/proc/self/mountinfo")
			if err != nil {
				return Config{}, fmt.Errorf("AONOHAKO_REQUIRE_WORK_ROOT_TMPFS validation failed: %w", err)
			}
			if mount.FSType != "tmpfs" {
				return Config{}, fmt.Errorf("AONOHAKO_WORK_ROOT must be on tmpfs when AONOHAKO_REQUIRE_WORK_ROOT_TMPFS=true; got %s", mount.FSType)
			}
			if requiresAuthoritativeWorkRoot && mount.MountPoint != mount.ResolvedRoot {
				return Config{}, fmt.Errorf("AONOHAKO_WORK_ROOT must be the dedicated tmpfs mount point for embedded helper execution; root=%s mount=%s", mount.ResolvedRoot, mount.MountPoint)
			}
		}
		if workRootMaxBytes > 0 || workRootMaxFiles > 0 {
			var fs syscall.Statfs_t
			if err := syscall.Statfs(workRoot, &fs); err != nil {
				return Config{}, fmt.Errorf("AONOHAKO_WORK_ROOT statfs validation failed: %w", err)
			}
			if workRootMaxBytes > 0 {
				if fs.Bsize <= 0 {
					return Config{}, fmt.Errorf("AONOHAKO_WORK_ROOT_MAX_BYTES validation failed: invalid filesystem block size %d", fs.Bsize)
				}
				totalBytes := fs.Blocks * uint64(fs.Bsize)
				if totalBytes > uint64(workRootMaxBytes) {
					return Config{}, fmt.Errorf("AONOHAKO_WORK_ROOT filesystem size %d exceeds AONOHAKO_WORK_ROOT_MAX_BYTES=%d", totalBytes, workRootMaxBytes)
				}
			}
			if workRootMaxFiles > 0 {
				if fs.Files == 0 {
					return Config{}, fmt.Errorf("AONOHAKO_WORK_ROOT_MAX_FILES validation failed: filesystem inode count is unavailable")
				}
				if fs.Files > uint64(workRootMaxFiles) {
					return Config{}, fmt.Errorf("AONOHAKO_WORK_ROOT filesystem inode count %d exceeds AONOHAKO_WORK_ROOT_MAX_FILES=%d", fs.Files, workRootMaxFiles)
				}
			}
		}
	}
	if err := validateCommunicationIdentityPolicy(runtimePlatform, execution.Cgroup.ParentDir, communicationEnabled, security.ValidateCommunicationIdentityReservation); err != nil {
		return Config{}, err
	}
	return Config{
		Port:                                 port,
		MaxActiveRuns:                        maxActive,
		ClockProbeDir:                        probeDir,
		MaxPendingQueue:                      maxPending,
		MaxActiveStreams:                     maxActiveStreams,
		MaxActiveUploads:                     maxActiveUploads,
		MaxPrincipalUploads:                  maxPrincipalUploads,
		MaxRetainedRequestBytes:              int64(maxRetainedRequestBytes),
		PlatformBodyHashConcurrency:          platformBodyHashConcurrency,
		MaxPrincipalStreams:                  maxPrincipalStreams,
		MaxPrincipalRequestsPerMinute:        maxPrincipalRequestsPerMinute,
		HeartbeatInterval:                    time.Duration(heartbeatSec) * time.Second,
		BodyReadTimeout:                      time.Duration(bodyReadTimeoutSec) * time.Second,
		CommunicationEnabled:                 communicationEnabled,
		CompetitiveRuntimeFingerprint:        competitiveRuntimeFingerprint,
		CommunicationMaxParticipants:         communicationMaxParticipants,
		CommunicationMemoryBudgetMB:          communicationMemoryBudgetMB,
		CommunicationCPUCount:                communicationCPUCount,
		CommunicationWallBudgetMs:            communicationWallBudgetMs,
		AllowRequestNetwork:                  allowRequestNetwork,
		NetworkEgressIsolated:                networkEgressIsolated,
		AllowRequestRuntimeProfile:           allowRequestRuntimeProfile,
		DefaultGoModuleMode:                  defaultGoModuleMode,
		AllowRequestGoInstalledModules:       allowRequestGoInstalledModules,
		ProblemGoModuleModes:                 problemGoModuleModes,
		DefaultPythonLibraryMode:             defaultPythonLibraryMode,
		AllowRequestPythonInstalledLibraries: allowRequestPythonLibraries,
		ProblemPythonLibraryModes:            problemPythonLibraryModes,
		DefaultRustCrateMode:                 defaultRustCrateMode,
		AllowRequestRustInstalledCrates:      allowRequestRustInstalledCrates,
		ProblemRustCrateModes:                problemRustCrateModes,
		RequireWorkRootTmpfs:                 requireWorkRootTmpfs,
		WorkRootMaxBytes:                     workRootMaxBytes,
		WorkRootMaxFiles:                     workRootMaxFiles,
		TrustedRunnerIngress:                 trustedRunnerIngress,
		TrustedPlatformHeaders:               trustedPlatformHeaders,
		TrustedPlatformHeaderCIDRs:           trustedPlatformHeaderCIDRs,
		Execution:                            execution,
		InboundAuth:                          inboundAuth,
	}, nil
}

func defaultUploadLimit(opts platform.RuntimeOptions, productionDefault int) int {
	if opts.DeploymentTarget == platform.DeploymentTargetDev {
		return 0
	}
	return productionDefault
}

func defaultMaxActiveRuns(opts platform.RuntimeOptions) int {
	if opts.ExecutionTransport == platform.ExecutionTransportEmbedded && opts.SandboxBackend == platform.SandboxBackendHelper {
		return 1
	}
	if opts.DeploymentTarget == platform.DeploymentTargetCloudRun {
		return 1
	}
	cpu := runtime.NumCPU()
	if cpu <= 1 {
		return 1
	}
	v := cpu - 2
	if v < 1 {
		return 1
	}
	return v
}

func validateAuthoritativeWorkRootPolicy(required, requireTmpfs, cloudRunCommunication bool, maxBytes, maxFiles int) error {
	if !required {
		return nil
	}
	if !requireTmpfs {
		return fmt.Errorf("embedded helper execution outside dev requires AONOHAKO_REQUIRE_WORK_ROOT_TMPFS=true")
	}
	if maxBytes <= 0 || maxBytes > maxAuthoritativeWorkRootBytes {
		return fmt.Errorf("embedded helper execution outside dev requires AONOHAKO_WORK_ROOT_MAX_BYTES between 1 and %d", maxAuthoritativeWorkRootBytes)
	}
	maxAllowedFiles := maxAuthoritativeWorkRootFiles
	if cloudRunCommunication {
		maxAllowedFiles = maxCloudRunCommunicationWorkRootFiles
	}
	if maxFiles <= 0 || maxFiles > maxAllowedFiles {
		return fmt.Errorf("embedded helper execution outside dev requires AONOHAKO_WORK_ROOT_MAX_FILES between 1 and %d", maxAllowedFiles)
	}
	return nil
}

func validateSelfHostedCgroupPolicy(required bool, parentDir string) error {
	if required && strings.TrimSpace(parentDir) == "" {
		return fmt.Errorf("selfhosted embedded helper execution requires AONOHAKO_CGROUP_PARENT")
	}
	return nil
}

func validateCommunicationIdentityPolicy(opts platform.RuntimeOptions, cgroupParent string, cloudRunEnabled bool, validate func() error) error {
	if !platform.SupportsCommunicationV1(opts, cgroupParent, cloudRunEnabled) {
		return nil
	}
	if err := validate(); err != nil {
		return fmt.Errorf("communication sandbox identity reservation validation failed: %w", err)
	}
	return nil
}

func validateCommunicationMemoryBudget(opts platform.RuntimeOptions, cloudRunEnabled bool, budgetMB int) error {
	if opts.DeploymentTarget == platform.DeploymentTargetCloudRun && cloudRunEnabled && budgetMB <= 0 {
		return fmt.Errorf("Cloud Run communication requires a positive AONOHAKO_COMMUNICATION_MEMORY_BUDGET_MB")
	}
	return nil
}

func validateCommunicationCPUCount(opts platform.RuntimeOptions, cloudRunEnabled bool, configured, observed int) error {
	if opts.DeploymentTarget != platform.DeploymentTargetCloudRun || !cloudRunEnabled {
		return nil
	}
	if configured <= 0 {
		return fmt.Errorf("Cloud Run communication requires a positive AONOHAKO_COMMUNICATION_CPU_COUNT")
	}
	if observed != configured {
		return fmt.Errorf("Cloud Run communication requires GOMAXPROCS=%d to match AONOHAKO_COMMUNICATION_CPU_COUNT; observed %d", configured, observed)
	}
	return nil
}

func validateCommunicationWallBudget(opts platform.RuntimeOptions, cloudRunEnabled bool, budgetMs int) error {
	if opts.DeploymentTarget == platform.DeploymentTargetCloudRun && cloudRunEnabled && budgetMs <= 0 {
		return fmt.Errorf("Cloud Run communication requires a positive AONOHAKO_COMMUNICATION_WALL_BUDGET_MS")
	}
	return nil
}

type workRootMount struct {
	ResolvedRoot string
	MountPoint   string
	FSType       string
}

func workRootMountAt(workRoot, mountInfoPath string) (workRootMount, error) {
	workRoot, err := filepath.Abs(workRoot)
	if err != nil {
		return workRootMount{}, fmt.Errorf("resolve work root: %w", err)
	}
	workRoot, err = filepath.EvalSymlinks(workRoot)
	if err != nil {
		return workRootMount{}, fmt.Errorf("resolve work root symlinks: %w", err)
	}
	mountInfo, err := os.ReadFile(mountInfoPath)
	if err != nil {
		return workRootMount{}, fmt.Errorf("read mountinfo: %w", err)
	}
	bestMountLen := -1
	bestMountPoint := ""
	bestFSType := ""
	scanner := bufio.NewScanner(strings.NewReader(string(mountInfo)))
	for scanner.Scan() {
		fields := strings.Fields(scanner.Text())
		separator := -1
		for i, field := range fields {
			if field == "-" {
				separator = i
				break
			}
		}
		if separator < 0 || separator+1 >= len(fields) || len(fields) <= 4 {
			continue
		}
		mountPoint := unescapeMountInfoField(fields[4])
		if mountPoint == "" {
			continue
		}
		if workRoot != mountPoint && !strings.HasPrefix(workRoot, strings.TrimRight(mountPoint, "/")+"/") {
			continue
		}
		if len(mountPoint) > bestMountLen {
			bestMountLen = len(mountPoint)
			bestMountPoint = mountPoint
			bestFSType = fields[separator+1]
		}
	}
	if err := scanner.Err(); err != nil {
		return workRootMount{}, fmt.Errorf("scan mountinfo: %w", err)
	}
	if bestFSType == "" {
		return workRootMount{}, fmt.Errorf("no mountinfo entry covers %s", workRoot)
	}
	return workRootMount{ResolvedRoot: workRoot, MountPoint: bestMountPoint, FSType: bestFSType}, nil
}

func workRootFilesystemAt(workRoot, mountInfoPath string) (string, error) {
	mount, err := workRootMountAt(workRoot, mountInfoPath)
	if err != nil {
		return "", err
	}
	return mount.FSType, nil
}

func unescapeMountInfoField(path string) string {
	replacer := strings.NewReplacer(`\040`, " ", `\011`, "\t", `\012`, "\n", `\134`, `\`)
	return replacer.Replace(path)
}

func defaultPlatformBodyHashConcurrency(maxActiveStreams, maxActiveRuns int) int {
	if maxActiveStreams > 0 {
		return min(defaultPlatformBodyHashSlots, maxActiveStreams)
	}
	if maxActiveRuns > 0 {
		return min(defaultPlatformBodyHashSlots, maxActiveRuns)
	}
	return defaultPlatformBodyHashSlots
}

func defaultMaxPrincipalStreams(opts platform.RuntimeOptions) int {
	if opts.DeploymentTarget == platform.DeploymentTargetDev {
		return 0
	}
	return 16
}

func defaultMaxPrincipalRequestsPerMinute(opts platform.RuntimeOptions) int {
	if opts.DeploymentTarget == platform.DeploymentTargetDev {
		return 0
	}
	return 60
}

func defaultAllowRequestNetwork(opts platform.RuntimeOptions) bool {
	return opts.DeploymentTarget == platform.DeploymentTargetDev
}

func validateNetworkEgressPolicy(opts platform.RuntimeOptions, allowRequestNetwork, egressIsolated bool) error {
	if !allowRequestNetwork || opts.DeploymentTarget == platform.DeploymentTargetDev {
		return nil
	}
	if opts.DeploymentTarget == platform.DeploymentTargetCloudRun &&
		opts.ExecutionTransport == platform.ExecutionTransportEmbedded &&
		opts.SandboxBackend == platform.SandboxBackendHelper {
		return fmt.Errorf("cloudrun embedded helper execution does not support AONOHAKO_ALLOW_REQUEST_NETWORK=true")
	}
	if !egressIsolated {
		return fmt.Errorf("AONOHAKO_ALLOW_REQUEST_NETWORK=true outside dev requires AONOHAKO_NETWORK_EGRESS_ISOLATED=true")
	}
	return nil
}

func defaultAllowRequestRuntimeProfile(opts platform.RuntimeOptions) bool {
	return opts.DeploymentTarget == platform.DeploymentTargetDev
}

func defaultAllowRequestGoInstalledModules(opts platform.RuntimeOptions) bool {
	return opts.DeploymentTarget == platform.DeploymentTargetDev
}

func defaultAllowRequestPythonLibraries(opts platform.RuntimeOptions) bool {
	return opts.DeploymentTarget == platform.DeploymentTargetDev
}

func defaultAllowRequestRustCrates(opts platform.RuntimeOptions) bool {
	return opts.DeploymentTarget == platform.DeploymentTargetDev
}

func defaultTrustedRunnerIngress(opts platform.RuntimeOptions) bool {
	return opts.DeploymentTarget == platform.DeploymentTargetDev || opts.ExecutionTransport == platform.ExecutionTransportRemote
}

func defaultTrustedPlatformHeaders(opts platform.RuntimeOptions) bool {
	return opts.DeploymentTarget == platform.DeploymentTargetDev
}

func defaultRemoteStrictProtocol(opts platform.RuntimeOptions) bool {
	return opts.DeploymentTarget != platform.DeploymentTargetDev
}

func loadCPUNormalization() (CPUNormalizationConfig, error) {
	// CPU normalization is experimental and must be explicitly enabled.
	enabled, err := parseBoolEnv("AONOHAKO_CPU_NORMALIZATION", os.Getenv("AONOHAKO_CPU_NORMALIZATION"), false)
	if err != nil {
		return CPUNormalizationConfig{}, err
	}
	shortCaseSampling, err := parseBoolEnv("AONOHAKO_CPU_SHORT_CASE_SAMPLING", os.Getenv("AONOHAKO_CPU_SHORT_CASE_SAMPLING"), enabled)
	if err != nil {
		return CPUNormalizationConfig{}, err
	}
	referenceMs, err := parseBoundedIntEnv(
		"AONOHAKO_CPU_NORMALIZATION_REFERENCE_MS",
		os.Getenv("AONOHAKO_CPU_NORMALIZATION_REFERENCE_MS"),
		int(timing.DefaultCPUReferenceTimeNs/uint64(time.Millisecond)),
		int(timing.MinimumCPUCalibrationTimeNs/uint64(time.Millisecond)),
		int(timing.MaximumCPUCalibrationTimeNs/uint64(time.Millisecond)),
	)
	if err != nil {
		return CPUNormalizationConfig{}, err
	}
	return CPUNormalizationConfig{
		Enabled:           enabled,
		ReferenceTimeNs:   uint64(referenceMs) * uint64(time.Millisecond),
		ShortCaseSampling: shortCaseSampling,
	}, nil
}

func supportsCPUNormalization(opts platform.RuntimeOptions) bool {
	return opts.DeploymentTarget == platform.DeploymentTargetCloudRun &&
		opts.ExecutionTransport == platform.ExecutionTransportEmbedded &&
		opts.SandboxBackend == platform.SandboxBackendHelper
}

func DefaultRuntimeTuningConfig() RuntimeTuningConfig {
	return RuntimeTuningConfig{
		JVMHeapPercent:             defaultJVMHeapPercent,
		JavaStackSizeKB:            defaultJavaStackSizeKB,
		GoMemoryReserveMB:          defaultGoMemoryReserveMB,
		GoGOGC:                     defaultGoGOGC,
		ErlangSchedulers:           defaultErlangSchedulers,
		ErlangAsyncThreads:         defaultErlangAsyncThreads,
		DotnetGCHeapPercent:        defaultDotnetGCHeapPercent,
		KotlinNativeCompilerHeapMB: defaultKotlinNativeCompilerHeapMB,
		DenoOldSpacePercent:        defaultDenoOldSpacePercent,
		NodeOldSpacePercent:        defaultNodeOldSpacePercent,
		NodeMaxSemiSpaceMB:         defaultNodeMaxSemiSpaceMB,
		NodeStackSizeKB:            defaultNodeStackSizeKB,
		WasmtimeMemoryGuardBytes:   defaultWasmtimeMemoryGuardBytes,
		WasmtimeMaxWasmStackBytes:  defaultWasmtimeMaxWasmStackBytes,
	}
}

func (c RuntimeTuningConfig) WithSafeDefaults() RuntimeTuningConfig {
	defaults := DefaultRuntimeTuningConfig()
	c.JVMHeapPercent = clampWithDefault(c.JVMHeapPercent, defaults.JVMHeapPercent, minJVMHeapPercent, maxJVMHeapPercent)
	c.JavaStackSizeKB = clampWithDefault(c.JavaStackSizeKB, defaults.JavaStackSizeKB, minJavaStackSizeKB, maxJavaStackSizeKB)
	if c.GoMemoryReserveMB != 0 || !c.goMemoryReserveExplicitZero {
		c.GoMemoryReserveMB = clampWithDefault(c.GoMemoryReserveMB, defaults.GoMemoryReserveMB, minGoMemoryReserveMB, maxGoMemoryReserveMB)
	}
	c.GoGOGC = clampWithDefault(c.GoGOGC, defaults.GoGOGC, minGoGOGC, maxGoGOGC)
	c.ErlangSchedulers = clampWithDefault(c.ErlangSchedulers, defaults.ErlangSchedulers, minErlangSchedulers, maxErlangSchedulers)
	if c.ErlangAsyncThreads != 0 || !c.erlangAsyncThreadsExplicitZero {
		c.ErlangAsyncThreads = clampWithDefault(c.ErlangAsyncThreads, defaults.ErlangAsyncThreads, minErlangAsyncThreads, maxErlangAsyncThreads)
	}
	c.DotnetGCHeapPercent = clampWithDefault(c.DotnetGCHeapPercent, defaults.DotnetGCHeapPercent, minDotnetGCHeapPercent, maxDotnetGCHeapPercent)
	c.KotlinNativeCompilerHeapMB = clampWithDefault(c.KotlinNativeCompilerHeapMB, defaults.KotlinNativeCompilerHeapMB, minKotlinNativeCompilerHeapMB, maxKotlinNativeCompilerHeapMB)
	c.DenoOldSpacePercent = clampWithDefault(c.DenoOldSpacePercent, defaults.DenoOldSpacePercent, minDenoOldSpacePercent, maxDenoOldSpacePercent)
	c.NodeOldSpacePercent = clampWithDefault(c.NodeOldSpacePercent, defaults.NodeOldSpacePercent, minNodeOldSpacePercent, maxNodeOldSpacePercent)
	c.NodeMaxSemiSpaceMB = clampWithDefault(c.NodeMaxSemiSpaceMB, defaults.NodeMaxSemiSpaceMB, minNodeMaxSemiSpaceMB, maxNodeMaxSemiSpaceMB)
	c.NodeStackSizeKB = clampWithDefault(c.NodeStackSizeKB, defaults.NodeStackSizeKB, minNodeStackSizeKB, maxNodeStackSizeKB)
	c.WasmtimeMemoryGuardBytes = clampWithDefault(c.WasmtimeMemoryGuardBytes, defaults.WasmtimeMemoryGuardBytes, minWasmtimeMemoryGuardBytes, maxWasmtimeMemoryGuardBytes)
	c.WasmtimeMaxWasmStackBytes = clampWithDefault(c.WasmtimeMaxWasmStackBytes, defaults.WasmtimeMaxWasmStackBytes, minWasmtimeMaxWasmStackBytes, maxWasmtimeMaxWasmStackBytes)
	return c
}

func clampWithDefault(value, fallback, minValue, maxValue int) int {
	if value == 0 {
		value = fallback
	}
	if value < minValue {
		return minValue
	}
	if value > maxValue {
		return maxValue
	}
	return value
}

func DenoOldSpaceMB(memoryMB int, tuning RuntimeTuningConfig) int {
	tuning = tuning.WithSafeDefaults()
	limitMB := memoryMB
	if limitMB < 64 {
		limitMB = 64
	}
	oldSpaceMB := (limitMB * tuning.DenoOldSpacePercent) / 100
	if oldSpaceMB < 32 {
		oldSpaceMB = 32
	}
	return oldSpaceMB
}

func getenv(key, fallback string) string {
	if v := os.Getenv(key); v != "" {
		return v
	}
	return fallback
}

func parsePositiveIntEnv(key, raw string, fallback int) (int, error) {
	if raw == "" {
		return fallback, nil
	}
	v, err := strconv.Atoi(raw)
	if err != nil || v <= 0 {
		return 0, fmt.Errorf("%s must be a positive integer", key)
	}
	return v, nil
}

func parseNonNegativeIntEnv(key, raw string, fallback int) (int, error) {
	if raw == "" {
		return fallback, nil
	}
	v, err := strconv.Atoi(raw)
	if err != nil || v < 0 {
		return 0, fmt.Errorf("%s must be a non-negative integer", key)
	}
	return v, nil
}

func parseBoundedIntEnv(key, raw string, fallback, minValue, maxValue int) (int, error) {
	if raw == "" {
		return fallback, nil
	}
	v, err := strconv.Atoi(raw)
	if err != nil || v < minValue || v > maxValue {
		return 0, fmt.Errorf("%s must be an integer between %d and %d", key, minValue, maxValue)
	}
	return v, nil
}

func parseBoolEnv(key, raw string, fallback bool) (bool, error) {
	value := strings.TrimSpace(strings.ToLower(raw))
	if value == "" {
		return fallback, nil
	}
	switch value {
	case "1", "true", "yes", "on":
		return true, nil
	case "0", "false", "no", "off":
		return false, nil
	default:
		return false, fmt.Errorf("%s must be a boolean", key)
	}
}

func parseRemoteAuth(raw string) RemoteAuthMode {
	switch strings.TrimSpace(strings.ToLower(raw)) {
	case "", string(RemoteAuthNone):
		return RemoteAuthNone
	case string(RemoteAuthBearer):
		return RemoteAuthBearer
	case string(RemoteAuthCloudRunIDToken):
		return RemoteAuthCloudRunIDToken
	default:
		return RemoteAuthMode(strings.TrimSpace(strings.ToLower(raw)))
	}
}

func parseInboundAuth(raw string, opts platform.RuntimeOptions) InboundAuthMode {
	switch strings.TrimSpace(strings.ToLower(raw)) {
	case "":
		if opts.DeploymentTarget == platform.DeploymentTargetDev {
			return InboundAuthNone
		}
		return InboundAuthBearer
	case string(InboundAuthNone):
		return InboundAuthNone
	case string(InboundAuthBearer):
		return InboundAuthBearer
	case string(InboundAuthPlatform):
		return InboundAuthPlatform
	default:
		return InboundAuthMode(strings.TrimSpace(strings.ToLower(raw)))
	}
}
