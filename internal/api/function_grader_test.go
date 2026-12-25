package api

import (
	"aonohako/internal/compile"
	"aonohako/internal/execute"
	"aonohako/internal/model"
	"aonohako/internal/platform"
	"aonohako/internal/runvalidation"
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

func TestFunctionGraderHTTPBoundary(t *testing.T) {
	body := `{"programs":[{"id":"participant","lang":"binary","binaries":[{"name":"participant","data_b64":"eA==","mode":"exec"}]},{"id":"manager","lang":"binary","binaries":[{"name":"manager","data_b64":"eA==","mode":"exec"}]}],"communication":{"version":1,"participant_program_id":"participant","manager_program_id":"manager","participant_count":1,"result_protocol":"function-grader-result-v1","input":"PRIVATE_INPUT"},"limits":{"time_ms":1000,"memory_mb":64}}`
	for _, supported := range []bool{false, true} {
		cfg := configForTest(t)
		if supported {
			cfg.CommunicationEnabled = true
			cfg.Execution.Platform = platform.RuntimeOptions{DeploymentTarget: platform.DeploymentTargetCloudRun, ExecutionTransport: platform.ExecutionTransportEmbedded, SandboxBackend: platform.SandboxBackendHelper}
		}
		called := false
		s := NewWithServices(cfg, compile.New(), executeRunnerStub{run: func(_ context.Context, req *model.RunRequest, hooks execute.Hooks) model.RunResponse {
			called = true
			if !runvalidation.IsFunctionGrader(req) || req.Communication.ParticipantCount != 1 || hooks.OnLog != nil || hooks.OnImage != nil {
				t.Fatal("private request shape or diagnostics admission")
			}
			score := 0.625
			return model.RunResponse{Status: model.RunStatusWA, Score: &score, VerdictSource: "manager", StartedParticipants: 1, Reason: "PRIVATE_MANAGER", Stdout: "PRIVATE_STDOUT", Stderr: "PRIVATE_STDERR"}
		}})
		recorder := &deadlineResponseRecorder{ResponseRecorder: httptest.NewRecorder()}
		s.Handler().ServeHTTP(recorder, httptest.NewRequest(http.MethodPost, "/execute", strings.NewReader(body)))
		if !supported {
			if recorder.Code != http.StatusBadRequest || called || !strings.Contains(recorder.Body.String(), "unsupported_capability") {
				t.Fatalf("unexpected unsupported result %d %s", recorder.Code, recorder.Body.String())
			}
			continue
		}
		if !called || recorder.Code != http.StatusOK || strings.Contains(recorder.Body.String(), "PRIVATE_") || !strings.Contains(recorder.Body.String(), `"score":0.625`) || !strings.Contains(recorder.Body.String(), `"status":"Wrong Answer"`) {
			t.Fatalf("protected SSE result %d %s", recorder.Code, recorder.Body.String())
		}
		caps := httptest.NewRecorder()
		s.Handler().ServeHTTP(caps, httptest.NewRequest(http.MethodGet, "/capabilities", nil))
		var contract struct {
			FunctionGrader struct {
				Count    int    `json:"participant_count"`
				Protocol string `json:"result_protocol"`
			} `json:"function_grader_v1"`
		}
		if err := json.Unmarshal(caps.Body.Bytes(), &contract); err != nil || contract.FunctionGrader.Count != 1 || contract.FunctionGrader.Protocol != runvalidation.FunctionGraderResultProtocol {
			t.Fatalf("capability contract %s err=%v", caps.Body.String(), err)
		}
	}
}
