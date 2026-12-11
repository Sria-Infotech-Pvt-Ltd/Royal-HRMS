"""One exception type for every deliberate API refusal, mapped to the AIRA error envelope by the views."""


class AutoApiError(Exception):
    """A refusal with a stable machine-readable `code`. `retryable` tells the phone whether to keep trying."""

    def __init__(self, code: str, message: str, http_status: int = 400, *, retryable: bool = False, extra: dict | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.http_status = http_status
        self.retryable = retryable
        self.extra = extra or {}

    def payload(self) -> dict:
        return {'code': self.code, 'retryable': self.retryable, **self.extra}
