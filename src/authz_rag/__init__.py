"""Authorization-integrity layer for multi-tenant RAG."""
from .config import Settings
from .models import AclEntry, AuthzUnavailable, Decision, Reason, Subject
from .system import System, build_system

__all__ = ["Settings", "AclEntry", "AuthzUnavailable", "Decision", "Reason", "Subject", "System", "build_system"]
__version__ = "0.1.0"
