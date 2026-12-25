from pathlib import Path

STATIC = Path(__file__).resolve().parents[2] / 'src/storygen/web/static'


def rule(css, selector):
    return css.split(selector + ' {', 1)[1].split('}', 1)[0]


def test_wrapped_primary_button_stays_on_the_right_on_desktop():
    """A long primary label wraps to its own line; on desktop it keeps to the right edge under Save, not the left."""
    css = (STATIC / 'app.css').read_text(encoding='utf-8')
    assert 'margin-left: auto' in rule(css, '.workspace-primary-wrap')
    mobile = css[css.index('@media(max-width: 720px)'):]
    assert 'margin-left: 0' in rule(mobile, '  .workspace-primary-wrap')  # phones keep the full-width left button


def test_material_label_keeps_a_few_letters_to_hover():
    """R20-WORKSPACE: on a narrow toolbar the label is cut, never squeezed to an unreachable 1 px."""
    css = (STATIC / 'app.css').read_text(encoding='utf-8')
    assert 'min-width: 3em' in rule(css, '.workspace-sticky .material-label')


def test_ai_involvement_radio_sits_in_a_row_with_its_caption():
    """R16-META-S04: each radio of «Участь ШІ» is on one line with its caption, not a full-width input above it."""
    css = (STATIC / 'app.css').read_text(encoding='utf-8')
    row = rule(css, '#publication-ai-involvement .checkbox')
    assert ('display: flex' in row, 'align-items: center' in row) == (True, True)
    assert 'width: auto' in rule(css, '#publication-ai-involvement .checkbox input')


TOOLBAR_ICONS = ['save', 'refresh-cw', 'list-ordered', 'clipboard-list', 'feather', 'list-tree', 'sparkles', 'file-check-2',
                 'wand-sparkles', 'spell-check', 'file-pen-line', 'ghost', 'check-check', 'brain', 'arrow-left', 'arrow-right', 'book-up-2',
                 'x', 'check', 'pencil']


def test_toolbar_icon_classes_point_at_shipped_files():
    """R20-WORKSPACE-ICONS: every toolbar icon class names a stroke SVG that ships in static/icons."""
    css = (STATIC / 'app.css').read_text(encoding='utf-8')
    for name in TOOLBAR_ICONS:
        assert f'.icon-{name} {{ --icon: url(/static/icons/{name}.svg); }}' in css, name
        svg = (STATIC / 'icons' / f'{name}.svg').read_text(encoding='utf-8')
        assert ('viewBox="0 0 24 24"' in svg, 'stroke="currentColor"' in svg, '<script' in svg) == (True, True, False), name


def test_unsaved_dot_sits_on_the_primary_button():
    """R20-WORKSPACE-ICONS: «Зберегти й …» is a dot in the primary button's corner, not words."""
    css = (STATIC / 'app.css').read_text(encoding='utf-8')
    dot = rule(css, '#workspace-primary.has-unsaved::after')
    assert ('position: absolute' in dot, 'border-radius: 50%' in dot, 'var(--unsaved-dot)' in dot) == (True, True, True)
