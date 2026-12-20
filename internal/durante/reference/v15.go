// Offline CPU simulation for one ordinary worker report. This package is
// deliberately separate from the worker's time policies and live work clock.
package reference

import (
	"bytes"
	"crypto/sha256"
	_ "embed"
	"encoding/json"
	"fmt"
	"math/big"
	"slices"
	"sync"

	"aonohako/internal/durante"
)

// The unchanged experiments/locality/model.json from Durante. Its historical
// training identity is independent of the installations accepted for replay.
//
//go:embed v15_model.json
var v15ModelJSON []byte

const v15ModelSHA = "a30d8beb9a8f1341ca3ba2a0b3a1e78fe8206c399dad13b79e717fdb246206bd"

type v15Model struct {
	Engine struct {
		Launcher string `json:"drrun"`
		Core     string `json:"core"`
	} `json:"engine"`
	Training struct {
		Factor   uint64            `json:"p95_error_factor_x1000"`
		Maxima   map[string]uint64 `json:"maxima"`
		WalkOnly []string          `json:"walk_only"`
	} `json:"training"`
	Ticks     uint64            `json:"ticks_per_ns"`
	Prices    map[string]uint64 `json:"prices"`
	REPPrices map[string]uint64 `json:"rep_prices"`
}

var frozenV15 = sync.OnceValues(func() (*v15Model, error) {
	// Match default_model.fingerprint. Sort object keys and preserve integer
	// strings, including training metadata that does not enter the formula.
	var data map[string]any
	decoder := json.NewDecoder(bytes.NewReader(v15ModelJSON))
	decoder.UseNumber()
	if err := decoder.Decode(&data); err != nil {
		return nil, err
	}
	canonical, err := json.Marshal(data)
	if err != nil || fmt.Sprintf("%x", sha256.Sum256(canonical)) != v15ModelSHA {
		return nil, fmt.Errorf("unexpected Durante v15 model")
	}
	var m v15Model
	if err := json.Unmarshal(v15ModelJSON, &m); err != nil {
		return nil, err
	}
	return &m, nil
})

// V15Estimate describes the frozen Milan model's diagnostic prediction.
// The development error band is descriptive and carries no coverage guarantee.
type V15Estimate struct {
	Authority              string `json:"authority"`
	TrustedVerdictEligible bool   `json:"trusted_verdict_eligible"`
	ReferenceCPUPlatform   string `json:"reference_cpu_platform"`
	ModelSHA256            string `json:"model_sha256"`
	EstimatedCPUNS         uint64 `json:"estimated_cpu_ns"`
	EstimatedCPUMSCeil     uint64 `json:"estimated_cpu_ms_ceil"`
	// The development band and support diagnostics describe the original
	// Milan estimate only. The worker projection has its own comparison.
	WorkerProjection struct {
		EstimatedCPUNS     uint64 `json:"estimated_cpu_ns"`
		EstimatedCPUMSCeil uint64 `json:"estimated_cpu_ms_ceil"`
		SimulatedOverLimit *bool  `json:"simulated_over_limit,omitempty"`
	} `json:"worker_projection"`
	DevelopmentP95BandNS struct {
		Low  uint64 `json:"low"`
		High uint64 `json:"high"`
	} `json:"development_p95_band_ns"`
	InstallationMatched         bool `json:"installation_matched"`
	REPLocalityAvailable        bool `json:"rep_locality_available"`
	REPEntriesWithoutSetupPrice struct {
		MOVS uint64 `json:"movs_entries"`
		STOS uint64 `json:"stos_entries"`
	} `json:"rep_entries_without_setup_price"`
	PricedFromREPPrior            []string `json:"priced_from_rep_prior"`
	OutsideTrainingSupport        []string `json:"outside_training_support"`
	PricedFromControlsOnly        []string `json:"priced_from_controls_only"`
	LimitMS                       uint64   `json:"limit_ms,omitempty"`
	SimulatedOverLimit            *bool    `json:"simulated_over_limit,omitempty"`
	DevelopmentBandStraddlesLimit *bool    `json:"development_band_straddles_limit,omitempty"`
}

