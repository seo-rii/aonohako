package main

import (
	"bytes"
	"encoding/json"
	"math"
	"strings"
	"testing"

	"aonohako/internal/model"
)

func TestRatioVerdictBoundaries(t *testing.T) {
	v := func(n uint64) deadlineRatio { return deadlineRatio{LimitMs: n, EstimateNs: 11} }
	// Exercise the endpoint itself for separated, overlapping and touching witnesses.
	for _, tc := range []struct {
		ac, tle, probe uint64
		want           string
	}{
		{5, 3, 3, "TLE"}, {5, 3, 4, "defer"}, {5, 3, 5, "AC"},
		{3, 5, 2, "TLE"}, {3, 5, 3, "defer"}, {3, 5, 4, "defer"},
		{3, 5, 5, "defer"}, {3, 5, 6, "AC"},
		{4, 4, 3, "TLE"}, {4, 4, 4, "defer"}, {4, 4, 5, "AC"},
	} {
		var result ratioEvaluation
		result.Training.observe(v(tc.ac), true)
		result.Training.observe(v(tc.tle), false)
		result.add(v(tc.probe), true)
		result.add(v(tc.probe), false)
		switch tc.want {
		case "TLE":
			if result.CorrectTLE == 1 && result.FalseTLE == 1 {
				continue
			}
		case "AC":
			if result.CorrectAC == 1 && result.FalseAC == 1 {
				continue
			}
		case "defer":
			if result.Deferred == 2 {
				continue
			}
		}
		t.Fatalf("%+v: %+v", tc, result)
	}
}

func TestRatioComparisonUsesBothProductWords(t *testing.T) {
	const m = math.MaxUint64
	for _, tc := range []struct {
		a, b  deadlineRatio
		order int
	}{
		{deadlineRatio{m, m - 1}, deadlineRatio{m - 1, m - 2}, -1}, // products differ by one
		{deadlineRatio{m - 1, 3}, deadlineRatio{m - 2, m}, 1},
		{deadlineRatio{m, m}, deadlineRatio{1, 1}, 0},
	} {
		if tc.a.compare(tc.b) != tc.order || tc.b.compare(tc.a) != -tc.order {
			t.Fatal(tc)
		}
	}
	for _, accepted := range []bool{false, true} {
		small, large := deadlineRatio{1, 2}, deadlineRatio{3, 6}
		for _, ordered := range [][]deadlineRatio{{small, large}, {large, small}} {
			var b verdictRatioBounds
			for _, v := range ordered {
				b.observe(v, accepted)
			}
			seen := b.MaxTimedOut
			if accepted {
				seen = b.MinAccepted
			}
			if seen == nil || *seen != small {
				t.Fatal(b)
			}
		}
	}
}

func TestHeldOutRatiosUseOnlyMatchingCalibration(t *testing.T) {
	const ac, tle = model.RunStatusAccepted, model.RunStatusTLE
	var training, validation, output bytes.Buffer
	put := func(buf *bytes.Buffer, problem string, r model.RunResponse) {
		t.Helper()
		if err := json.NewEncoder(buf).Encode(map[string]any{"problem_id": problem, "response": r}); err != nil {
			t.Fatal(err)
		}
	}
	accepted := cpuTimedResponse(t, ac, 500_000, 2_000_000)
	timedOut := cpuTimedResponse(t, tle, 5_000_000, 4_000_000)
	put(&training, "p", accepted)
	put(&training, "p", timedOut)
	put(&training, "only-ac", accepted)
	sampled := cpuTimedResponse(t, ac, 500_000, 9_000_000)
	sampled.CPUTimeSampling = &model.CPUTimeSampling{Method: "short-case-median-v1"}
	put(&training, "p", sampled)
	put(&validation, "p", accepted)
	put(&validation, "p", timedOut)
	put(&validation, "p", cpuTimedResponse(t, ac, 500_000, 3_000_000)) // between endpoints
	put(&validation, "p", cpuTimedResponse(t, ac, 500_000, 5_000_000)) // native AC below timeout endpoint
	put(&validation, "p", sampled)
	put(&validation, "only-ac", timedOut)
	put(&validation, "new", accepted)
	other := cpuTimedResponse(t, ac, 500_000, 2_000_000)
	other.WorkMeasurementShadow.Response.WorkMeasurementExecution.TimeEstimate.ModelVersion++
	put(&validation, "p", other)
	if err := summarize(&validation, &output, nil, &training); err != nil {
		t.Fatal(err)
	}
	var report struct{ Problems map[string]counts }
	if err := json.Unmarshal(output.Bytes(), &report); err != nil {
		t.Fatal(err)
	}
	var seen int
	for problem, p := range report.Problems {
		for _, c := range p.CPUComparison.Cohorts {
			r := c.RatioEvaluation
			if r == nil {
				t.Fatal("missing held-out evaluation")
			}
			if problem == "p" && r.Training.TimedOut == 1 {
				if r.Training.Accepted != 1 || r.CorrectAC != 1 || r.CorrectTLE != 1 || r.FalseTLE != 1 || r.Deferred != 1 ||
					c.ObservedVerdictRatios.Accepted != 3 {
					t.Fatal(r, c.ObservedVerdictRatios)
				}
			} else if r.Deferred != 1 || r.CorrectAC+r.CorrectTLE+r.FalseAC+r.FalseTLE != 0 {
				t.Fatal(problem, r)
			}
			seen++
		}
	}
	if seen != 4 {
		t.Fatal("cohorts", seen)
	}
	output.Reset()
	if err := summarize(strings.NewReader(""), &output, nil, strings.NewReader("bad")); err == nil || !strings.Contains(err.Error(), "calibration: line 1") || output.Len() != 0 {
		t.Fatal(err)
	}
}
