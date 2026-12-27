"""FACT-CHECK-S13: a constant field of the hero is labelled and compared with the other facts about the hero (neutral texts)."""
import json

import pytest

from storygen.factcheck.models import FindingJudge
from storygen.generation import stages
from storygen.generation.fact_check_input import records_sha, scene_input
from storygen.generation.fact_check_plan import fact_check_plan
from storygen.generation.fact_check_view import source_paragraph, text_sha
from storygen.memory.journal import MemoryJournal, _add_event
from storygen.storage import fact_check as rows
from tests.generation.test_extract_run import Crash
from tests.generation.test_fact_check_plan import book
from tests.generation.test_fact_check_run import ARBITER, CANON, JUDGE, TAGS, Checker, asked, check, decisions, pairs, shown, start, summary
from tests.generation.test_audit_run import drive
from tests.link_helpers import approve_links
from tests.series.helpers import card, publish_cards
from tests.storage.test_memory_facts_store import layer, set_memory

QUOTE = 'Том — брат Анни.'
CARDS = (card('id-a', 'Анна'), card('id-b', 'Борис'))


def field(repo, scene_id, text, character='id-a', slot='clothing', quote=QUOTE):
    scene = repo.get_scene(scene_id)
    return _add_event('character_states', text, scene.heads['prose'], quote, 0, [character], slot=slot, scene_id=scene_id)


def changed(repo, event, scene_id, text):
    return event.model_copy(update={'event_id': 'me_changed', 'operation': 'update', 'text': text,
                                    'source_version_id': repo.get_scene(scene_id).heads['prose']})


def journals(repo, story, scenes, *events):
    """The memory of scene n has the events of `events[:n]`."""
    ids, seen = [], []
    for id, added in zip(scenes, events):
        ids.append(repo.get_scene(id).heads['prose'])
        seen += added
        set_memory(repo, repo.get_scene(id), MemoryJournal(schema_version=3, source_prose_ids=list(ids), events=list(seen)), list(ids))
    approve_links(repo, story)


def hero_book(tmp_path, cards=CARDS, **kwargs):
    """Scene 1: Anna wears «Халат», and a supplement fact about her. Scene 2 changes the clothing to «Сукня»."""
    repo, story, scenes = book(tmp_path, 2, facts=False, **kwargs)
    if cards:
        publish_cards(repo, repo.get_story(story), list(cards))
    robe = field(repo, scenes[0], 'Халат')
    journals(repo, story, scenes, [robe], [changed(repo, robe, scenes[1], 'Сукня')])
    layer(repo, repo.get_scene(scenes[0]), rows=[('Анна не має суконь', QUOTE)])
    return repo, story, scenes


def item_of(repo, story, scene):
    view = repo.context_view(story)
    return scene_input(view, view.peek_scene(scene))


def tagged(user):
    """What the model says without the label: the supplement fact names Anna, a field names nobody."""
    lines = [line.split(': ', 1) for line in user.splitlines() if line.startswith('v_')]
    return json.dumps({'labels': [{'id': id, 'entities': ['Анна'] * ('Анна не має' in text), 'category': 'other'} for id, text in lines]})


class Tagging(Checker):
    def stream(self, context, cancel):
        if context.stage == TAGS:
            self.replies[TAGS] = [tagged(context.user_text)]
        return super().stream(context, cancel)


def text_of(gateway, stage):
    return [context.user_text for context in gateway.contexts if context.stage == stage]


@pytest.mark.req('FACT-CHECK')
def test_input_names_the_field_and_its_hero(tmp_path):
    repo, story, scenes = hero_book(tmp_path)
    found = item_of(repo, story, scenes[1])
    assert [(r.text, r.slot, r.owner) for r in found.own] == [('Сукня', 'clothing', 'Анна')]
    assert [(r.text, r.slot, r.owner) for r in found.past] == [('Халат', 'clothing', 'Анна'), ('Анна не має суконь', None, None)]


@pytest.mark.req('FACT-CHECK')
def test_input_without_a_card_has_the_field_only(tmp_path):
    repo, story, scenes = hero_book(tmp_path, cards=())
    assert [(r.slot, r.owner) for r in item_of(repo, story, scenes[1]).own] == [('clothing', None)]


@pytest.mark.req('FACT-CHECK')
@pytest.mark.parametrize('name, owner', [('Анна ', 'Анна'), (' Анна', 'Анна'), ('Анна\nМала', 'Анна Мала')])
def test_card_name_is_one_trimmed_line(tmp_path, name, owner):
    """A model returns names trimmed; a raw one would be missing from the merged names, and the scene would not be compared."""
    repo, story, scenes = hero_book(tmp_path, cards=(card('id-a', name), CARDS[1]))
    assert item_of(repo, story, scenes[1]).own[0].owner == owner