// SimulateV15 reads exactly the work_measurement object from a completed
// default v15 or v15r1 C++ or native run. A zero limit omits the deadline comparison.
// No output or native CPU evidence is consumed, so it never returns a verdict.
func SimulateV15(report []byte, limitMS uint64) (V15Estimate, error) {
	return new(V15Decoder).Simulate(report, limitMS)
}

// V15Decoder handles a stream of reports. Its zero value is ready for use.
// Each stream reuses recently decoded objects on an exact byte match.
// Cross-field checks run on every report.
// Use a separate decoder for each stream.
type V15Decoder struct {
	order        []string
	installation repeatedObject[durante.InstallationIdentity]
	contract     repeatedObject[durante.MeasurementContract]
	locality     repeatedCounters[durante.Locality]
	repBreakdown repeatedCounters[durante.REPBreakdown]
	repLocality  repeatedCounters[durante.REPLocality]
}

type repeatedObject[T any] struct {
	raw   string
	value T
}

func (m *repeatedObject[T]) UnmarshalJSON(data []byte) error {
	if m.raw == string(data) {
		return nil
	}
	var next T
	if err := json.Unmarshal(data, &next); err != nil {
		return err
	}
	m.raw = string(data)
	m.value = next
	return nil
}

// Streams alternate between builds with a small set of locality and REP
// counters. Keep up to four distinct wire values for these numeric objects.
type repeatedCounters[T any] struct {
	value  T
	recent [4]repeatedObject[T]
	next   int
}

func (m *repeatedCounters[T]) UnmarshalJSON(data []byte) error {
	for i := range m.recent {
		if m.recent[i].raw == string(data) {
			m.value = m.recent[i].value
			return nil
		}
	}
	var value T
	if err := json.Unmarshal(data, &value); err != nil {
		return err
	}
	m.value = value
	// Whitespace can make an otherwise small object arbitrarily large.
	if len(data) <= 1024 {
		m.recent[m.next] = repeatedObject[T]{raw: string(data), value: value}
		m.next = (m.next + 1) % len(m.recent)
	}
	return nil
}

// Simulate uses the same checks and prices as SimulateV15.
func (d *V15Decoder) Simulate(report []byte, limitMS uint64) (V15Estimate, error) {
	m, err := frozenV15()
	if err != nil {
		return V15Estimate{}, err
	}
	var r durante.Report
	// Require canonical names even for fields encoding/json normally folds.
	// Nested counters use the worker's own decoders and consistency checks.
	if !durante.ValidJSONText(report) || d.fields(report, map[string]any{
		"schema": &r.Schema, "client_version": &r.ClientVersion, "scope": &r.Scope,
		"metric": &r.Metric, "authority": &r.Authority, "complete": &r.Complete,
		"quality": &r.Quality, "family": &r.Family, "engine_profile": &r.EngineProfile,
		"dispatch_profile": &r.DispatchProfile, "installation": &d.installation,
		"instructions": &r.Instructions, "locality": &d.locality, "activity": &r.Activity,
		"rep_bytes_enabled": &r.REPEnabled, "rep_bytes": &r.REPBytes, "rep_entries": &r.REPEntries,
		"unsupported_rep_entries": &r.UnsupportedREPEntries, "rep_breakdown": &d.repBreakdown,
		"rep_locality": &d.repLocality, "rep_telemetry_status": &r.REPTelemetryStatus,
		"processes": &r.Processes, "images": &r.Images, "signals_observed": &r.SignalsObserved,
		"target_libc_attested": &r.TargetLibcAttested, "integrity_verified": &r.IntegrityVerified,
		"measurement_contract": &d.contract,
	}) != nil {
		return V15Estimate{}, fmt.Errorf("expected one ordinary v15 work_measurement object")
	}
	r.Installation, r.MeasurementContract = &d.installation.value, &d.contract.value
	r.Locality, r.REPBreakdown, r.REPLocality = &d.locality.value, &d.repBreakdown.value, &d.repLocality.value
	if r.Schema != 1 || r.ClientVersion != 1 || r.Scope != durante.Scope || r.Metric != durante.Metric ||
		r.Authority != durante.Authority || !r.ValidDiagnosticContract() ||
		r.Family != "cpp" && r.Family != "native" || r.DispatchProfile != durante.DispatchDefault ||
		!r.Complete || r.Quality != "uninterrupted" || r.SignalsObserved != 0 ||
		r.Processes < 1 || r.Images < r.Processes {
		return V15Estimate{}, fmt.Errorf("incompatible ordinary measurement")
	}
	if !m.matchesInstallation(&r) {
		return V15Estimate{}, fmt.Errorf("incompatible v15 installation")
	}
	result, err := m.estimate(&r, limitMS)
	if err == nil {
		result.InstallationMatched = true
	}
	return result, err
}

