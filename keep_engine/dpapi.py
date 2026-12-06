"""Windows DPAPI encryption (CryptProtectData), bound to the current Windows user.

Only the same Windows user account on the same machine can decrypt the data.
On non-Windows systems (development and tests only) data is stored with a
plain marker so it is obvious that it is NOT encrypted.
"""
from __future__ import annotations

import sys

MAGIC_DPAPI = b"KENG1D"   # encrypted with DPAPI
MAGIC_PLAIN = b"KENG1P"   # development fallback, not encrypted

# Extra entropy ties the blobs to this app, so another app running as the same
# user cannot decrypt them just by calling CryptUnprotectData on the file.
_ENTROPY = b"KeepEngine/notes/v1"

if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes

    class _DATA_BLOB(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    _crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    _CryptProtectData = _crypt32.CryptProtectData
    _CryptProtectData.argtypes = [
        ctypes.POINTER(_DATA_BLOB), wintypes.LPCWSTR, ctypes.POINTER(_DATA_BLOB),
        ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(_DATA_BLOB),
    ]
    _CryptProtectData.restype = wintypes.BOOL

    _CryptUnprotectData = _crypt32.CryptUnprotectData
    _CryptUnprotectData.argtypes = [
        ctypes.POINTER(_DATA_BLOB), ctypes.POINTER(wintypes.LPWSTR), ctypes.POINTER(_DATA_BLOB),
        ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(_DATA_BLOB),
    ]
    _CryptUnprotectData.restype = wintypes.BOOL

    _LocalFree = _kernel32.LocalFree
    _LocalFree.argtypes = [ctypes.c_void_p]
    _LocalFree.restype = ctypes.c_void_p

    _CRYPTPROTECT_UI_FORBIDDEN = 0x1

    def _blob(data: bytes):
        buf = ctypes.create_string_buffer(data, len(data))
        return _DATA_BLOB(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char))), buf

    def _protect(data: bytes) -> bytes:
        inp, _k1 = _blob(data)
        ent, _k2 = _blob(_ENTROPY)
        out = _DATA_BLOB()
        if not _CryptProtectData(ctypes.byref(inp), None, ctypes.byref(ent), None, None,
                                 _CRYPTPROTECT_UI_FORBIDDEN, ctypes.byref(out)):
            raise OSError(ctypes.get_last_error(), "CryptProtectData failed")
        try:
            return ctypes.string_at(out.pbData, out.cbData)
        finally:
            _LocalFree(out.pbData)

    def _unprotect(data: bytes) -> bytes:
        inp, _k1 = _blob(data)
        ent, _k2 = _blob(_ENTROPY)
        out = _DATA_BLOB()
        if not _CryptUnprotectData(ctypes.byref(inp), None, ctypes.byref(ent), None, None,
                                   _CRYPTPROTECT_UI_FORBIDDEN, ctypes.byref(out)):
            raise OSError(ctypes.get_last_error(), "CryptUnprotectData failed")
        try:
            return ctypes.string_at(out.pbData, out.cbData)
        finally:
            _LocalFree(out.pbData)

    ENCRYPTION_AVAILABLE = True
else:
    ENCRYPTION_AVAILABLE = False


def encrypt(data: bytes) -> bytes:
    if ENCRYPTION_AVAILABLE:
        return MAGIC_DPAPI + _protect(data)
    return MAGIC_PLAIN + data


def decrypt(blob: bytes) -> bytes:
    if blob.startswith(MAGIC_DPAPI):
        if not ENCRYPTION_AVAILABLE:
            raise OSError("This file is DPAPI-encrypted and can only be read on Windows")
        return _unprotect(blob[len(MAGIC_DPAPI):])
    if blob.startswith(MAGIC_PLAIN):
        return blob[len(MAGIC_PLAIN):]
    raise ValueError("Unknown file format")
