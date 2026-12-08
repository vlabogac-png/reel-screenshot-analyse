from __future__ import annotations


class PipelineError(Exception):
    def __init__(self, code: str, message: str, transient: bool = False):
        super().__init__(message)
        self.code = code
        self.message = message
        self.transient = transient


class TransientPipelineError(PipelineError):
    def __init__(self, code: str, message: str):
        super().__init__(code=code, message=message, transient=True)