@pytest.mark.req('FACT-CHECK')
def test_ordinary_state_has_no_field(tmp_path):
    repo, story, scenes = book(tmp_path, 1, facts=False)
    publish_cards(repo, repo.get_story(story), list(CARDS))
    journals(repo, story, scenes, [field(repo, scenes[0], 'Анна втомлена', slot=None)])
    assert [(r.text, r.slot, r.owner) for r in item_of(repo, story, scenes[0]).own] == [('Анна втомлена', None, None)]


@pytest.mark.req('FACT-CHECK')
def test_label_is_in_no_key(tmp_path):
    repo, story, scenes = hero_book(tmp_path)
    before = item_of(repo, story, scenes[1])
    publish_cards(repo, repo.get_story(story), [card('id-a', 'Ганна'), CARDS[1]])
    approve_links(repo, story)
    after = item_of(repo, story, scenes[1])
    assert (before.own[0].owner, after.own[0].owner) == ('Анна', 'Ганна')
    assert before.own[0].key == after.own[0].key == rows.version_key(before.own[0].claim_id, 'Сукня')
    assert records_sha(before) == records_sha(after)


@pytest.mark.req('FACT-CHECK')
def test_field_is_compared_with_the_facts_of_its_hero_whatever_the_model_named(tmp_path):
    repo, story, scenes = hero_book(tmp_path)
    run, gateway = check(repo, story, Tagging(fact_arbiter=[pairs(('S1', 'B1', 60), ('S1', 'B2', 60))]))
    assert summary(run)['partial_scenes'] == 0
    lines = [line.split(': ', 1)[1] for line in text_of(gateway, TAGS)[0].splitlines()[1:]]
    assert sorted(lines) == ['Анна · одяг: Сукня', 'Анна · одяг: Халат', 'Анна не має суконь']
    request, = text_of(gateway, ARBITER)
    assert request.splitlines() == [
        'Факти нової сцени:', 'S1. Анна · одяг: Сукня', '', 'Факти попередніх сцен:', 'B1. [сцена 1] Анна не має суконь', '',
        'Групи (сутність / тема: факти сцени проти фактів книжки):', '- Анна / *: S1 проти B1']
    judge, = text_of(gateway, JUDGE)
    assert f'1. Факт сцени: Анна · одяг: Сукня (цитата: {QUOTE})' in judge.splitlines()
    row, = shown(repo, story, scenes[1])['findings']
    assert (row['own']['text'], row['book']['text']) == ('Сукня', 'Анна не має суконь')


@pytest.mark.req('FACT-CHECK')
def test_saved_tags_stay_the_answer_of_the_model(tmp_path):
    repo, story, scenes = hero_book(tmp_path)
    check(repo, story, Tagging())
    key = item_of(repo, story, scenes[1]).own[0].key
    model, prompt = 'memory', rows.load_coverage(repo, story)[scenes[1]].prompts[TAGS]
    assert rows.load_tags(repo, story, [key], model, prompt)[key].entities == ()
    _, gateway = check(repo, story, Tagging(), request_id='r2', again=True)
    assert asked(gateway) == [ARBITER]


@pytest.mark.req('FACT-CHECK')
def test_change_of_a_field_is_not_a_finding(tmp_path):
    repo, story, scenes = hero_book(tmp_path)
    body = field(repo, scenes[0], 'Застуда', slot='body')
    robe = field(repo, scenes[0], 'Халат')
    journals(repo, story, scenes, [robe, body], [changed(repo, robe, scenes[1], 'Сукня')])
    _, gateway = check(repo, story, Tagging(fact_arbiter=[pairs(*(('S1', f'B{n}', 90) for n in range(1, 4)))]))
    assert 'Анна · тілесний стан: Застуда' in text_of(gateway, ARBITER)[0]
    assert sorted(row['book']['text'] for row in shown(repo, story, scenes[1])['findings']) == ['Анна не має суконь', 'Застуда']


@pytest.mark.req('FACT-CHECK')
def test_dismissed_finding_of_a_field_stays_dismissed(tmp_path):
    repo, story, scenes = hero_book(tmp_path)
    check(repo, story, Tagging())
    key, = rows.load_findings(repo, story)
    rows.set_dismissed(repo, story, key, True)
    publish_cards(repo, repo.get_story(story), [card('id-a', 'Ганна'), CARDS[1]])
    approve_links(repo, story)
    merged = json.dumps({'groups': [{'canonical': 'Анна', 'names': ['Анна', 'Ганна']}]})
    _, gateway = check(repo, story, Tagging(fact_canon=[merged]), request_id='r2')
    assert asked(gateway) == [CANON, ARBITER] and 'S1. Ганна · одяг: Сукня' in text_of(gateway, ARBITER)[0]
    found = shown(repo, story, scenes[1])
    assert found['findings'] == [] and [row['key'] for row in found['dismissed']] == [key]


