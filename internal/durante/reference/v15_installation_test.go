package reference

import (
	"encoding/json"
	"maps"
	"reflect"
	"testing"
)

func TestV15DecoderInstallationPairs(t *testing.T) {
	raw := v15Samples(t)["median/192000/1/0/two_multisets"]
	var report map[string]any
	if err := json.Unmarshal(raw, &report); err != nil {
		t.Fatal(err)
	}
	const limit = 51
	want, err := SimulateV15(raw, limit)
	if err != nil || !want.InstallationMatched || want.TrustedVerdictEligible {
		t.Fatalf("invalid historical estimate: %+v, %v", want, err)
	}
	const v15 = "dynamorio-11.3-durante-v15-vm32m"
	const v15r1 = "dynamorio-11.3-durante-v15r1-vm32m"
	const v15Host = "fe77bd9687eab6dbf24e17661c38fbc44ee9fb5c034c5d885a3d4efc0077b91e"
	const v15r1Host = "48fafa69c4334a556915abe74ff5402af8a50da3bb2cb776993c3d40a5bb1417"
	original := report["installation"].(map[string]any)
	revised := maps.Clone(original)
	revised["source_commit"] = "cd71462ab02c2a8e50475dce5c98bd3a624fe526"
	revised["runtime_code_replay_patch_sha256"] = "f4a67909125264d21545b0c47bd0bd02c393b54e2e0b46b104630ad65b25918b"
	revised["release_core_sha256"] = "ce086de134cab6a52a80bceb1271eee53f602f61d64b5671112a84a1790e56dc"
	revised["client_sha256"] = "8287dcfe51e017fc442cf0bfcccdd0020500d9c40557726ece1102cd72f90ecf"

	var d V15Decoder
	check := func(profile string, installation map[string]any, accept bool) {
		t.Helper()
		report["engine_profile"], report["installation"] = profile, installation
		data, err := json.Marshal(report)
		if err != nil {
			t.Fatal(err)
		}
		got, err := d.Simulate(data, limit)
		if accept {
			if err != nil || !reflect.DeepEqual(got, want) {
				t.Fatalf("%s: changed estimate for identical counters: %+v, %v", profile, got, err)
			}
		} else if err == nil || !reflect.DeepEqual(got, V15Estimate{}) {
			t.Fatalf("%s accepted incompatible installation %+v", profile, installation)
		}
	}
	for _, tc := range []struct {
		profile, otherProfile string
		valid, other          map[string]any
		host, otherHost       string
	}{
		{v15, v15r1, original, revised, v15Host, v15r1Host},
		{v15r1, v15, revised, original, v15r1Host, v15Host},
	} {
		// A cached installation must still be checked against each profile.
		check(tc.profile, tc.valid, true)
		check(tc.otherProfile, tc.valid, false)
		check(tc.profile, tc.valid, true)
		host := maps.Clone(tc.valid)
		host["client_sha256"] = tc.host
		check(tc.profile, host, true)
		for key := range tc.valid {
			short := maps.Clone(tc.valid)
			delete(short, key)
			check(tc.profile, short, false)
			check(tc.profile, tc.valid, true)
		}
		for _, edits := range []map[string]any{
			{"source_commit": tc.other["source_commit"]},
			{"runtime_source_commit": tc.valid["source_commit"]},
			{"runtime_patch_sha256": tc.valid["runtime_code_replay_patch_sha256"]},
			{"runtime_code_replay_patch_sha256": tc.other["runtime_code_replay_patch_sha256"]},
			{"unchanged_before_after": false},
			{"launcher_sha256": tc.valid["release_core_sha256"]},
			{"release_core_sha256": tc.other["release_core_sha256"]},
			{"client_sha256": tc.other["client_sha256"]},
			{"client_sha256": tc.otherHost},
			{"client_sha256": tc.other["client_sha256"], "release_core_sha256": tc.other["release_core_sha256"]},
			{"client_sha256": tc.otherHost, "release_core_sha256": tc.other["release_core_sha256"]},
			// Unstamped Dispatch builds never identify a released installation.
			{"client_sha256": "985ec7ebfc2480d55f066aef074687b4f7f46c6095b51f82987698e55570e025"},
			{"client_sha256": "d7fbf65bfae295f2a969db7454c08901411da5b8564b4c1a5dcb751dfaf50b69"},
		} {
			bad := maps.Clone(tc.valid)
			maps.Copy(bad, edits)
			check(tc.profile, bad, false)
			check(tc.profile, tc.valid, true)
		}
	}
}
