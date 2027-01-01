import pytest
from storygen.authoring.imports import SourceFile,import_sources
from storygen.domain import StoryCreate
from storygen.storage.repository import Repository
from storygen.characters.models import load_characters

TEXT="""## Персонажі

## Лєра
Фотографка. Точний опис.

### Звички
Любить ранкову каву.

## Марія:
Сестра Лєри.
"""
PLAN='Сцена 1: Дзвінок\nХто бере участь: Лєра, Марія.'


@pytest.mark.parametrize('characters_first',[False,True])
def test_character_import_creates_proven_cards_and_fills_scene_cast(tmp_path,characters_first):
    repo=Repository(tmp_path);story=repo.create_story(StoryCreate(title='Твір'))
    files=[SourceFile(name='plan.md',raw=PLAN.encode()),SourceFile(name='characters.md',raw=TEXT.encode(),kind='source_characters')]
    if characters_first:files.reverse()
    result=import_sources(repo,story.id,files)
    actual=repo.get_story(story.id)
    assert actual.characters_version_id is not None
    cards=load_characters(repo.read_text(actual.characters_version_id))
    assert [c.name for c in cards]==['Лєра','Марія']
    assert '### Звички' in cards[0].entries[0].text
    for card in cards:
        entry=card.entries[0]
        assert entry.availability=='book_start' and entry.origin=='imported'
        assert entry.text==entry.sources[0].quote
        assert entry.text in repo.read_text(entry.sources[0].version_id)
    assert repo.list_scenes(story.id)[0].character_ids==[c.id for c in cards]
    assert result.created_character_cards==2


def test_existing_cards_never_overwritten_on_reimport(tmp_path):
    repo=Repository(tmp_path);story=repo.create_story(StoryCreate(title='Твір'))
    import_sources(repo,story.id,[SourceFile(name='chars.md',raw=TEXT.encode(),kind='source_characters')])
    original=load_characters(repo.read_text(repo.get_story(story.id).characters_version_id))
    result=import_sources(repo,story.id,[SourceFile(name='changed.md',raw='## Інший\nНовий опис.'.encode(),kind='source_characters')])
    actual=load_characters(repo.read_text(repo.get_story(story.id).characters_version_id))
    assert actual[:len(original)]==original
    assert actual[-1].name=='Інший' and result.created_character_cards==1


def test_unstructured_source_kept_with_actionable_warning(tmp_path):
    repo=Repository(tmp_path);story=repo.create_story(StoryCreate(title='Твір'))
    result=import_sources(repo,story.id,[SourceFile(name='chars.txt',raw='Просто опис без заголовків.'.encode(),kind='source_characters')])
    assert repo.get_story(story.id).characters_version_id is None
    assert any('заголовк' in w for w in result.warnings)


def test_mixed_alphabet_warning_does_not_guess_name():
    from storygen.characters.importing import cards_from_markdown
    cards,warnings=cards_from_markdown('## Cлужанки:\nТочний опис.','source')
    assert cards[0]['name']=='Cлужанки'
    assert any('латин' in warning and 'кирил' in warning for warning in warnings)


@pytest.mark.req('CHARACTER-NAMES')
def test_import_warns_about_shared_names_and_card_name_wins_in_plan(tmp_path):
    # CHARACTER-NAMES-S06: the import result carries the characters page warnings; the card name resolves the plan.
    repo=Repository(tmp_path);story=repo.create_story(StoryCreate(title='Агенти'))
    cards="## Айя\nАгентка.\n\n## Айя-бот\nІнше ім'я: Айя\nПомічник.\n"
    result=import_sources(repo,story.id,[SourceFile(name='chars.md',raw=cards.encode(),kind='source_characters'),
        SourceFile(name='plan.md',raw='Сцена 1: Зустріч\nХто бере участь: Айя, Айя-бот.'.encode())])
    shadowed='Ім’я «Айя» є основним ім’ям картки «Айя» та іншим ім’ям карток: Айя-бот; у плані воно означає основну картку.'
    assert shadowed in result.files[0].warnings and shadowed in result.warnings
    saved=load_characters(repo.read_text(repo.get_story(story.id).characters_version_id))
    assert repo.list_scenes(story.id)[0].character_ids==[c.id for c in saved]


