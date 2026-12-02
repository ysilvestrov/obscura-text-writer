"""K1f: the stable-facts pass of PR #373 as an overlay on the K1 journal (spec 2026-11-30-memory-pass-bench, no network)."""
import json

import pytest

from storygen.providers.models import ProviderSettings, RoleSettings

from tests.continuity_bench.test_cb_inputs import BOOKS, FakeTransport, build, two_book_scenes  # noqa: F401

PASS_FACTS = ('Pass fact one: the brooch is amethyst.', 'Pass fact two: Green Gables stands near Avonlea.')


def pass_reply(fragments, scene_tag=''):
    """A valid v5 answer of the pass: two facts.add and one timeline.add (the pass must drop the timeline record)."""
    bounds = json.loads(fragments['memory_schema_bounds'])
    first = bounds['fragment_ids'][0]
    core = {cid: {name: {'status': 'unchanged', 'text': '', 'evidence_ids': [], 'reason': ''} for name in names}
            for cid, names in bounds['tracked'].items()}
    threads = {claim: {'status': 'open', 'resolution': '', 'evidence_ids': []} for claim in bounds['threads']}
    reply = {'schema_version': 4, 'core': core, 'threads': threads,
             'facts': {'add': [{'text': f'{t}{scene_tag}', 'evidence_ids': [first]} for t in PASS_FACTS]},
             'character_states': {'add': [], 'update': [], 'retire': []},
             'open_threads': {'add': []}, 'timeline': {'add': [{'text': 'A pass timeline record.', 'evidence_ids': [first]}]}}
    from tests.memory.wire_helpers import v4_to_v5
    return v4_to_v5(json.dumps(reply)) if fragments.get('memory_wire_version') == '5' else json.dumps(reply)


class PassTransport(FakeTransport):
    def __init__(self, model='claude-sonnet-5-5', broken=False):
        super().__init__()
        self.settings = RoleSettings(provider=ProviderSettings(provider='anthropic', model=model,
                                                               response_mode='json_schema'))
        self.model, self.effort, self.broken = model, 'medium', broken

    def call(self, stage, system, user, schema, label, *, fragments=None, salt='', settings=None):
        self.calls += 1
        self.requests.append({'stage': stage, 'system': system, 'user': user, 'fragments': dict(fragments or {}),
                              'label': label, 'salt': salt})
        assert stage == 'memory' and label.startswith('pass:')
        if self.broken:
            return '{not json'
        return pass_reply(fragments, f' ({label[5:]})')


def k1f(scenes, transport=None, pass_transport=None):
    return build(scenes, BOOKS, 'K1f', transport or FakeTransport(), cast=None, bible=None, patches=[],
                 pass_transport=pass_transport or PassTransport())


def test_pass_id_matches_pr373():
    from continuity_bench.fact_pass import pass_id
    assert pass_id() == '7e947b99ce99'


def test_k1f_memory_requests_equal_k1(two_book_scenes):
    main_k1, main_k1f = FakeTransport(), FakeTransport()
    build(two_book_scenes, BOOKS, 'K1', main_k1, cast=None, bible=None, patches=[])
    k1f(two_book_scenes, main_k1f)
    assert [(r['system'], r['user']) for r in main_k1f.requests] == [(r['system'], r['user']) for r in main_k1.requests]


def test_k1f_overlay_keeps_only_pass_facts(two_book_scenes):
    k1 = build(two_book_scenes, BOOKS, 'K1', FakeTransport(), cast=None, bible=None, patches=[])
    built = k1f(two_book_scenes)
    for s in two_book_scenes:
        texts = [e.text for e in built.journals[s.id].events]
        assert all(any(t.startswith(p) and s.id in t for t in texts) for p in PASS_FACTS)
        assert 'A pass timeline record.' not in texts
        assert {e.claim_id for e in k1.journals[s.id].events} <= {e.claim_id for e in built.journals[s.id].events}
    assert built.stats['pass_calls'] == 2 and built.stats['pass_failed'] == []


def test_k1f_pass_sees_overlay_and_crosses_books(two_book_scenes):
    passer = PassTransport()
    built = k1f(two_book_scenes, pass_transport=passer)
    first, second = two_book_scenes[0].id, two_book_scenes[1].id
    assert f'{PASS_FACTS[0]} ({first})' not in passer.requests[0]['user']
    assert f'{PASS_FACTS[0]} ({first})' in passer.requests[1]['user']
    assert any(e.text == f'{PASS_FACTS[0]} ({first})' for e in built.journals[second].events)


