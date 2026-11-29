package durante

import (
	"encoding/json"
	"fmt"
	"strings"
	"unicode/utf8"

	"aonohako/internal/runtimeidentity"
	"aonohako/internal/runtimepolicy"
)

const (
	maxJudgeCasesBytes = 64 << 10
	maxJudgeCases      = 256
)

type judgeCaseKey struct {
	problemID, language, stdinSHA256 string
	timeMS, wallTimeMS, memoryMB     int
}

// JudgeCases binds each registered case and deadline to exactly one model.
// It is immutable after parsing and can be shared across executor snapshots.
type JudgeCases struct {
	schema   int
	bindings map[judgeCaseKey]judgeCasePolicy
}

type judgeCasePolicy struct {
	binding             string
	confirmCompletedCPU bool
}

func ParseJudgeCases(raw string) (*JudgeCases, error) {
	if len(raw) > maxJudgeCasesBytes || !utf8.ValidString(raw) {
		return nil, fmt.Errorf("invalid judge cases encoding or size (maximum %d bytes)", maxJudgeCasesBytes)
	}
	var schema int
	var cases []json.RawMessage
	if err := decodeTimeModelFields([]byte(raw), "judge cases", map[string]any{"schema": &schema, "cases": &cases}); err != nil {
		return nil, err
	}
	if schema != 1 && schema != 2 {
		return nil, fmt.Errorf("judge cases requires schema 1 or 2")
	}
	if len(cases) > maxJudgeCases || (schema == 1 && len(cases) == 0) {
		return nil, fmt.Errorf("judge cases allows up to %d cases and schema 1 requires a nonempty list", maxJudgeCases)
	}
	registry := &JudgeCases{schema: schema, bindings: make(map[judgeCaseKey]judgeCasePolicy, len(cases))}
	for i, entry := range cases {
		var key judgeCaseKey
		var policy judgeCasePolicy
		fields := map[string]any{
			"problem_id": &key.problemID, "source_language": &key.language, "stdin_sha256": &key.stdinSHA256,
			"time_ms": &key.timeMS, "model_binding": &policy.binding,
		}
		if schema == 2 {
			fields["wall_time_ms"], fields["memory_mb"] = &key.wallTimeMS, &key.memoryMB
			fields["confirm_completed_cpu"] = &policy.confirmCompletedCPU
		}
		if err := decodeTimeModelFields(entry, "judge case", fields, "confirm_completed_cpu"); err != nil {
			return nil, fmt.Errorf("case %d: %w", i, err)
		}
		if key.problemID == "" || runtimepolicy.ValidateProblemID(key.problemID) != nil {
			return nil, fmt.Errorf("case %d requires a valid nonempty problem_id", i)
		}
		if key.language != "CPP20" || key.timeMS <= 0 {
			return nil, fmt.Errorf("case %d requires source_language CPP20 and positive time_ms", i)
		}
		if schema == 2 && (key.wallTimeMS < 0 || key.wallTimeMS > MaxResourceTimeMs || key.memoryMB <= 0 || key.memoryMB > MaxResourceMemoryMB) {
			return nil, fmt.Errorf("case %d requires wall_time_ms in 0..%d and memory_mb in 1..%d", i, MaxResourceTimeMs, MaxResourceMemoryMB)
		}
		if !runtimeidentity.ValidImageDigest("sha256:" + key.stdinSHA256) {
			return nil, fmt.Errorf("case %d requires lowercase hex stdin_sha256", i)
		}
		digest, ok := strings.CutPrefix(policy.binding, "work-clock-v1:")
		if !ok || !runtimeidentity.ValidImageDigest(digest) {
			return nil, fmt.Errorf("case %d requires a work-clock-v1:sha256 model_binding", i)
		}
		if _, exists := registry.bindings[key]; exists {
			return nil, fmt.Errorf("duplicate judge case at index %d", i)
		}
		registry.bindings[key] = policy
	}
	return registry, nil
}

// BindsNominalLimits reports whether a registry binds all three request limits
// replaced by the raw measurement envelope. Automatic routing requires this.
func (r *JudgeCases) BindsNominalLimits() bool { return r != nil && r.schema == 2 }

// Allows requires the same operator model used to qualify the exact input.
// Schema 1 retains its original explicit-judge lookup by CPU deadline.
func (r *JudgeCases) Allows(problemID, sourceLanguage, stdinSHA256 string, timeMS, wallTimeMS, memoryMB int, modelBinding string) bool {
	_, ok := r.Match(problemID, sourceLanguage, stdinSHA256, timeMS, wallTimeMS, memoryMB, modelBinding)
	return ok
}

// Match returns the completion policy only for an exact case and effective model.
func (r *JudgeCases) Match(problemID, sourceLanguage, stdinSHA256 string, timeMS, wallTimeMS, memoryMB int, modelBinding string) (confirmCompletedCPU, matched bool) {
	if r == nil {
		return false, false
	}
	if !r.BindsNominalLimits() {
		wallTimeMS, memoryMB = 0, 0
	}
	policy, ok := r.bindings[judgeCaseKey{problemID, sourceLanguage, stdinSHA256, timeMS, wallTimeMS, memoryMB}]
	if !ok || policy.binding != modelBinding {
		return false, false
	}
	return policy.confirmCompletedCPU, true
}

func (r *JudgeCases) RequiresCPUConfirmation() bool {
	if r != nil {
		for _, policy := range r.bindings {
			if policy.confirmCompletedCPU {
				return true
			}
		}
	}
	return false
}

// ValidateJudgeCases checks the scope against the deployment's resolved live
// clocks, including its image, CPU profile and effective runtime options.
func (c Config) ValidateJudgeCases() error {
	if c.JudgeCases == nil {
		return nil
	}
	if !c.Judge.JudgesFamily("cpp") || c.Judge.Integrity != JudgeIntegrityOff || c.TimeModels == nil || c.TimeModels.Schema != 2 || c.ResourcePolicy == nil {
		return fmt.Errorf("judge cases requires a cpp judge in on or shadow mode, integrity off, schema 2 time models and a resource policy")
	}
	limits := c.ResourcePolicy.MaxLimits
	liveBindings := make(map[string]bool)
	for _, profile := range c.TimeModels.Profiles {
		if profile.SourceLanguage != "CPP20" || profile.RuntimeOptions == nil || profile.RuntimeOptions.MemoryMB > limits.MemoryMB {
			continue
		}
		policy, _, err := c.TimePolicyForOptions("CPP20", *profile.RuntimeOptions)
		if err == nil && (policy.Formula() == TimeMethod || policy.Formula() == TimeMethodREPBreakdown) {
			liveBindings[(WorkClockRequest{TimePolicy: &policy}).ModelBinding()] = true
		}
	}
	for key, policy := range c.JudgeCases.bindings {
		if !liveBindings[policy.binding] {
			return fmt.Errorf("judge case for %q at %d ms has no matching live CPP20 model_binding in this deployment", key.problemID, key.timeMS)
		}
		if key.memoryMB > limits.MemoryMB || key.wallTimeMS > limits.WallTimeMs {
			return fmt.Errorf("judge case for %q exceeds the raw memory or wall limit", key.problemID)
		}
		if key.timeMS >= limits.CPUTimeMs || key.timeMS >= limits.WallTimeMs {
			return fmt.Errorf("judge case for %q at %d ms requires larger raw CPU and wall limits", key.problemID, key.timeMS)
		}
	}
	return nil
}
