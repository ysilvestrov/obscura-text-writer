"""Browser specs write screenshots only where the repository's `.gitignore` hides them.

Playwright resolves a literal screenshot path against the working directory: `frontend/` for the
usual run, so `../docs/images/brief-link-${…}.png` landed on the committed documentation images
and `docs/images/…` landed in `frontend/docs/images/`, which only the owner's local
`.git/info/exclude` hid (a fresh clone was left with untracked files after a full run); the root
of the working copy for the manual procedures run with `-c frontend/playwright.config.mjs`, so
`docs/images/core-review-${…}.png` overwrote the committed images there. Screenshots go to
`testInfo.outputPath(…)` (`frontend/test-results/` from either directory).
"""
import fnmatch
import posixpath
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SPECS = ROOT / 'tests' / 'web' / 'browser'
# The literal path of a screenshot call: `.screenshot({path:'…'})`, with any quote style.
SCREENSHOT_PATH = re.compile(r"""\.screenshot\(\{[^}]*?\bpath\s*:\s*[`'"]([^`'"]+)[`'"]""")


def tracked_targets(text, tracked):
    """Literal screenshot paths of a spec that resolve (from `frontend/`) onto a tracked file."""
    hits = []
    for literal in SCREENSHOT_PATH.findall(text):
        pattern = posixpath.normpath('frontend/' + re.sub(r'\$\{[^}]*\}', '*', literal))
        if fnmatch.filter(tracked, pattern):
            hits.append(literal)
    return hits


def unignored_targets(texts, root, cwd='frontend'):
    """Literal screenshot paths of each spec in `texts` (name → text) that do not resolve (from
    the directory `cwd` of the repository) to a path a `.gitignore` of the repository at `root`
    ignores; specs without such paths are left out.

    A tracked file, a path ignored only by `.git/info/exclude` or a global excludes file, a path a
    `!pattern` re-includes and a path outside the repository all count: each leaves `git status`
    of a fresh clone changed after a run. One `git check-ignore` call answers for every spec.
    """
    targets = {name: [(literal, posixpath.normpath(cwd + '/' + re.sub(r'\$\{[^}]*\}', 'x', literal)))
                      for literal in SCREENSHOT_PATH.findall(text)] for name, text in texts.items()}
    inside = sorted({path for pairs in targets.values() for _literal, path in pairs
                     if path != '..' and not path.startswith('../')})
    ignored = set()
    if inside:
        run = subprocess.run(['git', 'check-ignore', '-z', '-v', '-n', '--stdin'], cwd=root,
                             input=''.join(path + '\0' for path in inside), capture_output=True, text=True)
        assert run.returncode in (0, 1), run.stderr
        fields = run.stdout.split('\0')[:-1]
        for source, _line, pattern, path in zip(*[iter(fields)] * 4):
            source = source.replace('\\', '/')
            # Only a `.gitignore` inside the repository: a global excludes file reports an absolute path.
            if posixpath.basename(source) == '.gitignore' and not posixpath.isabs(source) and ':' not in source \
                    and not pattern.startswith('!'):
                ignored.add(path)
    offenders = {name: [literal for literal, path in pairs if path not in ignored] for name, pairs in targets.items()}
    return {name: literals for name, literals in offenders.items() if literals}


def test_no_browser_spec_screenshot_overwrites_a_tracked_file():
    tracked = subprocess.run(['git', 'ls-files'], cwd=ROOT, capture_output=True, text=True, check=True).stdout.splitlines()
    offenders = {spec.name: tracked_targets(spec.read_text(encoding='utf-8'), tracked) for spec in sorted(SPECS.glob('*.spec.mjs'))}
    assert {name: paths for name, paths in offenders.items() if paths} == {}


