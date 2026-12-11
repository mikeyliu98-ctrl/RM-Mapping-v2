class WorkflowStopped(BaseException):
    """No new paid requests may start; prior checkpoints remain available."""


class WorkflowBudgetReached(WorkflowStopped):
    """The configured run request/spending threshold was reached."""
