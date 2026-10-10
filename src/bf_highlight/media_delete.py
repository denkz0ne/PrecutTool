from __future__ import annotations

import ctypes
import os
import sqlite3
import time
from pathlib import Path


class SHFILEOPSTRUCTW(ctypes.Structure):
    _fields_ = [
        ("hwnd", ctypes.c_void_p),
        ("wFunc", ctypes.c_uint),
        ("pFrom", ctypes.c_wchar_p),
        ("pTo", ctypes.c_wchar_p),
        ("fFlags", ctypes.c_ushort),
        ("fAnyOperationsAborted", ctypes.c_int),
        ("hNameMappings", ctypes.c_void_p),
        ("lpszProgressTitle", ctypes.c_wchar_p),
    ]


def _inside_any_source(path: Path, roots: list[Path]) -> bool:
    resolved = path.resolve()
    for root in roots:
        try:
            resolved.relative_to(root.resolve())
            return True
        except ValueError:
            continue
    return False


def assert_video_delete_allowed(conn: sqlite3.Connection, video_id: int, source_roots: list[Path]) -> Path:
    row = conn.execute("SELECT path FROM videos WHERE id = ?", (video_id,)).fetchone()
    if not row:
        raise ValueError("Video is not in the media library.")
    path = Path(row["path"])
    if not path.exists():
        raise ValueError(f"Source file is missing: {path}")
    if not _inside_any_source(path, source_roots):
        raise ValueError("Video is outside configured source folders.")
    return path


def _shell_recycle_bin_operation(path: Path) -> tuple[int, int]:
    fo_delete = 0x0003
    fof_allowundo = 0x0040
    fof_noconfirmation = 0x0010
    fof_noerrorui = 0x0400
    fof_silent = 0x0004
    operation = SHFILEOPSTRUCTW()
    operation.wFunc = fo_delete
    operation.pFrom = str(path.resolve()) + "\0\0"
    operation.fFlags = fof_allowundo | fof_noconfirmation | fof_noerrorui | fof_silent
    ctypes.windll.shell32.SHFileOperationW.argtypes = [ctypes.POINTER(SHFILEOPSTRUCTW)]
    ctypes.windll.shell32.SHFileOperationW.restype = ctypes.c_int
    result = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(operation))
    return int(result), int(operation.fAnyOperationsAborted)


def send_to_recycle_bin(path: Path, attempts: int = 4, retry_delay_seconds: float = 0.5) -> None:
    if os.name != "nt":
        raise RuntimeError("Recycle Bin deletion is only implemented on Windows.")

    for attempt in range(attempts):
        result, aborted = _shell_recycle_bin_operation(path)
        if result == 0 and not aborted:
            return
        if result == 32 and not aborted and attempt + 1 < attempts:
            time.sleep(retry_delay_seconds * (attempt + 1))
            continue
        raise RuntimeError(f"Could not move file to Recycle Bin: {path} (result={result}, aborted={aborted})")
