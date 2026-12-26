"""clefcore: write, edit, version and verify music scores."""

from typing import TYPE_CHECKING

__version__ = "0.4.0b1"
__all__ = ["ClefcoreError", "Project", "Tools", "__version__"]

if TYPE_CHECKING:  # a type checker sees these names, and no others
    from .interface.api import Project
    from .interface.ops import ClefcoreError
    from .interface.tools import Tools
else:
    def __getattr__(name: str):
        if name == "Project":  # the facade loads the core only when it is used
            from .interface.api import Project
            return Project
        if name == "ClefcoreError":
            from .interface.ops import ClefcoreError
            return ClefcoreError
        if name == "Tools":
            from .interface.tools import Tools
            return Tools
        raise AttributeError(f"module 'clefcore' has no attribute {name!r}")
