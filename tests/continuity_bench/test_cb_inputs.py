"""Task 4: inputs K1–K4 on the product memory stage and the product character extraction (no network)."""
import json
from decimal import Decimal

import pytest

from continuity_bench.corpus import Book, Scene
from continuity_bench.ledger import Ledger, Price
from continuity_bench.patches import Patch

from storygen.providers.models import ProviderSettings, RoleSettings

BOOKS = [Book('ser', 'b1', 'Book One', 'https://example.invalid/1', '0' * 64, 1),
         Book('ser', 'b2', 'Book Two', 'https://example.invalid/2', '0' * 64, 2)]

B1_TEXT = ('Anne Shirley came to Green Gables in June.\n\n'
           'Marilla Cuthbert wanted a boy, and Anne had red hair.\n\n'
           'The brooch was lost on Sunday.')
B2_TEXT = ('Anne Shirley left Green Gables for Queens.\n\n'
           'Marilla wrote to her every week.\n\n'
           'The red hair had turned auburn.')


def scene(book, index, text, title='Chapter'):
    return Scene(book, index, f'{book}-{index:03d}', f'{title} {index}', text, len(text.split()))


@pytest.fixture
def two_book_scenes():
    return [scene('b1', 1, B1_TEXT), scene('b2', 1, B2_TEXT)]


@pytest.fixture
def patch_between():
    return Patch('p1', 'b2', 'had turned auburn', 'had turned black', 'traits', 'between', 'b1', 'Anne had red hair', '')


# ---------------------------------------------------------------- fake model answers

def memory_reply(fragments, rich=False):
    """A valid answer in the captured wire (v5 for the built-in prompt) for the captured bounds: one fact (a richer set
    with `rich`), every core slot unchanged, every thread left open."""
    bounds = json.loads(fragments['memory_schema_bounds'])
    first = bounds['fragment_ids'][0]
    core = {cid: {name: {'status': 'unchanged', 'text': '', 'evidence_ids': [], 'reason': ''} for name in names}
            for cid, names in bounds['tracked'].items()}
    threads = {claim: {'status': 'open', 'resolution': '', 'evidence_ids': []} for claim in bounds['threads']}
    reply = {'schema_version': 4, 'core': core, 'threads': threads,
             'facts': {'add': [{'text': 'A fact of the scene.', 'evidence_ids': [first]}]},
             'character_states': {'add': [], 'update': [], 'retire': []},
             'open_threads': {'add': []}, 'timeline': {'add': []}}
    if rich:
        reply['facts']['add'] = [{'text': f'Fact {n} of the scene: ' + 'something long the reader must keep. ' * 6,
                                  'evidence_ids': [first]} for n in range(3)]
        reply['character_states']['add'].append({'text': 'Someone is uneasy.', 'evidence_ids': [first], 'character_ids': []})
        reply['open_threads']['add'].append({'text': 'Will the brooch be found?', 'evidence_ids': [bounds['fragment_ids'][-1]]})
        reply['timeline']['add'].append({'text': 'A day in June.', 'evidence_ids': [first]})
    from tests.memory.wire_helpers import v4_to_v5
    return v4_to_v5(json.dumps(reply)) if fragments.get('memory_wire_version') == '5' else json.dumps(reply)


def extract_reply(user):
    """One card for Anne with a verbatim quote, Anne in every scene of the group, Anne as the protagonist."""
    shorts = [line[1:-1] for line in user.splitlines() if line.startswith('[s') and line.endswith(']')]
    known = 'c1: Anne Shirley' in user
    key = 'c1' if known else 'k1'
    reply = {'new_cards': [] if known else [{'key': 'k1', 'name': 'Anne Shirley', 'other_names': ['Anne'],
                                             'quotes': ['Anne Shirley']}],
             'card_updates': [],
             'scenes': [{'scene': short, 'participants': [key] if known else ['k1', 'k2', 'k3'], 'locations': ['Green Gables']}
                        for short in shorts],
             'protagonist_candidates': [{'id': key, 'score': 1.0}]}
    if not known:
        reply['new_cards'].append({'key': 'k2', 'name': 'Marilla', 'other_names': [], 'quotes': ['Marilla']})
        reply['new_cards'].append({'key': 'k3', 'name': 'Miss Cuthbert', 'other_names': [], 'quotes': ['Marilla Cuthbert']})
    return json.dumps(reply)


