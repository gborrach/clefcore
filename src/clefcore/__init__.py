"""clefcore: write, edit, version and verify music scores."""

__version__ = "0.4.0b1"


def __getattr__(name: str):
    if name == "Project":  # the facade loads the core only when it is used
        from .interface.api import Project
        return Project
    if name == "ClefcoreError":
        from .interface.ops import ClefcoreError
        return ClefcoreError
    raise AttributeError(f"module 'clefcore' has no attribute {name!r}")
