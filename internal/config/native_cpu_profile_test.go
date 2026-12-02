package config

import (
	"strings"
	"testing"

	"aonohako/internal/platform"
)

func TestNativeCPUProfileSettings(t *testing.T) {
	embedded := platform.RuntimeOptions{ExecutionTransport: platform.ExecutionTransportEmbedded, SandboxBackend: platform.SandboxBackendHelper}
	remote := platform.RuntimeOptions{ExecutionTransport: platform.ExecutionTransportRemote, SandboxBackend: platform.SandboxBackendNone}
	for _, tc := range []struct {
		value  string
		target platform.RuntimeOptions
		ok     bool
	}{
		{"", remote, true}, {"", embedded, true}, {"standard-v1", embedded, true},
		{"standard-v1", remote, false}, {"4M", embedded, false}, {" standard-v1 ", embedded, false},
	} {
		got, err := parseNativeCPUProfile(tc.value, tc.target)
		if (err == nil) != tc.ok || (tc.ok && got != tc.value) {
			t.Fatalf("%s profile %q = %q, %v", tc.target.ExecutionTransport, tc.value, got, err)
		}
	}
}

func TestStandardNativeCPURejectsLegacyDuranteTime(t *testing.T) {
	configureDuranteTimeLoadTest(t)
	t.Setenv("AONOHAKO_DEPLOYMENT_TARGET", "dev")
	t.Setenv("AONOHAKO_EXECUTION_TRANSPORT", "embedded")
	t.Setenv("AONOHAKO_SANDBOX_BACKEND", "helper")
	t.Setenv("AONOHAKO_NATIVE_CPU_PROFILE", NativeCPUProfileStandardV1)
	if _, err := Load(); err == nil || !strings.Contains(err.Error(), "requires schema 2 runtime options") {
		t.Fatalf("legacy clock accepted or unrelated failure: %v", err)
	}
}
