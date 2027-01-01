"""Relay: how the pieces reach each other, with events on NATS and requests over HTTP.

Relay owns nothing about what is said, or what anyone does about it.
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