class FakeTransport:
    """Stands in for continuity_bench.transport.Transport: same call signature, answers from the request itself."""

    def __init__(self):
        self.settings = RoleSettings(provider=ProviderSettings(provider='anthropic', model='claude-haiku-5-5',
                                                               response_mode='json_schema'))
        self.model = 'claude-haiku-5-5'
        self.effort = None
        self.calls = 0
        self.requests = []

    def call(self, stage, system, user, schema, label, *, fragments=None, salt='', settings=None):
        self.calls += 1
        self.requests.append({'stage': stage, 'system': system, 'user': user, 'fragments': dict(fragments or {}),
                              'schema': schema, 'label': label, 'salt': salt, 'settings': settings})
        if stage == 'memory':
            return memory_reply(fragments)
        if stage == 'character_extract':
            return extract_reply(user)
        if stage == 'scene_plan':
            return json.dumps({'plan': 'Anne at Green Gables; June; nothing changes.'})
        raise AssertionError(stage)


@pytest.fixture
def fake_transport():
    return FakeTransport()


def build(*args, **kwargs):
    from continuity_bench.inputs import build_series
    return build_series(*args, **kwargs)


# ---------------------------------------------------------------- K1 / K4 / cache

def test_configs():
    from continuity_bench.inputs import CONFIGS
    assert CONFIGS == ('K1', 'K2', 'K2u', 'K3', 'K4', 'K1f')


def test_k1_inherits_memory_across_books(fake_transport, two_book_scenes):
    built = build(two_book_scenes, BOOKS, 'K1', fake_transport, cast=None, bible=None, patches=[])
    first_b1, first_b2 = two_book_scenes[0].id, two_book_scenes[1].id
    b1_claims = {e.claim_id for e in built.journals[first_b1].events}
    assert b1_claims
    b2_journal = built.journals[first_b2]
    # SERIES-001: the b1 record reaches b2 through the start snapshot (same claim id, source moved onto the snapshot).
    inherited = [e for e in b2_journal.events if e.claim_id in b1_claims]
    assert inherited and all(e.source_version_id == b2_journal.source_prose_ids[0] for e in inherited)
    assert len(b2_journal.source_prose_ids) == 2
    # The b2 memory request showed the b1 record to the model.
    b2_request = fake_transport.requests[1]
    assert 'A fact of the scene.' in b2_request['user'].split('[f000001]')[0]
    assert 'A fact of the scene.' not in fake_transport.requests[0]['user']


def test_k4_adds_fact_quote_as_record(fake_transport, two_book_scenes, patch_between):
    built = build(two_book_scenes, BOOKS, 'K4', fake_transport, cast=None, bible=None, patches=[patch_between])
    assert any(e.quote == patch_between.fact_quote for j in built.journals.values() for e in j.events)
    facts = [e for e in built.journals['b1-001'].events if e.quote == patch_between.fact_quote]
    assert len(facts) == 1 and facts[0].category == 'facts' and facts[0].text == patch_between.fact_quote
    # The fact crosses the book boundary like any other record; K4 sends exactly the K1 requests.
    assert facts[0].claim_id in {e.claim_id for e in built.journals['b2-001'].events}
    k1 = FakeTransport()
    build(two_book_scenes, BOOKS, 'K1', k1, cast=None, bible=None, patches=[])
    assert [r['user'] for r in k1.requests] == [r['user'] for r in fake_transport.requests]


def test_k4_fact_quote_with_other_typography(fake_transport):
    """The patch writes ' and single spaces, the scene has \u2019 and a double space: the record keeps `fact_quote` as
    text and the verbatim scene span as quote, so the overlay journal passes the product's quote check across books."""
    scenes = [scene('b1', 1, 'Anne Shirley came in June.\n\nAnne\u2019s hair  was red, said Marilla.'), scene('b2', 1, B2_TEXT)]
    patch = Patch('p2', 'b2', 'had turned auburn', 'had turned black', 'traits', 'between', 'b1', "Anne's hair was red", '')
    built = build(scenes, BOOKS, 'K4', fake_transport, cast=None, bible=None, patches=[patch])
    fact = next(e for e in built.journals['b1-001'].events if e.text == patch.fact_quote)
    assert fact.quote == 'Anne\u2019s hair  was red'
    start, text, start_id = built.starts['b2']
    assert fact.quote in text and fact.claim_id in {e.claim_id for e in start.events}
    assert start.source_prose_ids == [start_id]


