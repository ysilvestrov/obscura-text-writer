from importlib.resources import files
import pytest

from fastapi.testclient import TestClient
from storygen.application.settings import AppSettings
from storygen.authoring.imports import SourceFile,import_sources
from storygen.characters.age import entry_age
from storygen.characters.models import load_characters
from storygen.domain import StoryCreate
from storygen.web.app import create_app


def test_downloadable_templates_import_with_cast_and_overnight_timing(tmp_path):
    app=create_app(AppSettings(data_dir=tmp_path))
    assets=files('storygen.web').joinpath('static','templates')
    with TestClient(app,base_url='http://127.0.0.1:8765') as client:
        inputs=[]
        for name,kind in [('story-plan.md','source_plan'),('characters.md','source_characters')]:
            response=client.get('/static/templates/'+name)
            assert response.status_code==200
            assert response.content==assets.joinpath(name).read_bytes()
            response.content.decode('utf8')
            inputs.append(SourceFile(name=name,kind=kind,raw=response.content))
        repo=app.state.repo
        story=repo.create_story(StoryCreate(title='Перевірка шаблонів'))
        import_sources(repo,story.id,inputs)
        scenes=repo.list_scenes(story.id)
        assert len(scenes)==2
        assert scenes[0].title=='Зустріч' and scenes[1].title=='Нічна розмова'
        cards=load_characters(repo.read_text(repo.get_story(story.id).characters_version_id))
        assert [c.name for c in cards]==['Олена','Марко']
        assert all(s.character_ids==[c.id for c in cards] for s in scenes)
        assert 'Початок: день 1, 23:40' in scenes[1].beats
        assert 'Кінець: день 2, 00:20' in scenes[1].beats
        assert [[e.availability for e in c.entries] for c in cards]==[['timeless','book_start']]*2
        page=client.get('/stories/'+story.id).text
        assert 'href="/static/templates/story-plan.md" download="obscura-plan.md"' in page
        assert 'href="/static/templates/characters.md" download="obscura-characters.md"' in page


@pytest.mark.req('BOOK-STRUCTURE')
@pytest.mark.parametrize('name,language,heading,first_scene,part,titles',[
    ('story-plan.md','uk','# Частина 1: Назва','## Сцена 1: Зустріч','Назва',['Зустріч','Нічна розмова']),
    ('story-plan-en.md','en','# Part 1: Title','## Scene 1: The meeting','Title',['The meeting','A night conversation'])])
def test_the_part_heading_the_plan_template_explains_makes_a_part(tmp_path,name,language,heading,first_scene,part,titles):
    from storygen.book.structure import effective_structure
    from storygen.storage.repository import Repository
    text=files('storygen.web').joinpath('static','templates',name).read_text('utf8')
    assert text.count(heading)==1  # named in the instructions; the examples themselves have no parts
    assert text.count('\n'+first_scene+'\n')==1
    repo=Repository(tmp_path)
    story=repo.create_story(StoryCreate(title='Частини',language=language))
    plan=text.replace('\n'+first_scene+'\n','\n'+heading+'\n\n'+first_scene+'\n')
    import_sources(repo,story.id,[SourceFile(name=name,kind='source_plan',raw=plan.encode('utf8'))])
    scenes=repo.list_scenes(story.id)
    assert [s.title for s in scenes]==titles
    assert [p.title for p in effective_structure(repo.get_story(story.id),scenes).parts]==[part]


def test_characters_template_marks_protagonist_and_explains_acquaintances(tmp_path):
    from storygen.characters.acquaintance import known_names_line, protagonist
    from storygen.storage.repository import Repository
    assets=files('storygen.web').joinpath('static','templates')
    text=assets.joinpath('characters.md').read_text(encoding='utf-8')
    repo=Repository(tmp_path)
    story=repo.create_story(StoryCreate(title='Герой шаблону'))
    import_sources(repo,story.id,[SourceFile(name='characters.md',kind='source_characters',raw=text.encode())])
    cards=load_characters(repo.read_text(repo.get_story(story.id).characters_version_id))
    assert [c.name for c in cards]==['Олена','Марко']
    assert protagonist(cards,[])==(cards[0].id,[])
    hero_lines=[line for entry in cards[0].entries for line in entry.text.splitlines()]
    assert [known_names_line(line) for line in hero_lines if known_names_line(line) is not None]==[
        ['[Імена через кому','точно як у заголовках','видаліть рядок','якщо героїня знайомиться з усіма в історії.]']]
    assert not any(known_names_line(line) is not None for entry in cards[1].entries for line in entry.text.splitlines())
    assert '- Рядок «Знайомий з:» перелічує імена тих, кого персонаж знає ще до першої сцени; знайомство взаємне.' in text
    assert '- Головного героя позначте в його картці рядком «Роль у творі: Головна героїня»' in text


