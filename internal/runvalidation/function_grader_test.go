package runvalidation

import "testing"

func TestFunctionGraderContract(t *testing.T) {
	req := validCommunicationRequest()
	req.Communication.ParticipantCount = 1
	req.Communication.ResultProtocol = FunctionGraderResultProtocol
	if err := Validate(req); err != nil {
		t.Fatal(err)
	}
	req.WorkMeasurement = true
	if err := Validate(req); err == nil {
		t.Fatal("private diagnostics admitted")
	}
	req.WorkMeasurement = false
	req.Communication.ParticipantCount = 2
	if err := Validate(req); err == nil {
		t.Fatal("two participants admitted")
	}
	req.Communication.ParticipantCount = 1
	req.Communication.Version = 2
	if err := Validate(req); err == nil {
		t.Fatal("version alias admitted")
	}
	req.Communication.Version = 1
	req.Communication.ResultProtocol = "manager-result-v1"
	if err := Validate(req); err == nil {
		t.Fatal("legacy count one admitted")
	}
}