def test_starts_hold_book_start_memory(fake_transport, two_book_scenes):
    built = build(two_book_scenes, BOOKS, 'K1', fake_transport, cast=None, bible=None, patches=[])
    assert set(built.starts) == {'b2'}
    start, text, start_id = built.starts['b2']
    assert built.journals['b2-001'].events[:len(start.events)] == start.events
    assert built.journals['b2-001'].source_prose_ids[0] == start_id and 'Anne Shirley' in text


def test_cut_memory_answer_not_retried(two_book_scenes):
    from types import SimpleNamespace

    class Cut(FakeTransport):
        def call(self, *args, **kwargs):
            reply = super().call(*args, **kwargs)
            self.last = SimpleNamespace(cached=False, finish='length')
            return reply[:20]
    cut = Cut()
    with pytest.raises(RuntimeError, match='max_output_tokens'):
        build(two_book_scenes, BOOKS, 'K1', cut, cast=None, bible=None, patches=[])
    assert cut.calls == 1


def test_cache_key_covers_product_code(fake_transport, two_book_scenes, monkeypatch):
    from continuity_bench import inputs
    build(two_book_scenes, BOOKS, 'K1', fake_transport, cast=None, bible=None, patches=[])
    monkeypatch.setattr(inputs, 'code_hash', lambda: 'changed product code')
    build(two_book_scenes, BOOKS, 'K1', fake_transport, cast=None, bible=None, patches=[])
    assert fake_transport.calls == 4


def test_transport_never_caches_a_cut_answer(tmp_path):
    from continuity_bench.transport import TransportError

    class Client:
        def __init__(self, finish):
            self.finish, self.calls = finish, 0

        def complete(self, settings, body, accounting, stage):
            self.calls += 1
            return '{"cut', self.finish, {'prompt_tokens': 10, 'completion_tokens': 5}, None
    client = Client('length')
    transport = stand_transport(tmp_path, client)
    for _ in range(2):
        with pytest.raises(TransportError) as raised:
            transport.call('probe', 'sys', 'user', None, 'x')
        assert raised.value.category == 'output_limit'
    assert client.calls == 2 and not list((tmp_path / 'cache').glob('*.json'))


def test_transport_cache_restores_finish(tmp_path):
    client = CapturingClient(['{"ok": 1}'])
    transport = stand_transport(tmp_path, client)
    assert transport.call('probe', 'sys', 'user', None, 'x') == '{"ok": 1}'
    (cached,) = (tmp_path / 'cache').glob('*.json')
    assert json.loads(cached.read_text(encoding='utf-8'))['finish'] == 'stop'
    data = json.loads(cached.read_text(encoding='utf-8'))
    cached.write_text(json.dumps({**data, 'finish': 'length'}), encoding='utf-8')  # an entry from an older stand
    assert transport.call('probe', 'sys', 'user', None, 'x') == '{"ok": 1}'
    assert transport.last.cached and transport.last.finish == 'length'


def test_code_hash_covers_domain_and_transport_and_ignores_line_ends(tmp_path, monkeypatch):
    from continuity_bench import inputs
    assert 'domain.py' in inputs.PRODUCT_MODULES and 'transport.py' in inputs.STAND_MODULES
    before = inputs.code_hash()
    real = inputs.Path.read_bytes
    monkeypatch.setattr(inputs.Path, 'read_bytes', lambda self: real(self).replace(b'\r\n', b'\n').replace(b'\n', b'\r\n'))
    assert inputs.code_hash() == before


def test_built_series_cached(fake_transport, two_book_scenes, tmp_path):
    first = build(two_book_scenes, BOOKS, 'K1', fake_transport, cast=None, bible=None, patches=[])
    calls = fake_transport.calls
    assert calls == 2
    again = build(two_book_scenes, BOOKS, 'K1', fake_transport, cast=None, bible=None, patches=[])
    assert fake_transport.calls == calls
    assert set(again.journals) == {s.id for s in two_book_scenes}
    # The run names the build it read: the pickle's stem, the same for a fresh build and a cached one.
    (pickled,) = (tmp_path / 'root' / 'built').glob('*-K1-*.pkl')
    assert first.stats['built'] == again.stats['built'] == pickled.stem


