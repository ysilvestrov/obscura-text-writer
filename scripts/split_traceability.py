"""Split the monolithic traceability matrix into one file per requirement (DOCS-TRACE).

    python scripts/split_traceability.py               # write docs/verification/traceability/<ID>.json, delete the monolith
    python scripts/split_traceability.py --replace     # same, over an existing directory (moving a branch, below)
    python scripts/split_traceability.py --check <ref> # write nothing; compare the directory with the monolith at <ref>

Every row goes to the file named by its `requirement` field, in its relative order from the monolith; the
file is {"version": 1, "scenarios": [...]} written as json.dumps(ensure_ascii=False, indent=2) plus a newline.
The whole input is checked before anything is written; on error the script exits 1 and writes nothing. It
never deletes a requirement file: --replace prints the files the monolith does not have and exits 2.

Moving a branch that still edits the monolith (spec 2026-12-08-traceability-split-design.md, §4). <S> is the
main commit that deleted docs/verification/traceability.json, <M> its parent (the last monolithic main):

1. git merge <M>                     — resolve monolith conflicts as usual.
2. git merge <S>                     — Git reports modify/delete for the monolith.
3. git checkout --ours docs/verification/traceability.json
   python scripts/split_traceability.py --replace
   git rm the files it prints, if any (the branch removed a requirement).
4. git rm --cached docs/verification/traceability.json
   git add -A docs/verification/traceability/
5. python scripts/check_docs.py, git status shows nothing unstaged under docs/verification/, commit.
"""
import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

if __package__ in (None,''):sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from scripts.check_docs import ID, MATRIX, MATRIX_DIR  # noqa: E402


class SplitError(Exception):
    pass


def load_monolith(text):
    """Rows of the monolith; SplitError unless the schema holds and every requirement is a valid file name."""
    data=json.loads(text)
    if not isinstance(data,dict) or type(data.get('version')) is not int or data.get('version')!=1 or not isinstance(data.get('scenarios'),list):
        raise SplitError('некоректна схема матриці')
    for number,row in enumerate(data['scenarios'],1):
        if not isinstance(row,dict):raise SplitError(f'рядок {number} не є об’єктом')
        requirement=row.get('requirement')
        # ID admits only upper case, so two valid names can never collide on a case-insensitive file system.
        if not isinstance(requirement,str) or not re.fullmatch(ID,requirement):raise SplitError(f'невідповідне ім’я вимоги: {requirement}')
    return data['scenarios']


def group(rows):
    groups={}
    for row in rows:groups.setdefault(row['requirement'],[]).append(row)
    return groups


def render(rows):
    return json.dumps({'version':1,'scenarios':rows},ensure_ascii=False,indent=2)+'\n'


def split(root,*,replace=False):
    """Write the directory from the monolith and delete the monolith; return the stale files left in place."""
    root=Path(root);monolith=root/MATRIX;folder=root/MATRIX_DIR
    if not monolith.is_file():raise SplitError(f'немає {MATRIX}')
    if folder.exists() and not replace:raise SplitError(f'{MATRIX_DIR}/ уже існує; для перенесення гілки — --replace')
    groups=group(load_monolith(monolith.read_text(encoding='utf-8-sig')))
    folder.mkdir(exist_ok=True)
    for requirement,rows in groups.items():(folder/f'{requirement}.json').write_bytes(render(rows).encode('utf-8'))
    monolith.unlink()
    return [f'{MATRIX_DIR}/{path.name}' for path in sorted(folder.glob('*.json')) if path.stem not in groups]


def verify(root,ref):
    """Compare the directory with the monolith at git <ref>; the summary line, or SplitError at the first difference."""
    root=Path(root)
    shown=subprocess.run(['git','show',f'{ref}:{MATRIX}'],cwd=root,capture_output=True)
    if shown.returncode:raise SplitError(f'немає {MATRIX} у {ref}')
    groups=group(load_monolith(shown.stdout.decode('utf-8-sig')))
    files={path.stem:path for path in (root/MATRIX_DIR).glob('*.json')}
    missing=sorted(set(groups)-set(files));extra=sorted(set(files)-set(groups))
    if missing:raise SplitError('немає файлів вимог: '+', '.join(missing))
    if extra:raise SplitError('зайві файли вимог: '+', '.join(extra))
    for requirement,rows in groups.items():
        if json.loads(files[requirement].read_text(encoding='utf-8-sig'))!={'version':1,'scenarios':rows}:
            raise SplitError(f'{requirement}: сценарії відрізняються від моноліту')
    return f'Каталог збігається з монолітом {ref}: вимог {len(groups)}, сценаріїв {sum(map(len,groups.values()))}.'


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__.split('\n',1)[0])
    parser.add_argument('--root',default=str(Path(__file__).resolve().parents[1]))
    parser.add_argument('--replace',action='store_true',help='write over an existing directory')
    parser.add_argument('--check',metavar='REF',help='compare the directory with the monolith at this git ref')
    args=parser.parse_args(argv)
    try:
        if args.check is not None:
            if not args.check.strip():raise SplitError('--check потребує непорожнього ref')
            print(verify(args.root,args.check));return 0
        stale=split(args.root,replace=args.replace)
    except (SplitError,ValueError,OSError) as exc:
        print(f'split_traceability: {exc}',file=sys.stderr);return 1
    if stale:
        print('Немає в моноліті, приберіть git rm:\n'+''.join(f'  {name}\n' for name in stale),end='');return 2
    return 0


if __name__=='__main__':sys.exit(main())
