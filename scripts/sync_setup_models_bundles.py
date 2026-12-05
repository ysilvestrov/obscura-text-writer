"""ONBOARDING-BUNDLES (spec 2026-12-05 §8): write the OpenRouter table of the setup-models skill from the app's bundle file.

The skill ships as its own ZIP and cannot read the app's files, so its table is generated: `--check` only compares and
exits 1 when the table differs from the bundle file."""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

from storygen.onboarding.bundles import load_bundles  # noqa: E402

RECIPES = ROOT / 'integrations' / 'claude' / 'obscura' / 'skills' / 'setup-models' / 'references' / 'recipes.md'
BEGIN, END = '<!-- bundles:begin -->', '<!-- bundles:end -->'
LABELS = {'cheap': 'Cheap', 'balanced': 'Balanced', 'best': 'Quality'}


def table() -> str:
    data = load_bundles()
    lines = [BEGIN,
             f'## Normal rating — OpenRouter (`OPENROUTER_API_KEY`), the app\'s built-in bundles, checked {data.checked}',
             '',
             'Generated from `src/storygen/onboarding/resources/openrouter_bundles.json` by `scripts/sync_setup_models_bundles.py`: '
             'the first candidate of each role, the model the app\'s first-run wizard picks when it is available. '
             'Do not edit by hand.',
             '',
             '| Budget | planner | writer | editor | memory |',
             '|---|---|---|---|---|']
    for bundle in data.bundles:
        cells = []
        for role in ('planner', 'writer', 'editor', 'memory'):
            first = bundle.roles[role][0]
            cells.append(f'`{first.model}`' + (f' (reasoning `{first.reasoning}`)' if first.reasoning else ''))
        lines.append(f'| {LABELS[bundle.id]} | ' + ' | '.join(cells) + ' |')
    lines.append(END)
    return '\n'.join(lines)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    text = RECIPES.read_text(encoding='utf-8')
    if BEGIN not in text or END not in text:
        print(f'{RECIPES}: немає маркерів {BEGIN} / {END}')
        return 1
    head, rest = text.split(BEGIN, 1)
    _, tail = rest.split(END, 1)
    new = head + table() + tail
    if args.check:
        if new != text:
            print('Таблиця OpenRouter у recipes.md не збігається з файлом комплектів: запустіть scripts/sync_setup_models_bundles.py')
            return 1
        return 0
    RECIPES.write_text(new, encoding='utf-8', newline='\n')
    return 0


if __name__ == '__main__':
    sys.exit(main())
