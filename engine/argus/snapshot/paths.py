"""Path admission for committed tree entries.

Supported profile: POSIX/Linux snapshot, UTF-8 paths, '/' separator only.
Distinct names that collide after NFC normalization plus case folding are
rejected rather than silently merged, so a snapshot stays portable to
case-insensitive consumers.
"""

import unicodedata

from argus.snapshot.errors import SnapshotError, SnapshotErrorCode

NAME_MAX_BYTES = 255
_GIT_ALIASES = frozenset({".git", "git~1"})


def _unsafe(detail: str) -> SnapshotError:
    return SnapshotError(SnapshotErrorCode.UNSAFE_ENTRY, detail)


def _is_git_alias(component: str) -> bool:
    folded = unicodedata.normalize("NFC", component).casefold()
    # Windows/NTFS strip trailing dots and spaces: '.git.' and '.git ' alias '.git'.
    return folded.rstrip(". ") in _GIT_ALIASES or folded in _GIT_ALIASES


def admit_path(raw: bytes, *, max_path_bytes: int, max_depth: int) -> str:
    """Return the validated relative path or raise ``unsafe_entry``."""
    if not raw:
        raise _unsafe("empty path")
    if len(raw) > max_path_bytes:
        raise SnapshotError(SnapshotErrorCode.LIMIT_EXCEEDED, "path length")
    try:
        path = raw.decode("utf-8", errors="strict")
    except UnicodeDecodeError:
        raise _unsafe("path is not valid UTF-8") from None
    if any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in path):
        raise _unsafe("control character in path")
    if "\\" in path:
        raise _unsafe("ambiguous separator in path")
    components = path.split("/")
    if len(components) > max_depth:
        raise SnapshotError(SnapshotErrorCode.LIMIT_EXCEEDED, "path depth")
    for component in components:
        if component in ("", ".", ".."):
            raise _unsafe("empty, current or parent path component")
        if len(component.encode("utf-8")) > NAME_MAX_BYTES:
            raise _unsafe("path component too long")
        if _is_git_alias(component):
            raise _unsafe("reserved .git path component")
    return path


def collision_key(path: str) -> str:
    return unicodedata.normalize("NFC", path).casefold()