def parts_of(text):
    from storygen.characters.importing import cards_from_markdown
    cards,warnings=cards_from_markdown(text,'source')
    for card in cards:
        for entry in card['entries']:
            assert entry['sources']==[{'version_id':'source','quote':entry['text']}]
            assert entry['text'] in text
    return [(card['name'],[(entry['availability'],entry['text']) for entry in card['entries']]) for card in cards],warnings


@pytest.mark.req('CHARACTER-IMPORT')
@pytest.mark.parametrize('body,entries',[
    ('### Позачасове\nСпокійна.\n\n### На початок книги\nВік: 30',[('timeless','Спокійна.'),('book_start','Вік: 30')]),
    ('### **Станом на початок книги:** ###\nВік: 30\n\n#### ПОЗАЧАСОВІ ВІДОМОСТІ\nСпокійна.',[('book_start','Вік: 30'),('timeless','Спокійна.')]),
    ('### Timeless\nCalm.\n### At the start of the book\nAge: 30',[('timeless','Calm.'),('book_start','Age: 30')]),
    ('### Timeless details\nCalm.\n### As of the beginning of the book\nAge: 30',[('timeless','Calm.'),('book_start','Age: 30')]),
    ('### Позачасове\nСпокійна.',[('timeless','Спокійна.')]),
    ('Фотографка.\n\n### Позачасове\nСпокійна.',[('book_start','Фотографка.'),('timeless','Спокійна.')]),
    ('### Позачасове\n\n### На початок книги\nВік: 30',[('book_start','Вік: 30')]),
    ('### Позачасове\nСпокійна.\n\n### Звички\nЛюбить каву.\n\n### На початок книги\nВік: 30',
     [('timeless','Спокійна.\n\n### Звички\nЛюбить каву.'),('book_start','Вік: 30')]),
    ('Фотографка.\n\n### Звички\nЛюбить каву.',[('book_start','Фотографка.\n\n### Звички\nЛюбить каву.')]),
])
def test_category_subheadings_sort_the_details_of_a_card(body,entries):
    assert parts_of('## Лєра\n'+body+'\n\n## Марія\nСестра Лєри.')==([('Лєра',entries),('Марія',[('book_start','Сестра Лєри.')])],[])


@pytest.mark.req('CHARACTER-IMPORT')
def test_a_card_of_empty_parts_and_a_subheading_before_the_first_name_give_nothing():
    text='# Персонажі\n\n### Позачасове\nПояснення.\n\n## Лєра\n### Позачасове\n\n### На початок книги\n\n## Марія\nСестра.'
    assert parts_of(text)==([('Марія',[('book_start','Сестра.')])],[])


@pytest.mark.req('CHARACTER-IMPORT')
def test_a_category_at_the_level_of_names_is_a_card_with_a_warning():
    from storygen.web.localization import diagnostic
    cards,warnings=parts_of('## Лєра\nФотографка.\n\n## Позачасове\nСпокійна.')
    assert cards==[('Лєра',[('book_start','Фотографка.')]),('Позачасове',[('book_start','Спокійна.')])]
    assert warnings==['Заголовок «Позачасове» стоїть на рівні імен, тому став окремою карткою. Якщо це категорія, зробіть його підзаголовком під іменем героя.']
    assert diagnostic(warnings[0],'en')=='The heading “Позачасове” is at the level of names, so it became a card of its own. If it is a category, make it a subheading under the character’s name.'


@pytest.mark.req('CHARACTER-IMPORT')
def test_the_import_result_explains_the_categories(tmp_path):
    repo=Repository(tmp_path);story=repo.create_story(StoryCreate(title='Твір'))
    result=import_sources(repo,story.id,[SourceFile(name='chars.md',raw=TEXT.encode(),kind='source_characters')])
    assert result.warnings==['Створено нових карток персонажів: 2. Опис у картках — це стан на початок книги, крім частини «Позачасове». '
        'Те, що змінюється або відкривається пізніше, додайте окремою відомістю «На початок сцени».']