def test_k1f_pass_failure_leaves_scene_without_records(two_book_scenes):
    k1 = build(two_book_scenes, BOOKS, 'K1', FakeTransport(), cast=None, bible=None, patches=[])
    built = k1f(two_book_scenes, pass_transport=PassTransport(broken=True))
    assert built.stats['pass_failed'] == [s.id for s in two_book_scenes]
    for s in two_book_scenes:
        assert [e.claim_id for e in built.journals[s.id].events] == [e.claim_id for e in k1.journals[s.id].events]


def test_k1f_requires_pass_transport(two_book_scenes):
    with pytest.raises(ValueError):
        build(two_book_scenes, BOOKS, 'K1f', FakeTransport(), cast=None, bible=None, patches=[])


def test_k1f_hash_covers_pass_model(two_book_scenes):
    from continuity_bench import mirror
    from continuity_bench.inputs import prompt_hash
    t = FakeTransport()
    role = mirror.memory_role(t.settings.provider)

    def h(config, passer):
        return prompt_hash(two_book_scenes, BOOKS, config, t, role, cast=None, bible=None, patches=[], pass_transport=passer)

    assert h('K1f', PassTransport('claude-sonnet-5-5')) != h('K1f', PassTransport('claude-opus-5-5'))
    assert h('K1', PassTransport('claude-sonnet-5-5')) == h('K1', None)


class CutPassTransport(PassTransport):
    def call(self, stage, system, user, schema, label, **kw):
        from continuity_bench.transport import TransportError
        self.calls += 1
        raise TransportError('output_limit', 'finish length')


def test_k1f_cut_pass_answer_leaves_scene_without_records_and_no_retry(two_book_scenes):
    passer = CutPassTransport()
    built = k1f(two_book_scenes, pass_transport=passer)
    assert built.stats['pass_failed'] == [s.id for s in two_book_scenes]
    assert passer.calls == len(two_book_scenes)


class RejectSecond(FakeTransport):
    """Every memory answer of the book-2 scene is invalid (as Haiku leaving threads empty on anne2-022)."""

    def call(self, stage, system, user, schema, label, *, fragments=None, salt='', settings=None):
        if stage == 'memory' and label == 'memory:b2-001':
            self.calls += 1
            return '{"schema_version": 4}'
        return super().call(stage, system, user, schema, label, fragments=fragments, salt=salt, settings=settings)


def test_memory_failure_stops_by_default(two_book_scenes):
    with pytest.raises(RuntimeError, match='b2-001'):
        build(two_book_scenes, BOOKS, 'K1', RejectSecond(), cast=None, bible=None, patches=[])


@pytest.mark.parametrize('config', ['K1', 'K1f'])
def test_memory_failure_keep_past_leaves_the_scene_without_update(two_book_scenes, config):
    extra = {'pass_transport': PassTransport()} if config == 'K1f' else {}
    built = build(two_book_scenes, BOOKS, config, RejectSecond(), cast=None, bible=None, patches=[],
                  memory_failure='keep-past', **extra)
    assert built.stats['memory_failed'] == ['b2-001']
    k1_claims = {e.claim_id for e in built.journals['b1-001'].events if not e.text.startswith('Pass fact')}
    assert k1_claims <= {e.claim_id for e in built.journals['b2-001'].events}


def test_memory_failure_policy_is_in_the_build_hash(two_book_scenes):
    from continuity_bench import mirror
    from continuity_bench.inputs import prompt_hash
    t = FakeTransport()
    role = mirror.memory_role(t.settings.provider)
    h = lambda policy: prompt_hash(two_book_scenes, BOOKS, 'K1', t, role, cast=None, bible=None, patches=[],  # noqa: E731
                                   memory_failure=policy)
    assert h('stop') != h('keep-past')


def test_k1f_keep_past_mid_book_scene_then_next_scene_stays_valid():
    from tests.continuity_bench.test_cb_inputs import B1_TEXT, scene

    class RejectMiddle(FakeTransport):
        def call(self, stage, system, user, schema, label, *, fragments=None, salt='', settings=None):
            if stage == 'memory' and label == 'memory:b1-002':
                self.calls += 1
                return '{"schema_version": 4}'
            return super().call(stage, system, user, schema, label, fragments=fragments, salt=salt, settings=settings)

    scenes = [scene('b1', 1, B1_TEXT), scene('b1', 2, B1_TEXT.replace('June', 'July')),
              scene('b1', 3, B1_TEXT.replace('June', 'August'))]
    built = build(scenes, BOOKS[:1], 'K1f', RejectMiddle(), cast=None, bible=None, patches=[],
                  memory_failure='keep-past', pass_transport=PassTransport())
    assert built.stats['memory_failed'] == ['b1-002']
    assert any(e.text.endswith('(b1-002)') for e in built.journals['b1-003'].events)


