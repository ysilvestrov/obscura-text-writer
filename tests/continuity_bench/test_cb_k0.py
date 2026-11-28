"""Task 7: K0, the whole series (or book by book) in one Claude request, no Obscura memory."""
import json

from continuity_bench.corpus import Book, Scene

ERR = 'Tom touched his smooth, unmarked cheek.'
FACT = 'Tom had a long scar on his left cheek.'


def scene(book, index, text):
    return Scene(book, index, f'{book}-{index:03d}', f'Chapter {index}', text, len(text.split()))


def book(key, order):
    return Book('s', key, key, 'u', 'h', order)


class Fake:
    def __init__(self, findings=None):
        from storygen.providers.models import ProviderSettings, RoleSettings
        self.settings = RoleSettings(provider=ProviderSettings(provider='anthropic', model='claude-sonnet-5-5',
                                                               response_mode='json_schema'))
        self.calls = []
        self.findings = findings if findings is not None else [
            {'error_quote': ERR, 'fact_scene': '', 'fact_quote': FACT, 'type': 'state', 'explanation': 'x'}]

    def call(self, stage, system, user, schema, label, *, fragments=None, salt='', settings=None):
        self.calls.append({'stage': stage, 'system': system, 'user': user, 'schema': schema, 'label': label,
                           'salt': salt, 'settings': settings})
        if stage == 'k0_summary':
            return 'SUMMARY ' + 'word ' * 3000
        return json.dumps({'findings': self.findings})


SCENES = [scene('b1', 1, FACT), scene('b1', 2, 'Tom walked to the mill in the rain.'), scene('b2', 1, ERR)]
BOOKS = [book('b1', 1), book('b2', 2)]


FILLER = 'The wind was cold and the road was long. ' * 375  # about 3000 words
BIG = [scene('b1', 1, FACT + ' ' + FILLER), scene('b1', 2, 'Tom walked to the mill in the rain.'),
       scene('b2', 1, ERR + ' ' + FILLER)]


def run(transport, **kw):
    from continuity_bench.k0 import run_k0
    info = {}
    out = run_k0(kw.pop('scenes', SCENES), BOOKS, transport, context_tokens=kw.pop('context_tokens', 1_000_000), repeat=1,
                 info=info, **kw)
    return out, info


def test_small_corpus_single_request():
    t = Fake()
    out, info = run(t)
    assert len(t.calls) == 1 and info['mode'] == 'series'
    user = t.calls[0]['user']
    assert '=== b1-001 ===' in user and '=== b2-001 ===' in user and FACT in user
    assert t.calls[0]['settings'].max_output_tokens == 32000
    assert 'r1' in t.calls[0]['label'] and 'repeat1' in t.calls[0]['salt']
    assert len(out) == 1 and out[0].scene == 'b2-001' and out[0].fact_scene == 'b1-001' and out[0].quotes_ok


def test_small_context_goes_book_by_book():
    t = Fake(findings=[])
    out, info = run(t, context_tokens=8000, scenes=BIG)
    stages = [c['stage'] for c in t.calls]
    assert info['mode'] == 'books' and stages == ['k0_check', 'k0_summary', 'k0_check']
    assert 'SUMMARY' in t.calls[2]['user'] and 'b2-001' in t.calls[2]['user'] and 'b1-001' not in t.calls[2]['user']
    summary = t.calls[2]['user'].split('PREVIOUS BOOKS\n\n', 1)[1].split('\n\nTHE BOOK TO CHECK', 1)[0]
    assert 1000 < len(summary.split()) <= 2000
    assert out == []


def test_unmatched_quote_not_ok():
    bad = [{'error_quote': 'a sentence nowhere in the book', 'fact_scene': 'b1-001', 'fact_quote': FACT,
            'type': 'state', 'explanation': 'x'}]
    out, _ = run(Fake(findings=bad))
    assert out[0].scene == '' and out[0].quotes_ok is False


def finding(err, fact):
    return {'error_quote': err, 'fact_scene': '', 'fact_quote': fact, 'type': 'state', 'explanation': 'x'}


def test_fact_after_error_not_ok():
    out, _ = run(Fake(findings=[finding(FACT, ERR)]))
    assert out[0].scene == 'b1-001' and out[0].fact_scene == 'b2-001' and out[0].quotes_ok is False


def test_same_scene_fact_must_precede_and_differ():
    from continuity_bench.k0 import run_k0
    one = [scene('b1', 1, f'{FACT} {ERR}')]
    for err, fact, ok in ((ERR, FACT, True), (FACT, ERR, False), (ERR, ERR, False)):
        out = run_k0(one, BOOKS[:1], Fake(findings=[finding(err, fact)]), context_tokens=10**6, repeat=1)
        assert out[0].quotes_ok is ok


def test_book_larger_than_context_raises():
    import pytest
    t = Fake()
    with pytest.raises(ValueError):
        run(t, context_tokens=100)  # the summary reserve alone exceeds 100
    assert t.calls == []


def test_empty_summary_retried_once_then_error():
    import pytest

    class EmptySummary(Fake):
        def call(self, stage, *a, **kw):
            if stage == 'k0_summary':
                self.calls.append({'stage': stage, 'salt': kw.get('salt')})
                return '  '
            return super().call(stage, *a, **kw)

    t = EmptySummary(findings=[])
    with pytest.raises(RuntimeError):
        run(t, context_tokens=8000, scenes=BIG)
    assert [c['stage'] for c in t.calls].count('k0_summary') == 2


def test_k0_prompt_states_the_same_quote_rules_as_the_check_prompt():
    """Final review I1(a): K0 is told the quote rules K1-K4 are told (length, fact earlier, not the error's words),
    so the 15-character attribution rule of quotes_ok does not handicap K0 alone."""
    from continuity_bench import check, k0
    from continuity_bench import run
    k0_prompt, check_prompt = k0.PROMPT_PATH.read_text(encoding='utf-8'), check.check_prompt()
    for rule in ('no paraphrase, no ellipses, no added words',
                 'at least 15 characters (three or more words)',
                 'The fact_quote must come before the error_quote in the story',
                 'never the same words as the error_quote'):
        assert rule in k0_prompt and rule in check_prompt
    assert run.k0_prompt_id().startswith('k0_en_v1@')
