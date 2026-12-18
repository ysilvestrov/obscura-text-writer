import hashlib
import codecs
import os
from pathlib import Path

from ..domain import StorageCorruption, new_id


_EXTENDED='\\\\?\\'
_EXTENDED_UNC='\\\\?\\UNC\\'


def _plain(path: str) -> str:
    """The path without the extended-length prefix (\\\\?\\, \\\\?\\UNC\\).

    Windows realpath keeps that prefix whenever its own second check (does the plain form name the same
    file?) meets a transient OS error (#504). The prefixed path names the same file, but is_relative_to
    would see it in another tree and call a stored file one outside the store.
    """
    if path.startswith(_EXTENDED_UNC):
        return '\\\\'+path[len(_EXTENDED_UNC):]
    if path.startswith(_EXTENDED):
        return path[len(_EXTENDED):]
    return path


def _resolved(path: Path) -> Path:
    """Path.resolve; the extended-length prefix goes only when realpath added it, never when the caller gave it."""
    resolved=path.resolve()
    if str(path).startswith(_EXTENDED):
        return resolved
    return Path(_plain(str(resolved)))


class FileStore:
    def __init__(self,root: Path):
        self.root=_resolved(root)

    def resolve(self,relative: str) -> Path:
        path=_resolved(self.root/relative)
        if not path.is_relative_to(self.root):
            raise StorageCorruption("Шлях поза сховищем")
        return path

    def write(self,relative: str,content: bytes):
        path=self.resolve(relative)
        path.parent.mkdir(parents=True,exist_ok=True)
        temporary=path.with_name(path.name+"."+new_id()+".tmp")
        with temporary.open("xb") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        temporary.replace(path)

    def read(self,relative: str,sha256: str) -> bytes:
        try:
            data=self.resolve(relative).read_bytes()
        except OSError as exc:
            raise StorageCorruption("Файл версії відсутній або недоступний") from exc
        if hashlib.sha256(data).hexdigest() != sha256:
            raise StorageCorruption("Вміст версії не відповідає збереженому hash")
        return data

    def open_partial(self, relative: str):
        """Create a new mutable partial; immutable versions still use write()."""
        path = self.resolve(relative)
        path.parent.mkdir(parents=True, exist_ok=True)
        return path.open('xb')

    def read_partial(self, relative: str) -> str:
        path = self.resolve(relative)
        if not path.exists():
            return ''
        # Concurrent append (or a crash) may leave only the first bytes of the
        # last character. Ignore that incomplete tail, not invalid inner bytes.
        return codecs.getincrementaldecoder('utf-8')().decode(path.read_bytes(), final=False)

