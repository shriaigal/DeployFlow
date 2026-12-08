"""Universal framework adapters package."""
from app.adapters.base import AdapterDetection, BaseFrameworkAdapter
from app.adapters.registry import AdapterRegistry, detect_project

__all__ = [
    "AdapterDetection",
    "BaseFrameworkAdapter",
    "AdapterRegistry",
    "detect_project",
]
