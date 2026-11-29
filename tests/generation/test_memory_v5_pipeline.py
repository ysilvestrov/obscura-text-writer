import json

import pytest

from storygen.memory.core import SLOTS
from storygen.memory.journal import MemoryJournal, parse_memory_result
from storygen.memory.replay import replay_response
from storygen.memory.violations import MemoryViolations
from storygen.memory.wire_v4 import JOINED_EVIDENCE_WARNING, memory_wire_v4_schema
from storygen.memory.wire_v5 import memory_wire_v5_schema
from storygen.providers.models import ProviderSettings
from tests.generation.test_memory_v4_pipeline import _run, prepared, role
from tests.memory.test_wire_v4 import BOUNDS, PREV, PROSE, T1, answer, dec, tdec
from tests.memory.test_wire_v5 import v5, vcore, vthreads
from tests.memory.wire_helpers import v5_response
from storygen.generation.context import build_context


def raw5(data):
    return json.dumps(data, ensure_ascii=False)


def parse(raw, warnings=None):
    return parse_memory_result(raw, PREV, 'p2', PROSE, 'evidence_delta', ['h'], wire_version=5, bounds=BOUNDS, warnings=warnings)


def changed5():
    return v5(vcore(clothing=dec('changed', 'Пальто', ['f000001'])))


def changed4():
    core = {'h': {s.name: dec() for s in SLOTS}}
    core['h']['clothing'] = dec('changed', 'Пальто', ['f000001'])
    return answer(core_=core)


def v5_context(repo, scene):
    context = build_context(repo, scene.id, 'memory', role())
    context.fragments['memory_wire_version'] = '5'
    return context


def core5(**over):
    rows = [{'character_id': 'A', 'slot': s.name, **dec()} for s in SLOTS]
    return [{**row, **over[row['slot']]} if row['slot'] in over else row for row in rows]


def test_parse_v5_publishes():
    got = parse(raw5(changed5()))
    want = parse_memory_result(raw5(changed4()), PREV, 'p2', PROSE, 'evidence_delta', ['h'], wire_version=4, bounds=BOUNDS)
    assert got == want and got.model_dump_json() == want.model_dump_json() and len(got.events) == len(PREV.events) + 1


def test_parse_v5_without_bounds():
    with pytest.raises(ValueError, match='Для пам’яті v5 потрібні зафіксовані межі схеми'):
        parse_memory_result(raw5(changed5()), PREV, 'p2', PROSE, 'evidence_delta', ['h'], wire_version=5)


def test_parse_v5_joined_evidence():
    data = v5(vcore(clothing=dec('changed', 'Пальто', ['f000001_f000002'])),
        vthreads(**{T1.claim_id: tdec('closed', 'Сусід', ['f000003_f000004'])}))
    warnings = []
    journal = parse(raw5(data), warnings)
    assert len(journal.events) == len(PREV.events) + 3 and warnings == [JOINED_EVIDENCE_WARNING]
    warnings = []
    parse(raw5(changed5()), warnings)
    assert warnings == []


def test_parse_v5_violations_payload():
    data = v5(vcore(clothing=dec('changed', '', [])), vthreads()[:1])
    data['core'].append({'character_id': 'zzz', 'slot': 'mood', **dec()})
    with pytest.raises(MemoryViolations) as error:
        parse(raw5(data))
    payload = json.dumps(error.value.payload(), ensure_ascii=False)
    assert 'core[' in payload and 'core.h' not in payload


def test_request_v5_schema():
    from storygen.providers.requests import generation_request
    settings = role(provider=ProviderSettings(model='fake', response_mode='json_schema'))
    for wire, builder in (('5', memory_wire_v5_schema), ('4', memory_wire_v4_schema)):
        fragments = {'memory_wire_version': wire, 'memory_schema_bounds': json.dumps(BOUNDS)}
        body = generation_request('memory', settings, 's', 'u', fragments)
        assert body['response_format']['json_schema']['schema'] == builder(BOUNDS)


def test_stage_passes_bounds_v5(tmp_path):
    repo, _, scene = prepared(tmp_path)
    attempt = _run(repo, scene, v5_context(repo, scene), v5_response(core5(location=dec('changed', 'Біля дверей', ['f000001']))))
    assert attempt.state == 'completed', attempt.error
    journal = MemoryJournal.model_validate_json(repo.read_text(repo.get_scene(scene.id).heads['memory']))
    assert journal.schema_version == 3 and [(e.slot, e.text, e.character_ids) for e in journal.events] == [('location', 'Біля дверей', ['A'])]
    # A v5 answer without decisions fails the attempt instead of publishing.
    attempt = _run(repo, scene, v5_context(repo, repo.get_scene(scene.id)), v5_response())
    assert attempt.state == 'failed' and 'core[' not in json.dumps(attempt.context.get('memory_violations'))


def test_stage_v5_joined_evidence_warns(tmp_path):
    repo, _, scene = prepared(tmp_path)
    attempt = _run(repo, scene, v5_context(repo, scene), v5_response(core5(location=dec('changed', 'Двері', ['f000001_f000001']))))
    assert attempt.state == 'completed', attempt.error
    assert JOINED_EVIDENCE_WARNING in attempt.context['memory_warnings']


def test_replay_v5():
    fragments = {'memory_wire_version': '5', 'memory_schema_bounds': json.dumps(BOUNDS), 'previous_memory': PREV.model_dump_json(),
        'memory_allowed_character_ids': '["h"]'}
    ok = replay_response(raw5(changed5()), fragments, 'p2', PROSE)
    assert ok['wire'] == 5 and ok['as_is'] == 'pass'
    bad = replay_response(raw5({**changed5(), 'core': []}), fragments, 'p2', PROSE)
    # Exactly the five missing core decisions (cross-review P3: a crash would come back as ['other'] and must not pass).
    assert bad['as_is'] == 'fail' and bad['as_is_codes'] == ['schema'] * 5
    # A stored v4 attempt is still replayed as v4.
    assert replay_response(raw5(changed4()), {**fragments, 'memory_wire_version': '4'}, 'p2', PROSE)['as_is'] == 'pass'


@pytest.mark.req('MEMORY-002')
def test_context_wire_v5(tmp_path):
    from tests.generation.test_memory_v4_pipeline import custom
    repo, story, scene = prepared(tmp_path)
    builtin = build_context(repo, scene.id, 'memory', role())
    assert builtin.fragments['memory_wire_version'] == '5'
    assert builtin.memory_metrics['projection_version'] == 'memory-catalog-v4'
    prompt = custom(repo, story, 4)
    own = build_context(repo, scene.id, 'memory', role(prompt_version_id=prompt.id))
    assert own.fragments['memory_wire_version'] == '4'
    # Both wires carry the same v4 bounds and tracked list; only the wire version differs.
    assert own.fragments['memory_schema_bounds'] == builtin.fragments['memory_schema_bounds']
    assert own.fragments['memory_tracked'] == builtin.fragments['memory_tracked'] == '["A"]'
    bounds = json.loads(builtin.fragments['memory_schema_bounds'])
    assert bounds['tracked'] == {'A': [s.name for s in SLOTS]} and bounds['fragment_ids'] == ['f000001']


def test_request_v5_without_bounds():
    from storygen.providers.requests import generation_request
    settings = role(provider=ProviderSettings(model='fake', response_mode='json_schema'))
    with pytest.raises(ValueError, match='Для пам’яті v5 потрібні зафіксовані межі схеми'):
        generation_request('memory', settings, 's', 'u', {'memory_wire_version': '5'})
