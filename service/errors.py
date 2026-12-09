"""Typed command failures, so the CLI can print a machine-readable reason."""


class CommandError(Exception):
    def __init__(self, code: str, reason: str, exit_code: int = 2):
        super().__init__(reason)
        self.code = code
        self.reason = reason
        self.exit_code = exit_code

    def as_dict(self) -> dict:
        return {"ok": False, "error_code": self.code, "reason": self.reason}
