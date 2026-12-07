"""Public local API for the the library ingestion-time comparison."""

from .dense import DenseEncoder
from .engine import BUDGET, Engine

__all__ = ["BUDGET", "DenseEncoder", "Engine"]