def test_cache_key_covers_scene_text(fake_transport, two_book_scenes):
    build(two_book_scenes, BOOKS, 'K1', fake_transport, cast=None, bible=None, patches=[])
    changed = [two_book_scenes[0], scene('b2', 1, B2_TEXT.replace('auburn', 'black'))]
    build(changed, BOOKS, 'K1', fake_transport, cast=None, bible=None, patches=[])
    assert fake_transport.calls == 4


def test_first_scene_request_is_prose_memory_request(fake_transport, two_book_scenes):
    from continuity_bench.mirror import memory_role, prose_version_id
    from storygen.generation.memory_build import PROSE_ID_PLACEHOLDER, prose_memory_request
    build(two_book_scenes, BOOKS, 'K1', fake_transport, cast=None, bible=None, patches=[])
    first = fake_transport.requests[0]
    role = memory_role(fake_transport.settings.provider)
    system, user, fragments = prose_memory_request(role, two_book_scenes[0].text, language='en')
    prose_id = prose_version_id(two_book_scenes[0])
    assert first['system'] == system
    assert first['user'] == user.replace(PROSE_ID_PLACEHOLDER, prose_id)
    assert first['fragments'] == {k: v.replace(PROSE_ID_PLACEHOLDER, prose_id) for k, v in fragments.items()}
    assert first['settings'] == role and first['schema'] is None


def test_memory_role_is_product_default_with_stand_provider(fake_transport):
    from continuity_bench.mirror import memory_role
    from storygen.application.manuscript_import import default_memory_role
    role = memory_role(fake_transport.settings.provider)
    default = default_memory_role()
    assert role.provider.response_mode == 'json_schema'  # wire v5: Anthropic accepts the strict schema (issue #365)
    assert role.provider == fake_transport.settings.provider.model_copy(update={'response_mode': 'json_schema'})
    assert role.model_dump(exclude={'provider'}) == default.model_dump(exclude={'provider'})


def test_invalid_memory_answer_retried_with_salt(two_book_scenes):
    class Flaky(FakeTransport):
        def call(self, stage, system, user, schema, label, *, fragments=None, salt='', settings=None):
            if stage == 'memory' and salt == '' and self.calls == 0:
                self.calls += 1
                self.requests.append({'stage': stage, 'user': user, 'salt': salt})
                return '{"schema_version": 4}'
            return super().call(stage, system, user, schema, label, fragments=fragments, salt=salt, settings=settings)
    flaky = Flaky()
    built = build(two_book_scenes, BOOKS, 'K1', flaky, cast=None, bible=None, patches=[])
    assert [r['salt'] for r in flaky.requests[:2]] == ['', 'retry1']
    assert built.stats['memory_retries'] == 1


# ---------------------------------------------------------------- K2u / K2 / K3

def test_k2u_cards_from_product_extraction_feed_memory(fake_transport, two_book_scenes):
    built = build(two_book_scenes, BOOKS, 'K2u', fake_transport, cast=None, bible=None, patches=[])
    names = {card['name'] for card in built.cards['cards']}
    assert names == {'Anne Shirley', 'Marilla', 'Miss Cuthbert'}
    anne = next(card for card in built.cards['cards'] if card['name'] == 'Anne Shirley')
    assert built.cards['casts']['b1-001'][0] == anne['id']
    assert built.cards['corrections'] == 0
    memory = [r for r in fake_transport.requests if r['stage'] == 'memory']
    extract = [r for r in fake_transport.requests if r['stage'] == 'character_extract']
    assert len(extract) == 2  # one group per book; b2 sees the b1 cards in its catalogue
    assert 'c1: Anne Shirley' in extract[1]['user']
    # Anne is the protagonist: her core slots are tracked in the memory request of both books.
    for request in memory:
        assert anne['id'] in json.loads(request['fragments']['memory_tracked'])
        assert 'Green Gables' in request['user']  # the accepted place is an allowed location of the scene


def test_k2_corrects_cards_by_cast(fake_transport, two_book_scenes):
    cast = {'characters': [{'name': 'Marilla Cuthbert', 'aliases': ['Marilla', 'Miss Cuthbert']}]}
    built = build(two_book_scenes, BOOKS, 'K2', fake_transport, cast=cast, bible=None, patches=[])
    names = sorted(card['name'] for card in built.cards['cards'])
    assert names == ['Anne Shirley', 'Marilla Cuthbert']
    # One merge and one rename in b1 (aliases already known after the merge); nothing left to fix in b2.
    assert built.cards['corrections'] == 2
    marilla = next(card for card in built.cards['cards'] if card['name'] == 'Marilla Cuthbert')
    assert built.cards['casts']['b1-001'].count(marilla['id']) == 1  # the merged duplicate's place in the cast is remapped