func (m *v15Model) matchesInstallation(r *durante.Report) bool {
	// The worker binds the source and both runtime patches to the profile.
	// Both revisions use the original launcher. Keep their stamped client
	// builds paired with the release core that collected their measurements.
	i := r.Installation
	if !r.ValidShadowInstallationIdentity() || i.LauncherSHA256 != m.Engine.Launcher {
		return false
	}
	switch r.EngineProfile {
	case "dynamorio-11.3-durante-v15-vm32m":
		const client = "646c37af4b04f3a82091aa32be9c06f624bd7a615fa8d5330c7040d67672860f"
		const hostClient = "fe77bd9687eab6dbf24e17661c38fbc44ee9fb5c034c5d885a3d4efc0077b91e"
		return i.CoreSHA256 == m.Engine.Core && (i.ClientSHA256 == client || i.ClientSHA256 == hostClient)
	case "dynamorio-11.3-durante-v15r1-vm32m":
		const core = "ce086de134cab6a52a80bceb1271eee53f602f61d64b5671112a84a1790e56dc"
		const client = "8287dcfe51e017fc442cf0bfcccdd0020500d9c40557726ece1102cd72f90ecf"
		const hostClient = "48fafa69c4334a556915abe74ff5402af8a50da3bb2cb776993c3d40a5bb1417"
		return i.CoreSHA256 == core && (i.ClientSHA256 == client || i.ClientSHA256 == hostClient)
	default:
		return false
	}
}

// Each unmarked entry fits in one span. Positive coverage consumes at
// least one crossing entry and cannot cover a whole run that fits.
func v15Spans(size, entries, wide, stream uint64) bool {
	fits := func(covered, width uint64) bool {
		left := entries
		if covered > 0 {
			if left == 0 || covered == size && size <= width {
				return false
			}
			left--
		}
		return size == covered || (size-covered-1)/width < left
	}
	return fits(wide, 1<<20) && fits(stream, 16<<20)
}

