"""Use matching enrolled roles on both measured controllers, and the prior native control."""
from completed_panel import environment_for as prior_environment


def environment_for(operator, plan, arm, public):
    role = "candidate" if arm == "baseline" else arm
    return prior_environment(operator, plan, role, public)