def test_k2_merge_keeps_protagonist_marker_of_duplicate(two_book_scenes):
    class MarillaHero(FakeTransport):
        def call(self, stage, system, user, schema, label, *, fragments=None, salt='', settings=None):
            reply = super().call(stage, system, user, schema, label, fragments=fragments, salt=salt, settings=settings)
            if stage == 'character_extract' and 'c1: Anne Shirley' not in user:
                data = json.loads(reply)
                data['protagonist_candidates'] = [{'id': 'k3', 'score': 1.0}]  # the duplicate «Miss Cuthbert» is the hero
                reply = json.dumps(data)
            return reply
    transport = MarillaHero()
    cast = {'characters': [{'name': 'Marilla Cuthbert', 'aliases': ['Marilla', 'Miss Cuthbert']}]}
    built = build(two_book_scenes, BOOKS, 'K2', transport, cast=cast, bible=None, patches=[])
    marilla = next(card for card in built.cards['cards'] if card['name'] == 'Marilla Cuthbert')
    first_memory = next(r for r in transport.requests if r['stage'] == 'memory')
    assert json.loads(first_memory['fragments']['memory_tracked']) == [marilla['id']]


def test_extract_request_parity_with_build_extract_context(tmp_path):
    """The character_extract body the stand sends equals `build_extract_context(...).api_request` of the product."""
    from continuity_bench import mirror
    from storygen.authoring.blueprints import get_role_settings
    from storygen.characters.extract import ExtractState, SceneProse, short_ids
    from storygen.generation.extract_context import build_extract_context, resolve_extractor
    texts = [B1_TEXT, B2_TEXT]
    provider = ProviderSettings(provider='anthropic', model='claude-haiku-5-5', response_mode='json_schema')
    role = mirror.memory_role(provider)
    repo, story, product_scenes = product_book(tmp_path, texts, role)
    group = [SceneProse(s.id, s.heads['prose'], text) for s, text in zip(product_scenes, texts)]
    state = ExtractState(scene_order=[s.id for s in product_scenes])
    card_numbers, scene_numbers = short_ids(state, [s.id for s in product_scenes])
    extractor = resolve_extractor(get_role_settings(repo, story.id))
    bundle = build_extract_context(repo, story.id, extractor, state, group, scene_numbers, card_numbers)
    client = CapturingClient([json.dumps({'new_cards': [], 'card_updates': [], 'scenes': [], 'protagonist_candidates': []})])
    transport = stand_transport(tmp_path, client)
    system, user, narrowed = mirror._extract_request(role, resolve_extractor({'memory': role}), 'en', state, group, scene_numbers)
    transport.call('character_extract', system, user, None, 'extract', fragments={}, settings=narrowed)
    assert client.bodies[0] == bundle.api_request


def test_k3_adds_scene_plans_and_bible(fake_transport, two_book_scenes):
    cast = {'characters': []}
    built = build(two_book_scenes, BOOKS, 'K3', fake_transport, cast=cast, bible='World: Avonlea.', patches=[])
    assert set(built.plans) == {s.id for s in two_book_scenes}
    assert built.bible == 'World: Avonlea.'
    k2 = FakeTransport()
    build(two_book_scenes, BOOKS, 'K2', k2, cast=cast, bible=None, patches=[])
    mem = lambda t: [r['user'] for r in t.requests if r['stage'] == 'memory']
    assert mem(fake_transport) == mem(k2)  # plans never enter the memory request


def test_k2_requires_cast(fake_transport, two_book_scenes):
    with pytest.raises(ValueError):
        build(two_book_scenes, BOOKS, 'K2', fake_transport, cast=None, bible=None, patches=[])


# ---------------------------------------------------------------- parity with the product (Step 1a)

class CapturingClient:
    def __init__(self, replies):
        self.replies = list(replies)
        self.bodies = []

    def complete(self, settings, body, accounting, stage):
        self.bodies.append(body)
        reply = self.replies.pop(0)
        return (reply(body) if callable(reply) else reply), 'stop', {}, None