def drop_without_label(repo, story, key):
    """The judge's «drop» as saved before the fields had labels: the hash is of the prose alone."""
    view, finding = repo.context_view(story), rows.load_findings(repo, story)[key]
    prose = view.read_text(view.peek_scene(finding.scene_id).heads['prose'])
    rows.set_judge(repo, story, {key: FindingJudge(
        decision='drop', reason='бо', model='m', prompt_id='p', at='t', scene_prose_sha=text_sha(prose),
        source_paragraph_sha=text_sha(source_paragraph(view, finding.source, finding.book.quote)))})


@pytest.mark.req('FACT-CHECK')
def test_decision_made_without_the_label_is_asked_again(tmp_path):
    repo, story, scenes = hero_book(tmp_path)
    check(repo, story, Tagging())
    key, = rows.load_findings(repo, story)
    drop_without_label(repo, story, key)
    row, = shown(repo, story, scenes[1])['findings']
    assert (row['pending'], row['judge']) == (True, None)
    _, gateway = check(repo, story, Tagging(fact_judge=[decisions((1, 'drop'))]), request_id='r2')
    assert asked(gateway) == [JUDGE] and shown(repo, story, scenes[1])['findings'] == []


@pytest.mark.req('FACT-CHECK')
def test_decision_with_the_label_outlives_a_rename(tmp_path):
    repo, story, scenes = hero_book(tmp_path)
    _, gateway = check(repo, story, Tagging(fact_judge=[decisions((1, 'drop'))]))
    saved, = rows.load_findings(repo, story).values()
    assert asked(gateway)[-1] == JUDGE and saved.judge.decision == 'drop'
    publish_cards(repo, repo.get_story(story), [card('id-a', 'Ганна'), CARDS[1]])
    approve_links(repo, story)
    assert shown(repo, story, scenes[1])['findings'] == []


@pytest.mark.req('FACT-CHECK')
def test_two_heroes_with_one_text_and_quote_keep_their_own(tmp_path):
    repo, story, scenes = book(tmp_path, 2, facts=False)
    publish_cards(repo, repo.get_story(story), list(CARDS))
    both = [field(repo, scenes[1], 'нічого', 'id-a', 'carried'), field(repo, scenes[1], 'нічого', 'id-b', 'carried')]
    # One claim id is made of the text and the quote, so the second hero's record gets its own.
    both[1] = both[1].model_copy(update={'claim_id': 'mc_b', 'event_id': 'me_b'})
    journals(repo, story, scenes, [], both)
    layer(repo, repo.get_scene(scenes[0]), rows=[('Анна носить ключ', QUOTE)])

    class Anna(Checker):
        def stream(self, context, cancel):
            if context.stage == TAGS:
                self.replies[TAGS] = [tagged(context.user_text.replace('Анна носить', 'Анна не має'))]
            return super().stream(context, cancel)
    _, gateway = check(repo, story, Anna())
    assert '1. Факт сцени: Анна · при собі: нічого (цитата: Том — брат Анни.)' in text_of(gateway, JUDGE)[0].splitlines()
    row, = shown(repo, story, scenes[1])['findings']
    assert (row['own']['slot_name'], row['own']['slot_owner']) == ('carried', 'Анна')


@pytest.mark.req('FACT-CHECK')
def test_shown_sides_name_the_field(tmp_path):
    repo, story, scenes = hero_book(tmp_path)
    check(repo, story, Tagging())
    row, = shown(repo, story, scenes[1])['findings']
    assert (row['own']['slot_name'], row['own']['slot_owner']) == ('clothing', 'Анна')
    assert (row['book']['slot_name'], row['book']['slot_owner']) == (None, None)


@pytest.mark.req('FACT-CHECK')
def test_run_resumed_after_the_merging_keeps_the_bound(tmp_path, monkeypatch):
    repo, story, scenes = hero_book(tmp_path)
    bound = fact_check_plan(repo, story)['calls_bound']
    worker, run = start(repo, story, gateway := Tagging())
    real = stages.execute_stage

    def dies(repo_, scene_id, stage, *args, **kwargs):
        attempt = real(repo_, scene_id, stage, *args, **kwargs)
        if stage == ARBITER:
            raise Crash()
        return attempt
    monkeypatch.setattr(stages, 'execute_stage', dies)
    with pytest.raises(Crash):
        drive(worker, run.id)
    monkeypatch.setattr(stages, 'execute_stage', real)
    # The merged names of a run started before the change know no card name.
    rows.save_canon(repo, story, rows.load_canon(repo, story).model_copy(update={'map': {'Анна': 'Героїня'}, 'names_sha': '0' * 64}))
    publish_cards(repo, repo.get_story(story), [card('id-a', 'Ганна'), CARDS[1]])
    approve_links(repo, story)
    worker.recover_interrupted()
    worker.resume(run.id)
    run = drive(worker, run.id)
    assert run.state == 'completed' and (asked(gateway), summary(run)['calls'], bound) == ([TAGS, CANON, ARBITER], 3, 36)
