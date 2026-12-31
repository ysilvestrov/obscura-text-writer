"""CARD-PHRASING: the built-in prompts ask to embody a character card, not to retell it (#697)."""
import pytest

from storygen.application.writing_context import writing_context
from storygen.authoring.blueprints import save_role_settings
from storygen.generation.context import build_context
from storygen.generation.prompts import default_prompt
from storygen.language import load_prompt
from storygen.prompt_contracts import expected_contract
from tests.generation.test_writer_day_change import role, two_scenes, with_brief

WRITER = {
    'uk': 'Картки персонажів і завдання — відомості для тебе, а не готові фрази для тексту. Сталу рису (манеру говорити, звичку, вдачу, зовнішність) показуй репліками, їхнім ритмом і вчинками: не повторюй формулювань картки чи завдання й не пояснюй рису словами оповідача. Зразки реплік у картці — взірець голосу: пиши в цьому дусі нові репліки, а самих зразків не вставляй. Репліку, яку план або завдання прямо наводить для цієї сцени, збережи. Імена, числа, назви й факти передавай точно. Одяг і зовнішність згадуй, коли вони важать для дії чи враження, і власними словами.',
    'en': "Character cards and the brief are information for you, not ready-made phrases for the text. Show a stable trait (a manner of speaking, a habit, temperament, appearance) through lines of dialogue, their rhythm and actions: do not repeat the wording of the card or the brief, and do not explain the trait in the narrator's words. Sample lines in a card are a model of the voice: write new lines in that spirit and do not insert the samples themselves. Keep a line that the plan or the brief explicitly gives for this scene. Convey names, numbers, titles and facts exactly. Mention clothing and appearance when they matter to the action or the impression, and in your own words.",
}
BRIEF = {
    'uk': 'Картки персонажів письменник отримує окремо: не переписуй із них у beats і constraints сталих рис, манери мовлення, зовнішності, звичок і зразків реплік. Пиши лише те, що в цій сцені інакше або без чого подія незрозуміла, — коротко й власними словами. Стану на початок сцени й реплік, прямо наведених у плані, це не стосується: їх передавай, як сказано вище й у плані.',
    'en': 'The writer receives the character cards separately: do not copy stable traits, manner of speaking, appearance, habits or sample lines from them into beats and constraints. Write only what is different in this scene or what the event cannot be understood without, briefly and in your own words. This does not apply to the state at the start of the scene or to lines the plan gives explicitly: convey them as stated above and in the plan.',
}
REWRITE = {
    'uk': 'Картки персонажів і завдання, якщо воно є, — відомості для тебе, а не готові фрази. У тексті, який змінюєш, показуй сталу рису репліками, їхнім ритмом і вчинками, не повторюй їхніх формулювань і не вставляй зразків реплік із картки. Місць, яких вказівки не стосуються, заради цього правила не змінюй. Якщо вказівка просить саме такого формулювання, виконай вказівку.',
    'en': 'Character cards and the brief, if there is one, are information for you, not ready-made phrases. In the text you change, show a stable trait through lines of dialogue, their rhythm and actions; do not repeat their wording or insert sample lines from a card. Do not change places the instructions do not concern for the sake of this rule. If an instruction asks for exactly such wording, follow the instruction.',
}
JSON_MARK = {'uk': 'Поверни лише JSON', 'en': 'Return only JSON'}
LANGUAGES = pytest.mark.parametrize('language', ['uk', 'en'])


def custom(repo, story, stage):
    settings = role()
    ref = repo.save_version(story.id, None, 'prompt', 'Власна інструкція автора.', [], prompt_contract=expected_contract(stage, settings))
    return settings.model_copy(update={'prompt_version_id': ref.id})


def system(repo, scene, stage, settings=None, **extra):
    return build_context(repo, scene.id, stage, settings or role(), **extra).system_text


def with_draft(repo, story, scene):
    scene = with_brief(repo, story, scene)
    draft = repo.save_version(story.id, scene.id, 'draft', 'Анна йде.', [scene.heads['brief']])
    repo.set_head(scene.id, 'draft', draft.id, scene.revision)
    return repo.get_scene(scene.id), draft


@pytest.mark.req('CARD-PHRASING')
@LANGUAGES
def test_new_versions_are_the_earlier_ones_plus_the_rule(language):
    assert load_prompt('writer_v4', language) == load_prompt('writer_v3', language)[:-1] + ' ' + WRITER[language] + '\n'
    before, after = load_prompt('brief_v3', language).split(JSON_MARK[language])
    assert load_prompt('brief_v4', language) == before + BRIEF[language] + ' ' + JSON_MARK[language] + after
    assert load_prompt('assisted_writer_v2', language) == load_prompt('assisted_writer_v1', language) + REWRITE[language] + '\n'


@pytest.mark.req('CARD-PHRASING')
@LANGUAGES
def test_requests_of_a_story_without_custom_prompts_carry_the_rule(tmp_path, language):
    repo, story, _, scene = two_scenes(tmp_path, language=language)
    assert default_prompt('draft', language) == load_prompt('writer_v4', language)
    assert default_prompt('brief', language) == load_prompt('brief_v4', language)
    assert BRIEF[language] in system(repo, scene, 'brief')
    scene, draft = with_draft(repo, story, scene)
    assert WRITER[language] in system(repo, scene, 'draft')
    assert REWRITE[language] in system(repo, scene, 'rewrite', editor_source_id=draft.id)


@pytest.mark.req('CARD-PHRASING')
def test_a_custom_writer_prompt_changes_only_the_draft(tmp_path):
    repo, story, _, scene = two_scenes(tmp_path)
    own = custom(repo, story, 'draft')
    assert BRIEF['uk'] in system(repo, scene, 'brief')
    scene, draft = with_draft(repo, story, scene)
    text = system(repo, scene, 'draft', own)
    assert text.startswith('Власна інструкція автора.') and WRITER['uk'] not in text
    assert REWRITE['uk'] in system(repo, scene, 'rewrite', own, editor_source_id=draft.id)


@pytest.mark.req('CARD-PHRASING')
def test_a_custom_planner_prompt_changes_only_the_brief(tmp_path):
    repo, story, _, scene = two_scenes(tmp_path)
    text = system(repo, scene, 'brief', custom(repo, story, 'brief'))
    assert text.startswith('Власна інструкція автора.') and BRIEF['uk'] not in text
    assert WRITER['uk'] in system(repo, with_brief(repo, story, scene), 'draft')


@pytest.mark.req('CARD-PHRASING')
@LANGUAGES
def test_the_scene_outline_prompt_has_no_rule(language):
    assert WRITER[language] not in default_prompt('outliner', language)


@pytest.mark.req('CARD-PHRASING')
def test_a_chat_gets_the_rule_and_existing_texts_do_not_depend_on_the_prompt(tmp_path):
    repo, story, _, scene = two_scenes(tmp_path)
    save_role_settings(repo, story.id, 'writer', role(), repo.get_story(story.id).revision)
    assert WRITER['uk'] in writing_context(repo, scene.id)['instructions']
    scene = with_brief(repo, story, scene)
    for stage in ('brief', 'draft'):
        bundle = build_context(repo, scene.id, stage, role())
        assert [id for id in [*bundle.input_refs, *bundle.dependency_snapshot.refs] if repo.get_version(id).kind == 'prompt'] == []