// estimate validates and prices counters. Only the report decoder can
// attest to a match with the registered installation.
func (m *v15Model) estimate(r *durante.Report, limitMS uint64) (V15Estimate, error) {
	a, l, b, loc := r.Activity, r.Locality, r.REPBreakdown, r.REPLocality
	if a == nil || l == nil || b == nil || loc == nil || !r.ValidSampleCounters() || a.Version != 2 || a.Blocks > *r.Instructions ||
		l.SerialPairs > a.Blocks || l.ParallelPairs > a.Blocks-l.SerialPairs ||
		r.REPTelemetryStatus != durante.REPMovsStosOnly || *r.REPEntries > *r.Instructions ||
		!v15Spans(b.MOVSBytes, b.MOVSEntries, loc.MOVSWideBytes, loc.MOVSStreamBytes) ||
		!v15Spans(b.STOSBytes, b.STOSEntries, loc.STOSWideBytes, loc.STOSStreamBytes) {
		return V15Estimate{}, fmt.Errorf("inconsistent v15 counters")
	}
	result := V15Estimate{
		Authority: durante.Authority, ReferenceCPUPlatform: "GCE AMD Milan", ModelSHA256: v15ModelSHA,
		REPLocalityAvailable: true, LimitMS: limitMS,
		PricedFromREPPrior: []string{}, OutsideTrainingSupport: []string{}, PricedFromControlsOnly: []string{},
	}
	result.REPEntriesWithoutSetupPrice.MOVS = b.MOVSEntries
	result.REPEntriesWithoutSetupPrice.STOS = b.STOSEntries

	// Products, notably the region interactions, may exceed uint64 before
	// conversion to nanoseconds. Keep all intermediate quantities exact.
	var ticks, units, temp big.Int
	add := func(name string, quantity *big.Int) {
		price, main := m.Prices[name]
		if main {
			if !quantity.IsUint64() || quantity.Uint64() > m.Training.Maxima[name] {
				result.OutsideTrainingSupport = append(result.OutsideTrainingSupport, name)
			}
			if quantity.Sign() > 0 && slices.Contains(m.Training.WalkOnly, name) {
				result.PricedFromControlsOnly = append(result.PricedFromControlsOnly, name)
			}
		} else {
			price = m.REPPrices[name]
			if price > 0 && quantity.Sign() > 0 {
				result.PricedFromREPPrior = append(result.PricedFromREPPrior, name)
			}
		}
		temp.SetUint64(price)
		ticks.Add(&ticks, temp.Mul(&temp, quantity))
	}

	// Match the feature order in Durante's default_model.py for diagnostics.
	changes := a.Changes - *a.PeriodicChanges
	add("launch", units.SetUint64(1))
	add("instructions", units.SetUint64(*r.Instructions))
	add("movs_bytes", units.SetUint64(b.MOVSBytes))
	add("stos_bytes", units.SetUint64(b.STOSBytes))
	add("changes", units.SetUint64(changes))
	add("divides", units.SetUint64(a.Divides-*a.OverlappedDivides))
	add("excess_x4", units.SetUint64(a.ExcessX4))
	add("indirect", units.SetUint64(a.Indirect))
	// Only the linear charge includes write evictions. The worker verifies
	// that regions + write_evictions <= blocks before this addition.
	add("regions", units.SetUint64(a.Regions+*a.WriteEvictions))
	add("serial_pairs", units.SetUint64(l.SerialPairs))
	add("parallel_pairs", units.SetUint64(l.ParallelPairs))
	units.SetUint64(a.Regions)
	temp.Add(&units, big.NewInt(1024))
	units.Lsh(&units, 20)
	add("region_fill_x1024", units.Quo(&units, &temp))
	add("change_excess_min", units.SetUint64(min(changes, a.ExcessX4)))
	units.SetUint64(*a.LoadDelayX4)
	units.Lsh(&units, 5)
	add("pressure_x128", units.Add(&units, temp.SetUint64(a.PressureX128)))
	serial := l.SerialFar - *a.BoundedHops
	product := func(hops, span uint64) *big.Int {
		return units.Mul(units.SetUint64(hops), temp.SetUint64(min(a.Regions, span)))
	}
	add("serial_far_regions_256", product(serial, 256))
	add("parallel_far_regions_256", product(l.ParallelFar, 256))
	add("serial_far_regions_4096", product(serial, 4096))
	add("parallel_far_regions_4096", product(l.ParallelFar, 4096))
	add("movs_wide_bytes", units.SetUint64(loc.MOVSWideBytes))
	add("movs_stream_bytes", units.SetUint64(loc.MOVSStreamBytes))
	add("stos_wide_bytes", units.SetUint64(loc.STOSWideBytes))
	add("stos_stream_bytes", units.SetUint64(loc.STOSStreamBytes))

	// Round once after summing all charges. The band rounds outwards.
	ticks.Add(&ticks, temp.SetUint64(m.Ticks-1))
	ns := ticks.Quo(&ticks, temp.SetUint64(m.Ticks))
	factor := m.Training.Factor
	units.Mul(ns, temp.SetUint64(factor))
	units.Add(&units, big.NewInt(999))
	high := units.Quo(&units, big.NewInt(1000))
	if !ns.IsUint64() || !high.IsUint64() {
		return V15Estimate{}, fmt.Errorf("v15 prediction exceeds uint64 nanoseconds")
	}
	result.EstimatedCPUNS = ns.Uint64()
	result.DevelopmentP95BandNS.High = high.Uint64()
	units.Mul(ns, big.NewInt(1000))
	result.DevelopmentP95BandNS.Low = units.Quo(&units, temp.SetUint64(factor)).Uint64()

	workerNS, err := m.workerNS(result.EstimatedCPUNS, *r.Instructions, a)
	if err != nil {
		return V15Estimate{}, err
	}
	result.WorkerProjection.EstimatedCPUNS = workerNS

	// Compare in integer milliseconds so even a very large caller-provided
	// deadline cannot wrap. Equality fits the limit.
	ceilMS := func(n uint64) uint64 {
		return 1 + (n-1)/1_000_000 // Positive even for launch alone.
	}
	result.EstimatedCPUMSCeil = ceilMS(result.EstimatedCPUNS)
	result.WorkerProjection.EstimatedCPUMSCeil = ceilMS(workerNS)
	if limitMS > 0 {
		over := result.EstimatedCPUMSCeil > limitMS
		workerOver := result.WorkerProjection.EstimatedCPUMSCeil > limitMS
		cross := ceilMS(result.DevelopmentP95BandNS.Low) <= limitMS && limitMS < ceilMS(result.DevelopmentP95BandNS.High)
		result.SimulatedOverLimit = &over
		result.WorkerProjection.SimulatedOverLimit = &workerOver
		result.DevelopmentBandStraddlesLimit = &cross
	}
	return result, nil
}

