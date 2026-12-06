"""Windows protocol association and activation for onboarding chat links."""
import os
import sys

ASSOCF_IS_PROTOCOL = 0x1000
ASSOCSTR_FRIENDLYAPPNAME = 4


def _assoc_query(scheme: str) -> int:
    """`AssocQueryStringW` for the app that handles `scheme://`: 0 when one is registered (Claude from the Store too)."""
    import ctypes
    from ctypes import wintypes
    size = wintypes.DWORD(260)
    buffer = ctypes.create_unicode_buffer(260)
    result = ctypes.windll.shlwapi.AssocQueryStringW(ASSOCF_IS_PROTOCOL, ASSOCSTR_FRIENDLYAPPNAME, scheme, None, buffer,
                                                     ctypes.byref(size))
    return result & 0xFFFFFFFF


def registered(scheme: str, assoc=None, platform: str | None = None) -> bool:
    if (platform or sys.platform) != 'win32':
        return False
    try:
        return (assoc or _assoc_query)(scheme) == 0
    except OSError:
        return False


def open_link(url: str) -> None:
    os.startfile(url)  # noqa: S606 — URL built by the caller from a fixed protocol and encoded prompt
