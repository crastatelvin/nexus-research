"""NEXUS Research v3 — multi-agent research with verified evidence."""

from .config import Settings
from .models import ResearchRequest, ResearchResult, RunOptions

__all__ = ["Settings", "ResearchRequest", "ResearchResult", "RunOptions", "__version__"]
__version__ = "3.0.0"
