"""Personal AI Assistant — clean rebuild (V1-V7 scope).

Local-first SQLite memory with a mock provider by default and OpenAI
support when configured. No safety restrictions are imposed by the package.
"""

from .assistant import Assistant, ChatResult
from .permissions import (
    Approval, ApprovalRequired, Decision, InvalidApproval, PermissionDenied,
    PermissionManager, Rule, is_sensitive_action,
)
from .supabase_permissions import SupabasePermissionManager
from .providers import MockProvider, OpenAIProvider, ProviderNotConfigured, get_provider
from .store import Memory, Store

__all__ = [
    "Approval",
    "ApprovalRequired",
    "InvalidApproval",
    "is_sensitive_action",
    "Assistant",
    "ChatResult",
    "Decision",
    "Memory",
    "MockProvider",
    "OpenAIProvider",
    "PermissionDenied",
    "PermissionManager",
    "SupabasePermissionManager",
    "ProviderNotConfigured",
    "Rule",
    "Store",
    "get_provider",
]

__version__ = "0.7.0"