def test_tracked_targets_resolves_from_frontend_and_expands_templates():
    tracked = ['docs/images/brief-link-desktop.png', 'frontend/app.js', 'README.md']
    text = ("await a.screenshot({path:`../docs/images/brief-link-${test.info().project.name}.png`});\n"
            "await b.screenshot({path:'docs/images/brief-link-desktop.png',fullPage:true});\n"
            'await c.screenshot({fullPage:true,path:"app.js"});\n'
            "await d.screenshot({path:'docs/../../README.md'});\n"
            "await e.screenshot({path:testInfo.outputPath('x.png')});\n"
            "await f.screenshot();\n")
    assert tracked_targets(text, tracked) == ['../docs/images/brief-link-${test.info().project.name}.png', 'app.js', 'docs/../../README.md']


def test_tracked_targets_of_an_empty_spec_is_empty():
    assert tracked_targets('', ['README.md']) == []


def test_every_browser_spec_screenshot_lands_in_a_gitignored_path():
    texts = {spec.name: spec.read_text(encoding='utf-8') for spec in sorted(SPECS.glob('*.spec.mjs'))}
    assert unignored_targets(texts, ROOT) == {}


def test_every_browser_spec_screenshot_stays_inside_when_run_from_the_root():
    # #548: the manual procedures run Playwright from the root, where `../artifacts/` is outside the working copy.
    texts = {spec.name: spec.read_text(encoding='utf-8') for spec in sorted(SPECS.glob('*.spec.mjs'))}
    assert unignored_targets(texts, ROOT, cwd='.') == {}


def test_unignored_targets_from_the_root_counts_a_path_of_the_parent_directory(tmp_path):
    git(tmp_path, 'init', '-q')
    (tmp_path / '.gitignore').write_text('/artifacts/\n', encoding='utf-8')
    text = ("await a.screenshot({path:'../artifacts/a.png'});\n"
            "await b.screenshot({path:'artifacts/b.png'});\n")
    assert unignored_targets({'a.spec.mjs': text}, tmp_path, cwd='.') == {'a.spec.mjs': ['../artifacts/a.png']}
    assert unignored_targets({'a.spec.mjs': text}, tmp_path) == {'a.spec.mjs': ['artifacts/b.png']}


def git(repo, *args):
    subprocess.run(['git', *args], cwd=repo, check=True, capture_output=True)


def test_unignored_targets_counts_only_gitignore_rules(tmp_path):
    git(tmp_path, 'init', '-q')
    (tmp_path / '.gitignore').write_text('ignored/*\n!ignored/keep.png\n', encoding='utf-8')
    (tmp_path / '.git' / 'info' / 'exclude').write_text('excluded/\n', encoding='utf-8')
    (tmp_path / 'ignored').mkdir()
    (tmp_path / 'ignored' / 'tracked.png').write_bytes(b'png')
    git(tmp_path, 'add', '-f', 'ignored/tracked.png')
    text = ("await a.screenshot({path:`../ignored/a-${test.info().project.name}.png`});\n"
            "await b.screenshot({path:'../excluded/b.png',fullPage:true});\n"
            'await c.screenshot({fullPage:true,path:"../ignored/keep.png"});\n'
            "await d.screenshot({path:'../ignored/tracked.png'});\n"
            "await e.screenshot({path:`docs/images/e-${name}.png`});\n"
            "await f.screenshot({path:'../../outside.png'});\n"
            "await g.screenshot({path:testInfo.outputPath('g.png')});\n"
            "await h.screenshot();\n")
    other = "await page.screenshot({path:`../ignored/other-${name}.png`});\n"
    assert unignored_targets({'a.spec.mjs': text, 'b.spec.mjs': other}, tmp_path) == {
        'a.spec.mjs': ['../excluded/b.png', '../ignored/keep.png', '../ignored/tracked.png', 'docs/images/e-${name}.png', '../../outside.png']}


def test_unignored_targets_of_a_spec_without_screenshot_paths_is_empty():
    assert unignored_targets({'a.spec.mjs': "await page.screenshot({path:testInfo.outputPath('x.png')});\n", 'b.spec.mjs': ''}, ROOT) == {}
