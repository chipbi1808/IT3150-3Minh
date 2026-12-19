"""Public pipeline failure with diagnostic data, never image bytes or secrets."""
class PipelineError(RuntimeError):
    def __init__(self, code, message, *, diagnostics=None):
        super().__init__(message)
        self.code = code
        self.diagnostics = diagnostics or {}
