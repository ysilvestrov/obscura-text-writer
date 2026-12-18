"""RUNTIME-001-S03: every path resolution in storygen goes through storygen.paths (#504).

A bare .resolve() or realpath() would bring back realpath's \\\\?\\ prefix after a transient OS error.
"""
import re
from pathlib import Path

PACKAGE = Path(__file__).resolve().parents[1] / 'src' / 'storygen'
# Path.resolve() takes no argument but strict; FileStore.resolve(relative) is another method.
BARE = re.compile(r'\.resolve\((?:\s*strict\s*=[^)]*)?\)|realpath\(')


def test_no_bare_path_resolution_outside_the_paths_module():
    found = [f'{path.relative_to(PACKAGE).as_posix()}:{number}'
             for path in sorted(PACKAGE.rglob('*.py')) if path.name != 'paths.py' or path.parent != PACKAGE
             for number, line in enumerate(path.read_text(encoding='utf-8').splitlines(), 1) if BARE.search(line)]
    assert found == []
