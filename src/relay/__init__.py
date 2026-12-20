"""Relay: getting a message from whoever said it to whoever cares, reliably.

Relay owns nothing about what the message means or what anyone does about it.
"""

from .client import Reject, Relay, RelayError, RemoteError
from .envelope import Envelope, Source, new_id
from .registry import Mode, Registry, ValidationFailed
from .subjects import Kind, Subject, SubjectError, matches, pattern

__version__ = "0.1.0"

__all__ = [
    "Envelope", "Kind", "Mode", "Registry", "Reject", "Relay", "RelayError", "RemoteError", "Source", "Subject",
    "SubjectError", "ValidationFailed", "matches", "new_id", "pattern", "__version__",
]