// workerNS applies one frozen projection to all validated v15 counters.
// rawNS is already rounded up. Load delay enters through rawNS alone.
func (m *v15Model) workerNS(rawNS, instructions uint64, a *durante.Activity) (uint64, error) {
	charge := func(key string, count uint64) *big.Int {
		return new(big.Int).Mul(new(big.Int).SetUint64(count), new(big.Int).SetUint64(m.Prices[key]))
	}
	instructionTicks := charge("instructions", instructions)
	pressure := charge("pressure_x128", a.PressureX128)
	pressure.Add(pressure, charge("excess_x4", a.ExcessX4))
	var branchShare big.Int
	if a.Blocks != 0 {
		// Truncate to whole ticks before multiplying by the coefficient.
		branchShare.Mul(pressure, new(big.Int).SetUint64(a.BranchPairs))
		branchShare.Quo(&branchShare, new(big.Int).SetUint64(a.Blocks))
	}

	const scale = 1_000_000
	ticks := new(big.Int).SetUint64(m.Ticks)
	total := new(big.Int).SetUint64(rawNS)
	total.Mul(total, big.NewInt(1_154_404))
	total.Add(total, big.NewInt(508_804*scale))
	total.Mul(total, ticks)
	total.Add(total, instructionTicks.Mul(instructionTicks, big.NewInt(812_508)))
	total.Add(total, pressure.Mul(pressure, big.NewInt(130_631)))
	total.Sub(total, branchShare.Mul(&branchShare, big.NewInt(454_819)))

	denominator := new(big.Int).Mul(ticks, big.NewInt(scale))
	total.Add(total, denominator)
	total.Sub(total, big.NewInt(1))
	total.Quo(total, denominator)
	if !total.IsUint64() {
		return 0, fmt.Errorf("v15 worker projection exceeds uint64 nanoseconds")
	}
	return total.Uint64(), nil
}
