"""The one error the position change workflow raises for a step that cannot be done; the views turn it into a response."""
from __future__ import annotations


class PositionChangeError(Exception):
    def __init__(self, message: str, *, http_status: int = 400, field: str = '', fields: dict[str, str] | None = None):
        super().__init__(message)
        self.message = message
        self.http_status = http_status
        self.fields = fields or ({field: message} if field else {})

    @classmethod
    def from_fields(cls, fields: dict[str, str], *, http_status: int = 400) -> 'PositionChangeError':
        return cls(next(iter(fields.values())), http_status=http_status, fields=fields)
