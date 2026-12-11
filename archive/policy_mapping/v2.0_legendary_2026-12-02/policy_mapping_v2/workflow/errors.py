"""Control-flow signals for stopping, budget limits and stage failures."""


class WorkflowStopped(BaseException):
    """No new paid requests may start; prior checkpoints remain available."""


class WorkflowBudgetReached(WorkflowStopped):
    """The configured run request/spending threshold was reached."""


class ClosureTransportFailure(WorkflowStopped):
    """Stop analytical batch splitting after exhausting transport retries."""

    def __init__(self, stage, page_ids, message):
        super().__init__(message)
        self.stage = stage
        self.page_ids = list(page_ids)


class MatchingTransportFailure(RuntimeError):
    """A candidate's matching request exhausted its connection retries."""


class IncompleteProviderResponse(ValueError):
    """The provider returned a response without a completed judgment."""
