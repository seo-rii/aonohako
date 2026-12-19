package reference

import (
	"encoding/json"
	"math"
	"testing"

	"aonohako/internal/durante"
)

func TestSimulateV15WorkerProjection(t *testing.T) {
	var r durante.Report
	if err := json.Unmarshal(v15Samples(t)["jumps/90000/0/1/deque"], &r); err != nil {
		t.Fatal(err)
	}
	*r.REPBytes, *r.REPEntries = 0, 0
	r.REPBreakdown = &durante.REPBreakdown{Version: 1}
	r.REPLocality = &durante.REPLocality{Version: 1}
	r.Locality = &durante.Locality{Version: 1}
	for _, tc := range []struct {
		instructions, blocks, pairs uint64
		pressure, excess, delay     uint64
		rawNS, workerNS, workerMS   uint64
	}{
		// Same rounded raw ns, zero blocks, and one instruction across
		// an exact worker deadline. Using unrounded ticks misses both.
		{instructions: 1_589_002, rawNS: 1_252_072, workerNS: 2_000_000, workerMS: 2},
		{instructions: 1_589_003, rawNS: 1_252_072, workerNS: 2_000_001, workerMS: 3},
		// Flooring the branch share to 474104473 ticks before scaling
		// leaves a positive remainder of 80127. A fractional share loses 1 ns.
		{instructions: 1_000_000_000_000, blocks: 1_000_000_000_000, pairs: 125_471_588_875,
			pressure: 2, rawNS: 35_474_722_708, workerNS: 69_775_195_074, workerMS: 69_776},
		// The final division is exact. Do not add a nanosecond here.
		{instructions: 1_000_000_552_380, blocks: 1_000_000_552_380, pairs: 435_293_286_519,
			pressure: 2, rawNS: 35_474_742_303, workerNS: 69_775_233_614, workerMS: 69_776},
		// Both pressure terms and their branch share exceed uint64.
		// Load delay contributes only through the raw estimate.
		{instructions: 10_000_000_000, blocks: 1_000_000_000, pairs: 700_000_000,
			pressure: 100_000_000_000, excess: 10_000_000_000, delay: 10_000_000_000,
			rawNS: 965_539_598_214, workerNS: 1_047_209_603_597, workerMS: 1_047_210},
		{instructions: math.MaxUint64, rawNS: 654_371_073_962_021_473,
			workerNS: 1_287_090_317_828_324_865, workerMS: 1_287_090_317_829},
	} {
		var zero uint64
		*r.Instructions = tc.instructions
		r.Activity = &durante.Activity{
			Version: 2, Blocks: tc.blocks, BranchPairs: tc.pairs, PressureX128: tc.pressure,
			ExcessX4: tc.excess, LoadDelayX4: &tc.delay, PeriodicChanges: &zero,
			WriteEvictions: &zero, OverlappedDivides: &zero, BoundedHops: &zero,
		}
		data, err := json.Marshal(r)
		if err != nil {
			t.Fatal(err)
		}
		for _, limit := range []uint64{0, tc.workerMS - 1, tc.workerMS, math.MaxUint64} {
			got, err := SimulateV15(data, limit)
			p := got.WorkerProjection
			if err != nil || !got.InstallationMatched || got.Authority != durante.Authority || got.TrustedVerdictEligible ||
				got.EstimatedCPUNS != tc.rawNS || p.EstimatedCPUNS != tc.workerNS || p.EstimatedCPUMSCeil != tc.workerMS ||
				(p.SimulatedOverLimit == nil) != (limit == 0) || limit > 0 && *p.SimulatedOverLimit != (limit < tc.workerMS) {
				t.Errorf("%d instructions at %d ms: %+v, %v", tc.instructions, limit, got, err)
			}
		}
	}
}

func TestV15WorkerProjectionOverflow(t *testing.T) {
	m, err := frozenV15()
	if err != nil {
		t.Fatal(err)
	}
	if ns, err := m.workerNS(math.MaxUint64, 1, &durante.Activity{}); err == nil || ns != 0 {
		t.Fatalf("projected overflowing estimate to %d ns, %v", ns, err)
	}
}
