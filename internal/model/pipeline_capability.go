package model

const (
	PipelineInteractiveObservationHeader = "X-Aonohako-Pipeline-Interactive-Observation"
	PipelineV1WorkerPath                 = "/internal/capabilities/pipeline-v1"
	PipelineV1WorkerProtocol             = "aonohako-pipeline-worker-v1"
	PipelineV1WorkerHeader               = "X-Aonohako-Pipeline-Worker"
	PipelineObservationBudgetHeader      = "X-Aonohako-Pipeline-Observation-Budget-Ms"
	LegacyObservationBudgetHeader        = "X-Aonohako-Legacy-Observation-Budget-Ms"
	InteractiveObservationBudgetHeader   = "X-Aonohako-Interactive-Observation-Budget-Ms"
)

type PipelineV1Capability struct {
	ParticipantTotalLimits bool             `json:"participant_total_limits,omitempty"`
	FinalActualSources     []string         `json:"final_actual_sources,omitempty"`
	Versions               []int            `json:"versions"`
	MaxSteps               int              `json:"max_steps"`
	Executors              []string         `json:"executors"`
	ArtifactSources        []string         `json:"artifact_sources"`
	ArtifactSourceMaxBytes map[string]int64 `json:"artifact_source_max_bytes"`
	FinalJudges            []string         `json:"final_judges"`
}

type PipelineV1WorkerCapability struct {
	Protocol string                `json:"protocol"`
	Pipeline *PipelineV1Capability `json:"pipeline"`
}
