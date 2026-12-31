"""Which files a reply may have (CM-M2, FR-1537; specs/023 contracts/sending.md U3, D-CM-65). Pure.

All limits are Meta's. A file is what its first bytes say, and its ending must say the same: a
program that is named `.pdf` is none. The panel asks the same (`App\\Support\\ReplyFile`), and
`tests/fixtures/meta/reply_files.json` holds both to it.
"""

from __future__ import annotations

import codecs
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Literal

MB = 1024 * 1024
_ZIP = (b"PK\x03\x04",)
_OLE = (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1",)
_OFFICE = "application/vnd.openxmlformats-officedocument"


@dataclass(frozen=True)
class FileKind:
    """`starts` is empty for plain text, which is told by all of it."""

    mime_type: str
    endings: tuple[str, ...]
    starts: tuple[bytes, ...]
    most_bytes: int = 100 * MB
    shown_as: Literal["image", "document"] = "document"


KINDS: dict[str, FileKind] = {
    kind.mime_type: kind
    for kind in (
        FileKind("image/jpeg", ("jpg", "jpeg"), (b"\xff\xd8\xff",), 5 * MB, "image"),
        FileKind("image/png", ("png",), (b"\x89PNG\r\n\x1a\n",), 5 * MB, "image"),
        FileKind("application/pdf", ("pdf",), (b"%PDF-",)),
        FileKind(f"{_OFFICE}.wordprocessingml.document", ("docx",), _ZIP),
        FileKind(f"{_OFFICE}.spreadsheetml.sheet", ("xlsx",), _ZIP),
        FileKind(f"{_OFFICE}.presentationml.presentation", ("pptx",), _ZIP),
        FileKind("application/msword", ("doc",), _OLE),
        FileKind("application/vnd.ms-excel", ("xls",), _OLE),
        FileKind("application/vnd.ms-powerpoint", ("ppt",), _OLE),
        FileKind("text/plain", ("txt",), ()),
    )
}


def allowed(mime_type: str | None, name: str | None, size: int, pieces: Iterable[bytes]) -> bool:
    """Reads only as much of the file as it needs. An empty file is none: Meta refuses it too."""
    kind = KINDS.get(mime_type or "")
    if kind is None or not 0 < size <= kind.most_bytes:
        return False
    if (name or "").rpartition(".")[2].lower() not in kind.endings:
        return False
    return _is_text(pieces) if not kind.starts else _starts(pieces, kind.starts)


def _starts(pieces: Iterable[bytes], signs: tuple[bytes, ...]) -> bool:
    longest = max(map(len, signs))
    head = b""
    for piece in pieces:
        head += piece[:longest]
        if len(head) >= longest:
            break
    return head.startswith(signs)


def _is_text(pieces: Iterable[bytes]) -> bool:
    reader = codecs.getincrementaldecoder("utf-8")()
    try:
        for piece in pieces:
            if b"\0" in piece:
                return False
            reader.decode(piece)
        reader.decode(b"", final=True)
    except UnicodeDecodeError:
        return False
    return True