def product_book(tmp_path, texts, role):
    from storygen.authoring.blueprints import save_role_settings
    from storygen.domain import ContentRating, SceneCreate, StoryCreate
    from storygen.generation.dependencies import save_manual_prose
    from storygen.storage.repository import Repository
    repo = Repository(tmp_path / 'product')
    story = repo.create_story(StoryCreate(title='Book One', language='en',
                                          content_rating=ContentRating(sexual=0, violence=0, themes=0)))
    scenes = [repo.create_scene(story.id, SceneCreate(title=f'Chapter {i + 1}')) for i in range(len(texts))]
    for item, text in zip(scenes, texts):
        save_manual_prose(repo, item.id, text, repo.get_scene(item.id).revision)
    save_role_settings(repo, story.id, 'memory', role, repo.get_story(story.id).revision)
    return repo, repo.get_story(story.id), [repo.get_scene(s.id) for s in scenes]


def save_product_memory(repo, story, scene_id, bundle, reply):
    """What the memory stage stores for this reply (stages.py: parse, validate, save), then an author verdict."""
    from storygen.memory.journal import load_memory, parse_memory_result, validate_memory_journal
    from tests.link_helpers import approve_links
    scene_ = repo.get_scene(scene_id)
    prose_id = scene_.heads['prose']
    prose = repo.read_text(prose_id)
    previous = load_memory(bundle.fragments['previous_memory'])
    journal = parse_memory_result(reply, previous, prose_id, prose, 'evidence_delta',
                                  json.loads(bundle.fragments['memory_allowed_character_ids']), wire_version=int(bundle.fragments['memory_wire_version']),
                                  bounds=json.loads(bundle.fragments['memory_schema_bounds']), scene_id=scene_id)
    sources = {id: repo.read_text(id) for id in previous.source_prose_ids} | {prose_id: prose}
    validate_memory_journal(journal, sources, previous)
    memory = repo.save_version(story.id, scene_id, 'memory', journal.model_dump_json(), list(journal.source_prose_ids))
    repo.set_head(scene_id, 'memory', memory.id, repo.get_scene(scene_id).revision)
    approve_links(repo, story.id, [scene_id])
    return journal


def stand_transport(tmp_path, client):
    from continuity_bench.transport import Transport
    return Transport('claude-haiku-5-5', Ledger(tmp_path / 'spend.json'), tmp_path / 'cache', client=client,
                     price=Price(Decimal('0.1'), Decimal('0.5')), billing_dir=tmp_path / 'billing')


@pytest.mark.parametrize('narrowed', [False, True], ids=['full-catalog', 'narrowed-catalog'])
def test_memory_request_parity_with_build_context(tmp_path, monkeypatch, narrowed):
    """Two scenes through the product (Repository + build_context) and through the stand: the memory request body of
    each scene is byte-identical. The stand gets the product's scene and prose ids (claim ids hash the scene id).
    `narrowed`: the role's input limit sits just under the full scene-2 request, so both sides narrow the catalog."""
    from continuity_bench import mirror
    from storygen.generation.context import build_context
    texts = [B1_TEXT, 'Anne Shirley found the brooch on Monday.\n\nMarilla said nothing.\n\n' + 'The day was long. ' * 40]
    provider = ProviderSettings(provider='anthropic', model='claude-haiku-5-5', response_mode='json_schema')
    role = mirror.memory_role(provider)
    repo, story, product_scenes = product_book(tmp_path, texts, role)
    bundle1 = build_context(repo, product_scenes[0].id, 'memory', role)
    reply1 = memory_reply(bundle1.fragments, rich=True)
    save_product_memory(repo, story, product_scenes[0].id, bundle1, reply1)
    bundle2 = build_context(repo, product_scenes[1].id, 'memory', role)
    if narrowed:
        limit = len(bundle2.system_text) + len(bundle2.user_text) - 100
        role = role.model_copy(update={'max_input_chars': limit})
        monkeypatch.setattr(mirror, 'memory_role', lambda p: role)
        bundle1 = build_context(repo, product_scenes[0].id, 'memory', role)
        bundle2 = build_context(repo, product_scenes[1].id, 'memory', role)
    assert json.loads(bundle2.fragments['memory_schema_bounds'])['threads']  # scene 2 really sees the catalog
    assert ('narrow' in bundle2.memory_metrics) == narrowed

    prose_ids = {s.id: s.heads['prose'] for s in product_scenes}
    monkeypatch.setattr(mirror, 'prose_version_id', lambda item: prose_ids[item.id])
    stand_scenes = [Scene('b1', i + 1, s.id, s.title, text, len(text.split()))
                    for i, (s, text) in enumerate(zip(product_scenes, texts))]
    client = CapturingClient([reply1, lambda body: memory_reply({'memory_wire_version': bundle2.fragments['memory_wire_version'],
        'memory_schema_bounds': json.dumps({'fragment_ids': ['f000001'], 'tracked': {},
                                            'threads': json.loads(bundle2.fragments['memory_schema_bounds'])['threads']})})])
    transport = stand_transport(tmp_path, client)
    built = build(stand_scenes, BOOKS[:1], 'K1', transport, cast=None, bible=None, patches=[])
    assert client.bodies[0] == bundle1.api_request
    assert client.bodies[1] == bundle2.api_request
    # The strict wire v5 schema, as the product sends it by default (issue #365).
    assert all(set(body['response_format']['json_schema']['schema']['properties'])
               == {'schema_version', 'core', 'threads', 'add', 'change'} for body in client.bodies)
    assert built.stats['narrowed'] == int(narrowed)


