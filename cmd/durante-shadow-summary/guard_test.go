package main

import (
	"bytes"
	"encoding/json"
	"math"
	"testing"

	"aonohako/internal/model"
)

func TestObservedAndAppliedVerdictGuards(t *testing.T) {
	const ac, tle = model.RunStatusAccepted, model.RunStatusTLE
	var input bytes.Buffer
	put := func(r model.RunResponse) {
		t.Helper()
		if err := json.NewEncoder(&input).Encode(map[string]any{"problem_id": "test", "stdin_source": "inline", "response": r}); err != nil {
			t.Fatal(err)
		}
	}
	put(cpuTimedResponse(t, tle, 1_000_001, 1_000_000))
	put(cpuTimedResponse(t, tle, 9_000_000, 800_000))
	put(cpuTimedResponse(t, ac, 700_000, 1_250_000))
	put(cpuTimedResponse(t, ac, 700_000, 700_000))
	put(cpuTimedResponse(t, tle, 1_500_000, 1_400_000))
	put(cpuTimedResponse(t, ac, 700_000, 1_000_000))
	for _, item := range []struct {
		status         string
		native, shadow uint64
	}{{ac, 700_000, 2_000_000}, {tle, 2_000_000, 1}} {
		r := cpuTimedResponse(t, item.status, item.native, item.shadow)
		r.CPUTimeSampling = &model.CPUTimeSampling{Method: "short-case-median-v1"}
		put(r)
	}
	put(rawStop(t, "durante_work_clock", model.RunStatusInitFail))
	fit := observedVerdictGuard{verdictGuard: verdictGuard{LowerNs: 250_000, UpperNs: 200_001}, EligiblePairs: 6, FalseAC: 2, FalseTLE: 1}
	for _, test := range []struct {
		guard *verdictGuard
		want  guardEvaluation
	}{
		{nil, guardEvaluation{}},
		{&verdictGuard{}, guardEvaluation{CorrectAC: 2, CorrectTLE: 1, FalseAC: 2, FalseTLE: 1}},
		{&fit.verdictGuard, guardEvaluation{CorrectAC: 1, CorrectTLE: 1, Deferred: 4}},
		{&verdictGuard{LowerNs: 249_999, UpperNs: 200_000}, guardEvaluation{CorrectAC: 1, CorrectTLE: 1, FalseAC: 1, FalseTLE: 1, Deferred: 2}},
	} {
		var out bytes.Buffer
		if err := summarize(bytes.NewReader(input.Bytes()), &out, test.guard, nil); err != nil {
			t.Fatal(err)
		}
		var report struct{ Problems map[string]counts }
		if err := json.Unmarshal(out.Bytes(), &report); err != nil {
			t.Fatal(err)
		}
		comparison := report.Problems["test"].CPUComparison
		if len(comparison.Cohorts) != 1 || comparison.Excluded["no_comparable_shadow"] != 1 {
			t.Fatal(comparison)
		}
		for _, c := range comparison.Cohorts {
			if c.ObservedVerdictGuard != fit || (c.GuardEvaluation == nil) != (test.guard == nil) {
				t.Fatalf("%+v", c)
			}
			if test.guard != nil {
				test.want.verdictGuard = *test.guard
				if *c.GuardEvaluation != test.want {
					t.Fatalf("evaluation %+v; want %+v", *c.GuardEvaluation, test.want)
				}
			}
		}
	}
}

func TestGuardAboveUint64NanosecondLimit(t *testing.T) {
	// A valid AC can have a very large nominal whole-millisecond limit.
	// Check both sides of the greatest representable upper guard at that limit.
	ms := uint64(math.MaxUint64/1_000_000 + 1)
	exact := ms*1_000_000 + 2 // (limit ns - 2^64) + 2, giving required upper = MaxUint64
	for _, tc := range []struct {
		estimate, upper uint64
		wantDefer       bool
	}{
		{1, math.MaxUint64, false}, {exact, math.MaxUint64, true}, {exact, math.MaxUint64 - 1, false},
	} {
		c := cpuCohort{GuardEvaluation: &guardEvaluation{verdictGuard: verdictGuard{UpperNs: tc.upper}}}
		c.addGuardPair(tc.estimate, ms, true, true)
		if (c.GuardEvaluation.Deferred == 1) != tc.wantDefer || c.GuardEvaluation.CorrectAC+c.GuardEvaluation.Deferred != 1 {
			t.Fatalf("%+v: %+v", tc, c.GuardEvaluation)
		}
	}
}

func TestGuardFlag(t *testing.T) {
	g, err := parseVerdictGuard("18446744073709551615,0")
	if err != nil || *g != (verdictGuard{LowerNs: math.MaxUint64}) {
		t.Fatal(g, err)
	}
	for _, s := range []string{"1", "-1,2", "3,4,5", ",0", "0,18446744073709551616"} {
		if _, err := parseVerdictGuard(s); err == nil {
			t.Errorf("accepted %q", s)
		}
	}
}
