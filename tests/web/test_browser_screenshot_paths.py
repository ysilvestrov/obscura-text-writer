"""Browser specs never overwrite committed files with screenshots.

Playwright runs from `frontend/`, so a literal screenshot path is resolved against it:
`../docs/images/brief-link-${…}.png` landed on the committed documentation images and every full
run left them modified. Screenshots go to `testInfo.outputPath(…)` (`frontend/test-results/`).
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
