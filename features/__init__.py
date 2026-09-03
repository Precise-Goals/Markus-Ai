"""
Markus Features Package
=======================
"""

from features.deep_listening import DeepListeningManager
from features.greetings import (
    EXIT_PHRASES,
    get_dynamic_greeting,
    get_fallback_greeting,
    get_farewell_message,
    is_exit_command,
)

__all__ = [
    "DeepListeningManager",
    "get_dynamic_greeting",
    "get_fallback_greeting",
    "is_exit_command",
    "get_farewell_message",
    "EXIT_PHRASES",
]
