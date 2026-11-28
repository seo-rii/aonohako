package main

import (
	"errors"
	"math/bits"
	"strconv"
	"strings"
)

type verdictGuard struct {
	LowerNs uint64 `json:"lower_ns"`
	UpperNs uint64 `json:"upper_ns"`
}

func parseVerdictGuard(s string) (*verdictGuard, error) {
	low, high, ok := strings.Cut(s, ",")
	lower, errLow := strconv.ParseUint(low, 10, 64)
	upper, errHigh := strconv.ParseUint(high, 10, 64)
	if !ok || errLow != nil || errHigh != nil {
		return nil, errors.New("expected LOWER,UPPER in unsigned integer nanoseconds")
	}
	return &verdictGuard{LowerNs: lower, UpperNs: upper}, nil
}

type observedVerdictGuard struct {
	verdictGuard
	EligiblePairs int `json:"eligible_pairs"`
	FalseAC       int `json:"false_ac"`
	FalseTLE      int `json:"false_tle"`
}

type guardEvaluation struct {
	verdictGuard
	CorrectAC  int `json:"correct_ac"`
	CorrectTLE int `json:"correct_tle"`
	FalseAC    int `json:"false_ac"`
	FalseTLE   int `json:"false_tle"`
	Deferred   int `json:"deferred"`
}

// All callers have verified a positive estimate and its verdict at the nominal limit.
func (row *cpuCohort) addGuardPair(estimate, limitMs uint64, nativeAC, shadowAC bool) {
	observed := &row.ObservedVerdictGuard
	observed.EligiblePairs++
	applied := row.GuardEvaluation
	if shadowAC {
		// AC includes equality. To defer it upper must be at least limit - estimate + 1.
		// Some valid whole-ms limits exceed uint64 nanoseconds, so compare the high word too.
		hi, lo := bits.Mul64(limitMs, 1_000_000)
		required, borrow := bits.Sub64(lo, estimate-1, 0)
		reachable := hi == borrow
		if !nativeAC {
			// The native CPU reading strictly exceeded this limit, which ensures it fits.
			observed.FalseAC++
			observed.UpperNs = max(observed.UpperNs, required)
		}
		if applied != nil {
			switch {
			case reachable && applied.UpperNs >= required:
				applied.Deferred++
			case nativeAC:
				applied.CorrectAC++
			default:
				applied.FalseAC++
			}
		}
		return
	}
	// The verified estimate exceeds the limit, so their difference fits. Equality defers TLE.
	required := estimate - limitMs*1_000_000
	if nativeAC {
		observed.FalseTLE++
		observed.LowerNs = max(observed.LowerNs, required)
	}
	if applied != nil {
		switch {
		case applied.LowerNs >= required:
			applied.Deferred++
		case nativeAC:
			applied.FalseTLE++
		default:
			applied.CorrectTLE++
		}
	}
}
