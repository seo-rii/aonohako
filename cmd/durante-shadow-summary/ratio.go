package main

import (
	"cmp"
	"math/bits"
)

// Both fields are copied from one verified receipt. The common ms-to-ns
// factor cancels when two deadline/estimate ratios are compared.
type deadlineRatio struct {
	LimitMs    uint64 `json:"limit_ms"`
	EstimateNs uint64 `json:"estimate_ns"`
}

func (a deadlineRatio) compare(b deadlineRatio) int {
	ah, al := bits.Mul64(a.LimitMs, b.EstimateNs)
	bh, bl := bits.Mul64(b.LimitMs, a.EstimateNs)
	if ah != bh {
		return cmp.Compare(ah, bh)
	}
	return cmp.Compare(al, bl)
}

type verdictRatioBounds struct {
	Accepted    int            `json:"accepted"`
	TimedOut    int            `json:"timed_out"`
	MinAccepted *deadlineRatio `json:"min_accepted,omitempty"`
	MaxTimedOut *deadlineRatio `json:"max_timed_out,omitempty"`
}

func (b *verdictRatioBounds) observe(v deadlineRatio, nativeAC bool) {
	endpoint := &b.MaxTimedOut
	if nativeAC {
		b.Accepted++
		endpoint = &b.MinAccepted
	} else {
		b.TimedOut++
	}
	if *endpoint != nil {
		order := v.compare(**endpoint)
		// On ties retain the witness with the smaller deadline independent of input order.
		if !nativeAC {
			order = -order // Larger ratios are stronger timeout witnesses.
		}
		if order > 0 || order == 0 && v.LimitMs >= (*endpoint).LimitMs {
			return
		}
	}
	*endpoint = &v
}

type ratioEvaluation struct {
	Training   verdictRatioBounds `json:"training"`
	CorrectAC  int                `json:"correct_ac"`
	CorrectTLE int                `json:"correct_tle"`
	FalseAC    int                `json:"false_ac"`
	FalseTLE   int                `json:"false_tle"`
	Deferred   int                `json:"deferred"`
}

func (r *ratioEvaluation) add(v deadlineRatio, nativeAC bool) {
	if r.Training.MinAccepted == nil || r.Training.MaxTimedOut == nil {
		r.Deferred++
		return
	}
	ac := v.compare(*r.Training.MinAccepted)
	tle := v.compare(*r.Training.MaxTimedOut)
	switch {
	case ac >= 0 && tle > 0:
		if nativeAC {
			r.CorrectAC++
		} else {
			r.FalseAC++
		}
	case tle <= 0 && ac < 0:
		if nativeAC {
			r.FalseTLE++
		} else {
			r.CorrectTLE++
		}
	default:
		r.Deferred++
	}
}
