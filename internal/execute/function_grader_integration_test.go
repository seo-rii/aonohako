package execute

import (
	"context"
	"os"
	"strings"
	"testing"
	"time"

	"aonohako/internal/config"
	"aonohako/internal/model"
	"aonohako/internal/platform"
	"aonohako/internal/runvalidation"
	"aonohako/internal/security"
)

func TestFunctionGraderNativeIsolation(t *testing.T) {
	if os.Geteuid() != 0 {
		t.Skip("requires root-backed communication sandbox")
	}
	if err := security.ValidateCommunicationIdentityReservation(); err != nil {
		t.Fatal(err)
	}
	forceDirectMode(t)
	participant := buildCTestBinary(t, `
#include <stdio.h>
#include <unistd.h>
int main(int argc,char **argv){
 int x,managerPID;char path[4096],answer[4096],fd[128];
 if(argc!=2 || argv[1][0]!='0' || scanf("%4095s%4095s%d%d",path,answer,&managerPID,&x)!=4)return 10;
 FILE *forbidden=fopen(path,"r");if(forbidden){fclose(forbidden);return 11;}
 forbidden=fopen(answer,"r");if(forbidden){fclose(forbidden);return 12;}
 forbidden=fopen("private-secret.txt","r");if(forbidden){fclose(forbidden);return 13;}
 snprintf(fd,sizeof fd,"/proc/%d/fd/8",managerPID);
 forbidden=fopen(fd,"w");if(forbidden){fclose(forbidden);return 14;}
 fprintf(stderr,"PRIVATE_PARTICIPANT");
 printf("%d\n",x+1);fflush(stdout);return 0;
}
`)
	manager := buildCTestBinary(t, `
#include <stdio.h>
#include <unistd.h>
int main(int argc,char **argv){
 if(argc!=7 || argv[4][0]!='1')return 20;
 FILE *in=fopen(argv[1],"r"),*out=fopen(argv[6],"w"),*reply=fopen(argv[5],"r");
 FILE *secret=fopen("private-secret.txt","r");
 int x,r,s;
 if(!in||!out||!reply||!secret)return 21;
 if(fscanf(in,"%d",&x)!=1||fscanf(secret,"%d",&s)!=1||s!=1234)return 22;
 fprintf(out,"%s %s %d %d\n",argv[1],argv[2],(int)getpid(),x);fflush(out);fclose(out);
 if(fscanf(reply,"%d",&r)!=1||r!=x+1)return 23;
 fclose(reply);fclose(in);fclose(secret);
 FILE *score=fopen(argv[3],"w");if(!score)return 24;
 fprintf(score,"{\"verdict\":\"wrong_answer\",\"score\":0.625,\"message\":\"PRIVATE_MANAGER\"}\n");
 fclose(score);fprintf(stderr,"PRIVATE_MANAGER");return 0;
}
`)
	service := NewWithConfig(config.Config{CommunicationEnabled: true, CommunicationMemoryBudgetMB: 24576, CommunicationCPUCount: 8, CommunicationWallBudgetMs: 600000, WorkRootMaxBytes: 1 << 30, Execution: config.ExecutionConfig{Platform: platform.RuntimeOptions{DeploymentTarget: platform.DeploymentTargetCloudRun, ExecutionTransport: platform.ExecutionTransportEmbedded, SandboxBackend: platform.SandboxBackendHelper}}})
	req := &model.RunRequest{
		Programs: []model.RunProgram{
			{ID: "participant", Lang: "binary", Binaries: []model.Binary{{Name: "participant", DataB64: participant, Mode: "exec"}}},
			{ID: "manager", Lang: "binary", Binaries: []model.Binary{{Name: "manager", DataB64: manager, Mode: "exec"}, {Name: "private-secret.txt", DataB64: b64("1234")}}},
		},
		Communication: &model.CommunicationSpec{Version: 1, ParticipantProgramID: "participant", ManagerProgramID: "manager", ParticipantCount: 1, ResultProtocol: runvalidation.FunctionGraderResultProtocol, Input: "7\n"},
		Limits:        model.Limits{TimeMs: 3000, MemoryMB: 64, OutputBytes: 1024, WorkspaceBytes: 8 << 20},
	}
	ctx, cancel := context.WithTimeout(context.Background(), 20*time.Second)
	defer cancel()
	logs := 0
	resp := service.Run(ctx, req, Hooks{OnLog: func(_, _ string) { logs++ }})
	if resp.Status != model.RunStatusWA || resp.Score == nil || *resp.Score != 0.625 || resp.StartedParticipants != 1 || resp.Stdout != "" || resp.Stderr != "" || strings.Contains(resp.Reason, "PRIVATE") || logs != 0 {
		t.Fatalf("isolated result invalid: %+v logs=%d", resp, logs)
	}

	// A fast participant failure must not cancel the manager during exec
	// synchronization or wait until the manager's own deadline.
	req.Programs[0].Binaries[0].DataB64 = buildCTestBinary(t, "int main(void) { return 17; }")
	req.Programs[1].Binaries[0].DataB64 = buildCTestBinary(t, "#include <unistd.h>\nint main(void) { sleep(10); return 1; }")
	resp = service.Run(ctx, req, Hooks{})
	if resp.Status != model.RunStatusRE || resp.Score == nil || *resp.Score != 0 || resp.VerdictSource != "participant:0:runtime" {
		t.Fatalf("fast participant exit lost: %+v", resp)
	}
}