def test_memory_request_parity_with_cards_and_cast(tmp_path, monkeypatch):
    """K2-shaped input: the same accepted cards, cast and places on both sides give the same memory request."""
    from continuity_bench import mirror
    from storygen.characters.service import save_character_material
    from storygen.generation.context import build_context
    from storygen.storage.scene_cast import apply_cast
    texts = [B1_TEXT, 'Anne Shirley found the brooch on Monday.\n\nMarilla said nothing.']
    provider = ProviderSettings(provider='anthropic', model='claude-haiku-5-5', response_mode='json_schema')
    role = mirror.memory_role(provider)
    repo, story, product_scenes = product_book(tmp_path, texts, role)
    first = product_scenes[0]
    cards = [{'name': 'Anne Shirley', 'entries': [
                 {'text': '“Anne Shirley”', 'availability': 'from_scene', 'available_from_scene_id': first.id,
                  'origin': 'model', 'sources': [{'version_id': first.heads['prose'], 'quote': 'Anne Shirley'}]},
                 {'text': 'Other names: Anne', 'availability': 'timeless', 'available_from_scene_id': None,
                  'origin': 'model', 'sources': []},
                 {'text': 'Main character', 'availability': 'timeless', 'available_from_scene_id': None,
                  'origin': 'model', 'sources': []}]},
             {'name': 'Marilla Cuthbert', 'entries': [
                 {'text': '“Marilla Cuthbert”', 'availability': 'from_scene', 'available_from_scene_id': first.id,
                  'origin': 'model', 'sources': [{'version_id': first.heads['prose'], 'quote': 'Marilla Cuthbert'}]}]}]
    saved = save_character_material(repo, story.id, cards, repo.get_story(story.id).revision)
    ids = [card['id'] for card in saved['cards']]
    apply_cast(repo, story.id, {item.id: ids for item in product_scenes}, repo.get_story(story.id).revision, 'add')
    from storygen.storage.locations import apply_places_in_transaction
    with repo.write_transaction() as db:  # the accepted places of an extraction (`extract_accept._apply_places`)
        apply_places_in_transaction(repo, db, story.id, [(item.id, item.heads['prose'], ['Avonlea / Green Gables'])
                                                         for item in product_scenes])
    story = repo.get_story(story.id)
    product_scenes = [repo.get_scene(s.id) for s in product_scenes]
    bundle1 = build_context(repo, product_scenes[0].id, 'memory', role)
    reply1 = memory_reply(bundle1.fragments, rich=True)
    save_product_memory(repo, story, product_scenes[0].id, bundle1, reply1)
    bundle2 = build_context(repo, product_scenes[1].id, 'memory', role)
    assert json.loads(bundle2.fragments['memory_tracked']) == [ids[0]]
    assert 'Green Gables' in bundle2.user_text

    from storygen.characters.models import load_characters
    from storygen.domain import Scene as ProductScene
    records = load_characters(repo.read_text(story.characters_version_id))
    prose_ids = {s.id: s.heads['prose'] for s in product_scenes}
    monkeypatch.setattr(mirror, 'prose_version_id', lambda item: prose_ids[item.id])
    book = mirror.BookState(story=story.model_copy(update={'id': story.id}),
                            scenes=[ProductScene(**s.model_dump()) for s in product_scenes],
                            cards=records, locations=dict(repo.context_view(story.id).locations))
    texts_by_id = dict(zip([s.id for s in product_scenes], texts))
    request1 = mirror.memory_request(role, book, book.scenes[0], mirror.MemoryJournal(), texts_by_id[product_scenes[0].id], {})
    assert (request1.system, request1.user, request1.fragments) == (bundle1.system_text, bundle1.user_text, bundle1.fragments)
    journal1 = mirror.parse_answer(role, request1, mirror.MemoryJournal(), {}, reply1, product_scenes[0].id,
                                   texts_by_id[product_scenes[0].id], prose_ids[product_scenes[0].id])
    numbers = {prose_ids[product_scenes[0].id]: 1}
    request2 = mirror.memory_request(role, book, book.scenes[1], journal1, texts_by_id[product_scenes[1].id], numbers)
    assert (request2.system, request2.user, request2.fragments) == (bundle2.system_text, bundle2.user_text, bundle2.fragments)