def test_character_template_age_line_matches_the_minors_guard(tmp_path):
    raw=files('storygen.web').joinpath('static','templates','characters.md').read_text('utf8')
    placeholder='Вік: [Число років на початку історії або «дорослий».]'
    assert raw.count(placeholder)==2
    app=create_app(AppSettings(data_dir=tmp_path))
    repo=app.state.repo
    verdicts=[]
    for value in (None,'34','дорослий','16'):
        text=raw if value is None else raw.replace(placeholder,'Вік: '+value)
        story=repo.create_story(StoryCreate(title='Вік '+str(value)))
        import_sources(repo,story.id,[SourceFile(name='characters.md',kind='source_characters',raw=text.encode('utf8'))])
        cards=load_characters(repo.read_text(repo.get_story(story.id).characters_version_id))
        verdicts.append([entry_age(c.entries[1].text) for c in cards])
    assert verdicts==[['unknown','unknown'],['adult','adult'],['adult','adult'],['minor','minor']]
    plan=files('storygen.web').joinpath('static','templates','story-plan.md').read_text('utf8')
    assert 'рейтинг' in plan and 'налаштуваннях твору' in plan


@pytest.mark.req('LOCATION-ENTRIES')
@pytest.mark.parametrize('name,language,paths',[('locations.md','uk',['Дім','Дім / Кухня']),('locations-en.md','en',['Home','Home / Kitchen'])])
def test_locations_template_imports_without_warnings(tmp_path,name,language,paths):
    from storygen.storage.locations import load_locations
    app=create_app(AppSettings(data_dir=tmp_path))
    assets=files('storygen.web').joinpath('static','templates')
    with TestClient(app,base_url='http://127.0.0.1:8765') as client:
        response=client.get('/static/templates/'+name)
        assert (response.status_code,response.content)==(200,assets.joinpath(name).read_bytes())
        repo=app.state.repo
        story=repo.create_story(StoryCreate(title='Шаблон локацій',language=language))
        result=import_sources(repo,story.id,[SourceFile(name=name,kind='source_locations',raw=response.content)])
        item=result.files[0]
        # The 7 bracket lines become entries when the template is imported unedited; its first bullet says so.
        assert (item.status,item.warnings,item.added_entries,item.conflicts,item.skipped_repeats)==('imported',[],7,0,0)
        with repo.db.connection() as db:
            cards=list(load_locations(db,story.id).values())
        assert [(c.path,[e.aspect for e in c.entries]) for c in cards]==[
            (paths[0],['walls','smell_sound']),(paths[1],['layout','floor','furniture','appliances','windows'])]
        page=client.get('/stories/'+story.id).text
        assert f'href="/static/templates/{name}" download="obscura-locations.md"' in page


@pytest.mark.req('CARD-PHRASING')
@pytest.mark.parametrize('name,labels',[
    ('characters.md',['Звичний одяг','Голос і звички','Зразки реплік']),
    ('characters-en.md',['Usual clothing','Voice and habits','Sample lines'])])
def test_voice_samples_and_clothing_are_separate_fields_of_a_card(tmp_path,name,labels):
    from storygen.characters.layers import effective_card,split_fields
    from storygen.characters.models import CharacterEntry
    from storygen.storage.repository import Repository
    raw=files('storygen.web').joinpath('static','templates',name).read_bytes()
    repo=Repository(tmp_path)
    story=repo.create_story(StoryCreate(title='Поля шаблону'))
    import_sources(repo,story.id,[SourceFile(name=name,kind='source_characters',raw=raw)])
    cards=load_characters(repo.read_text(repo.get_story(story.id).characters_version_id))
    found=[[block.label for block in split_fields(card.entries[0].text) if block.label in labels] for card in cards]
    assert found==[labels,labels]
    layer={'story_id':'one','number':1,'revealed':None,'later':False,'world':False}
    old=cards[0].entries[0].model_dump()|{'id':'old','inherited':layer}
    new=old|{'id':'new','inherited':None,'text':labels[2]+': «Ні.»'}
    card=cards[0].model_copy(update={'entries':[CharacterEntry.model_validate(old),CharacterEntry.model_validate(new)]})
    kept=[block.label for entry in effective_card(card,{},None).entries for block in split_fields(entry.text) if block.label in labels]
    assert kept==labels
    assert [entry.text.count(labels[2]+':') for entry in effective_card(card,{},None).entries]==[0,1]


@pytest.mark.req('CHARACTER-IMPORT')
@pytest.mark.parametrize('name,timeless,start',[
    ('characters.md',['Роль у творі','Зовнішність','Звичний одяг','Характер','Голос і звички','Зразки реплік','Важливі обмеження'],
     ['Вік','Заняття та навички','Бажання та мотивація','Страх або внутрішня суперечність','Стосунки','Знайомий з','Що знає на початку']),
    ('characters-en.md',['Role in the story','Appearance','Usual clothing','Character','Voice and habits','Sample lines','Important constraints'],
     ['Age','Occupation and skills','Desire and motivation','Fear or inner conflict','Relationships','Knows','Knows at the start'])])
def test_the_templates_sort_the_fields_by_category(name,timeless,start):
    from storygen.characters.importing import cards_from_markdown
    text=files('storygen.web').joinpath('static','templates',name).read_text('utf8')
    cards,warnings=cards_from_markdown(text,'source')
    hero,other=[[(e['availability'],[line.split(':')[0] for line in e['text'].splitlines()]) for e in card['entries']] for card in cards]
    assert hero==[('timeless',timeless),('book_start',start)]
    # The second character has no line of acquaintances.
    assert other==[('timeless',timeless),('book_start',start[:5]+start[6:])]
    assert warnings==[]
    assert all(e['sources'][0]['quote']==e['text'] and e['text'] in text for card in cards for e in card['entries'])
