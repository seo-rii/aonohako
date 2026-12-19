package reference

import (
	"encoding/json"
	"math"
	"reflect"
	"slices"
	"testing"

	"aonohako/internal/durante"
)

func TestSimulateV15OrdinaryPrices(t *testing.T) {
	samples := v15Samples(t)
	for _, tc := range []struct {
		name              string
		ns, low, high, ms uint64
		prior             []string
		over              bool
	}{
		{"median/192000/1/0/two_multisets", 50_158_530, 26_247_268, 95_852_951, 51, []string{}, true},
		{"jumps/90000/0/1/deque", 4_544_680, 2_378_168, 8_684_884, 5, []string{"stos_stream_bytes"}, false},
	} {
		raw := samples[tc.name]
		got, err := SimulateV15(raw, 32)
		if err != nil {
			t.Fatal(err)
		}
		if got.EstimatedCPUNS != tc.ns || got.EstimatedCPUMSCeil != tc.ms ||
			got.DevelopmentP95BandNS.Low != tc.low || got.DevelopmentP95BandNS.High != tc.high ||
			!reflect.DeepEqual(got.PricedFromREPPrior, tc.prior) || got.LimitMS != 32 ||
			*got.SimulatedOverLimit != tc.over || *got.DevelopmentBandStraddlesLimit != tc.over {
			t.Errorf("%s: %+v", tc.name, got)
		}
		for _, limit := range []uint64{0, tc.ms - 1, tc.ms, math.MaxUint64} {
			other, err := SimulateV15(raw, limit)
			if err != nil || other.EstimatedCPUNS != tc.ns || other.LimitMS != limit {
				t.Fatalf("%s: changed prediction at %d: %+v, %v", tc.name, limit, other, err)
			}
			if limit == 0 {
				if other.SimulatedOverLimit != nil || other.DevelopmentBandStraddlesLimit != nil {
					t.Fatal("simulated a deadline without a limit")
				}
			} else if *other.SimulatedOverLimit != (limit < tc.ms) {
				t.Errorf("wrong comparison for %d", limit)
			}
		}
	}
}

func TestSimulateV15ExactDeadlineAndLargeCounters(t *testing.T) {
	var r durante.Report
	if err := json.Unmarshal(v15Samples(t)["jumps/90000/0/1/deque"], &r); err != nil {
		t.Fatal(err)
	}
	// Isolate the startup and instruction prices. These consecutive counts
	// straddle an integer deadline after rounding the sum once.
	var zero uint64
	*r.REPBytes, *r.REPEntries = 0, 0
	r.REPBreakdown = &durante.REPBreakdown{Version: 1}
	r.REPLocality = &durante.REPLocality{Version: 1}
	r.Locality = &durante.Locality{Version: 1}
	r.Activity = &durante.Activity{Version: 2, PeriodicChanges: &zero, WriteEvictions: &zero,
		LoadDelayX4: &zero, OverlappedDivides: &zero, BoundedHops: &zero}
	for count, ns := range map[uint64]uint64{
		50_863_183: 3_000_000, 50_863_184: 3_000_001,
		math.MaxUint64: 654_371_073_962_021_473,
	} {
		*r.Instructions = count
		data, err := json.Marshal(r)
		if err != nil {
			t.Fatal(err)
		}
		got, err := SimulateV15(data, 3)
		if err != nil || got.EstimatedCPUNS != ns || *got.SimulatedOverLimit != (ns > 3_000_000) ||
			slices.Contains(got.OutsideTrainingSupport, "instructions") != (count == math.MaxUint64) {
			t.Errorf("%d instructions: %+v, %v", count, got, err)
		}
	}
}

func TestSimulateV15AllChargesAndOverflow(t *testing.T) {
	var r durante.Report
	if err := json.Unmarshal(v15Samples(t)["jumps/90000/0/1/deque"], &r); err != nil {
		t.Fatal(err)
	}
	// Positive quantities for all 22 terms, including unpriced terms.
	*r.Instructions, *r.REPEntries, *r.REPBytes = 1<<47, 2, 3<<25
	r.REPBreakdown = &durante.REPBreakdown{Version: 1, MOVSBytes: 1 << 25, STOSBytes: 2 << 25, MOVSEntries: 1, STOSEntries: 1}
	r.REPLocality = &durante.REPLocality{Version: 1, MOVSWideBytes: 1 << 25, MOVSStreamBytes: 1 << 25,
		STOSWideBytes: 2 << 25, STOSStreamBytes: 2 << 25}
	r.Locality = &durante.Locality{Version: 1, SerialPairs: 500, SerialFar: 475, ParallelPairs: 310, ParallelFar: 235}
	p := func(v uint64) *uint64 { return &v }
	r.Activity = &durante.Activity{Version: 2, Addresses: 8010, Blocks: 10100, Regions: 8000, WriteEvictions: p(25),
		BranchPairs: 9000, Changes: 2153, PeriodicChanges: p(913), BoundedHops: p(55), Divides: 32, OverlappedDivides: p(19),
		Indirect: 50, PressureX128: 80111, LoadDelayX4: p(32), ExcessX4: 112}
	run := func() (V15Estimate, error) {
		data, err := json.Marshal(r)
		if err != nil {
			t.Fatal(err)
		}
		return SimulateV15(data, 4900)
	}
	// Golden value from experiments/locality/default_model.py.
	got, err := run()
	if err != nil || got.EstimatedCPUNS != 4_992_499_782_683 || got.EstimatedCPUMSCeil != 4_992_500 ||
		got.DevelopmentP95BandNS.Low != 2_612_506_427_358 || got.DevelopmentP95BandNS.High != 9_540_667_084_708 ||
		!slices.Equal(got.PricedFromREPPrior, []string{"movs_wide_bytes", "movs_stream_bytes", "stos_stream_bytes"}) ||
		!slices.Equal(got.PricedFromControlsOnly, []string{"parallel_pairs", "parallel_far_regions_256", "parallel_far_regions_4096"}) ||
		!slices.Equal(got.OutsideTrainingSupport, []string{"instructions", "movs_bytes", "stos_bytes"}) {
		t.Fatalf("unexpected prediction: %+v, %v", got, err)
	}
	*r.Instructions, r.Activity.Blocks = math.MaxUint64, math.MaxUint64
	r.Locality.SerialPairs = math.MaxUint64 - r.Locality.ParallelPairs
	r.Locality.SerialFar = r.Locality.SerialPairs
	if got, err := run(); err == nil || !reflect.DeepEqual(got, V15Estimate{}) {
		t.Fatalf("overflow passed: %+v, %v", got, err)
	}
}