# ---------------------------------------------------------------- final review M5: a between-book hit end to end

def test_between_book_fact_reaches_the_book_2_check_and_scores_planted():
    """Book 1 fact -> product memory -> series start -> book 2 `check_input` -> `run_check` -> `classify`: the fact
    record inherited across the book boundary is cited by the checker and the finding is `planted` (offline)."""
    import re

    from continuity_bench import check as check_mod
    from continuity_bench import score

    patch = Patch('p1', 'b2', 'had turned auburn', 'had turned black', 'traits', 'between', 'b1', 'Anne had red hair', '')
    scenes = [scene('b1', 1, B1_TEXT), scene('b2', 1, B2_TEXT.replace('had turned auburn', 'had turned black'))]

    class Transport(FakeTransport):
        def call(self, stage, system, user, schema, label, *, fragments=None, salt='', settings=None):
            if stage == 'memory' and 'Anne had red hair' in user:
                from tests.memory.wire_helpers import v4_to_v5
                reply = json.loads(memory_reply({**fragments, 'memory_wire_version': '4'}))
                fid = re.search(r'\[(f\d+)\]\nMarilla Cuthbert wanted a boy, and Anne had red hair\.', user).group(1)
                reply['facts']['add'] = [{'text': 'Anne has red hair.', 'evidence_ids': [fid]}]
                self.requests.append({'stage': stage, 'user': user})
                return v4_to_v5(json.dumps(reply)) if fragments['memory_wire_version'] == '5' else json.dumps(reply)
            if stage == check_mod.STAGE:
                self.requests.append({'stage': stage, 'user': user})
                found = re.search(r'; scene=([^;\]]+); quote="([^"]*red hair[^"]*)"\]', user)
                if 'had turned black' not in user or found is None:
                    return json.dumps({'findings': []})
                return json.dumps({'findings': [{
                    'error_quote': 'The red hair had turned black', 'fact_scene': found.group(1),
                    'fact_quote': found.group(2), 'type': 'traits', 'explanation': 'red hair, now black'}]})
            return super().call(stage, system, user, schema, label, fragments=fragments, salt=salt, settings=settings)

    transport = Transport()
    built = build(scenes, BOOKS, 'K1', transport, cast=None, bible=None, patches=[])
    log = {}
    findings = check_mod.run_check(scenes, built, 'K1', transport, repeat=1, inputs_log=log)
    assert len(findings) == 1
    f = findings[0]
    assert f.scene == 'b2-001' and f.fact_scene == 'b1-001' and 'Anne had red hair' in f.fact_quote
    assert f.quotes_ok is True
    # the cited record reached the book 2 checker through the series start (it is in book 2's own journal)
    b2_check = next(r['user'] for r in transport.requests if r['stage'] == check_mod.STAGE and 'had turned black' in r['user'])
    assert 'Anne had red hair' in b2_check and log['b2-001']['claim_ids']
    assert set(log['b2-001']['claim_ids']) <= {e.claim_id for e in built.starts['b2'][0].events} | {
        e.claim_id for e in built.journals['b2-001'].events}
    assert any('red hair' in (e.quote or '') for e in built.starts['b2'][0].events)
    c = score.classify(findings, [patch], scenes)
    assert c.hits == {'p1': 0} and c.baskets == {0: 'planted'}
    assert score.diagnose(patch, built, log, findings, scenes) == score.FOUND
