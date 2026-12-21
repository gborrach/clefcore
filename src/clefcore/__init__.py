"""clefcore: write, edit, version and verify music scores."""

__version__ = "0.1.0a2"


def __getattr__(name: str):
    if name == "Project":  # the facade loads the core only when it is used
        from .interface.api import Project
        return Project
    raise AttributeError(name)