@pytest.mark.req('MEMORY-FACTS')
def test_english_pass_is_the_bench_pass():
    from continuity_bench import fact_pass as bench
    from storygen.language import load_prompt
    from storygen.memory.facts_pass import pass_id, pass_system
    assert pass_id('en') == bench.pass_id() == '7e947b99ce99'
    base = load_prompt('memory_delta_v5', 'en')
    assert pass_system(base, 'en') == bench.pass_system(base)


@pytest.mark.req('MEMORY-FACTS')
def test_kept_facts_equals_the_bench():
    from continuity_bench.fact_pass import kept_facts as bench
    from storygen.memory.facts_pass import kept_facts
    from storygen.memory.journal import _add_event
    def add(text, category='facts'):
        return {'category': category, 'text': text}
    data = {'add': [add('A'), add('B', 'timeline'), add('C'), add('C')]}
    events = [_add_event(c, t, 'p2', 'Том', n) for n, (c, t) in enumerate(
        [('facts', 'A'), ('timeline', 'B'), ('facts', 'B'), ('facts', 'C'), ('facts', 'C'), ('facts', 'C')])]
    assert kept_facts(events, data) == bench(events, json.dumps(data))


@pytest.mark.parametrize('narrowed', [False, True], ids=['full', 'narrowed'])
@pytest.mark.req('MEMORY-FACTS')
def test_request_equals_the_bench_pass(tmp_path, narrowed):
    """The body of the pass over the second scene equals the stand's, but for the output cap."""
    from continuity_bench import fact_pass, mirror
    from storygen.generation.context import build_context
    from storygen.generation.facts_context import build_facts_context
    from storygen.memory.facts_overlay import facts_overlay
    from storygen.memory.journal import load_memory
    from storygen.memory.series_start import source_number
    from storygen.providers.requests import generation_request
    from storygen.storage.memory_facts import lineage_facts
    from tests.continuity_bench.test_cb_inputs import B1_TEXT, memory_reply, product_book, save_product_memory
    from tests.storage.test_memory_facts_store import layer
    texts = [B1_TEXT, 'Anne Shirley found the brooch on Monday.\n\nMarilla said nothing.']
    role = mirror.memory_role(ProviderSettings(provider='anthropic', model='claude-haiku-5-5', response_mode='json_schema'))
    repo, story, (first, second) = product_book(tmp_path, texts, role)
    bundle = build_context(repo, first.id, 'memory', role)
    save_product_memory(repo, story, first.id, bundle, memory_reply(bundle.fragments, rich=True))
    layer(repo, first, rows=[(f'Layer fact {n}: ' + 'a long thing about somebody else. ' * 8, texts[0].split('.')[0]) for n in range(40)])
    view = repo.context_view(story.id)
    story, scenes = view.get_story(story.id), view.list_scenes(story.id)
    past = facts_overlay(view, load_memory(repo.read_text(scenes[0].heads['memory'])), lineage_facts(view, story, scenes, scenes[1]))
    assert len(past.events) > 40
    stand = mirror.BookState(story=story, scenes=scenes, cards=[], locations={})
    numbers = {id: source_number(view.get_version(id), {s.id: s.position + 1 for s in scenes}) for id in past.source_prose_ids}
    full = mirror.memory_request(role, stand, scenes[1], past, texts[1], numbers)
    if narrowed:
        role = role.model_copy(update={'max_input_chars': len(full.system) + len(full.user) - 100})
    request = mirror.memory_request(role, stand, scenes[1], past, texts[1], numbers)
    product = build_facts_context(repo, second.id, role.model_copy(update={'max_output_tokens': 4000}))
    assert not isinstance(product, str), product
    assert ('narrow' in product.memory_metrics) == narrowed == (request.user != full.user)
    body = generation_request('memory', role, fact_pass.pass_system(request.system), request.user, request.fragments)
    assert {**product.api_request, 'max_tokens': body['max_tokens']} == body
