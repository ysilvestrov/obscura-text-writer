import json
import pytest
from storygen.domain import Scene


def scenes():
    return [Scene(id=str(i),story_id='story',title=str(i),position=i,character_ids=['A']) for i in range(3)]


def cards():
    from storygen.characters.models import load_characters
    return load_characters(json.dumps([{'schema_version':2,'id':'A','name':'Анна','entries':[
        {'id':'known','text':'Фотографка','availability':'timeless','available_from_scene_id':None,'origin':'author','sources':[]},
        {'id':'future','text':'ТАЄМНИЦЯ ФІНАЛУ','availability':'from_scene','available_from_scene_id':'2','origin':'author','sources':[]},
        {'id':'unknown','text':'Непозначений опис','availability':'book_start','available_from_scene_id':None,'origin':'author','sources':[]}]}]))


def test_future_fact_excluded_until_its_stable_scene():
    from storygen.characters.projection import project_characters
    for index in (0,1,2):
        result=project_characters(cards(),scenes(),str(index))
        assert ('ТАЄМНИЦЯ ФІНАЛУ' in result.text)==(index==2)
        assert 'Фотографка' in result.text and result.warnings==[]
        assert ('future' in result.included_entry_ids)==(index==2)
    reordered=scenes();reordered[2].position=0;reordered[0].position=1;reordered[1].position=2
    assert 'ТАЄМНИЦЯ ФІНАЛУ' in project_characters(cards(),reordered,'0').text


def test_empty_projection_never_falls_back_and_bad_anchor_rejects():
    from storygen.characters.projection import project_characters
    value=cards();value[0].entries=value[0].entries[1:2]
    assert 'ТАЄМНИЦЯ ФІНАЛУ' not in project_characters(value,scenes(),'0').text
    removed=scenes()[:2]
    with pytest.raises(ValueError):project_characters(value,removed,'0')
    only_b=scenes();only_b[0].character_ids=['B']
    assert 'ТАЄМНИЦЯ ФІНАЛУ' not in project_characters(value,only_b,'0').text


def dated_card():
    from storygen.characters.models import load_characters
    def entry(id,text,availability,scene=None):
        return {'id':id,'text':text,'availability':availability,'available_from_scene_id':scene,'origin':'author','sources':[]}
    # Stored out of order: the newest scene first, the old state between the others.
    return load_characters(json.dumps([{'schema_version':2,'id':'A','name':'Анна','entries':[
        entry('late','Працює в порту','from_scene','2'),entry('old','Живе з сестрою','unclassified'),
        entry('always','Говорить уривчасто','timeless'),entry('early','Має шрам','from_scene','1'),
        entry('start','У сварці з Марком','book_start'),entry('late2','Таємниця: шпигунка','from_scene','2')]}]))


@pytest.mark.req('CHARACTER-TIME')
@pytest.mark.parametrize('scene,language,text',[
    ('2','uk','ПЕРСОНАЖ: Анна\nПОЗАЧАСОВІ ВІДОМОСТІ\n— Говорить уривчасто\n\n'
        'СТАНОМ НА ПОЧАТОК ЦІЄЇ КНИГИ, ДО СЦЕНИ 1. Пізніші події та відомості нижче важливіші за цей опис:\n— Живе з сестрою\n— У сварці з Марком\n\n'
        'ВІД СЦЕНИ 2. Важливіше за ранішні відомості; авторська вказівка, не доказ минулих подій:\n— Має шрам\n\n'
        'ВІД СЦЕНИ 3. Важливіше за ранішні відомості; авторська вказівка, не доказ минулих подій:\n— Працює в порту\n— Таємниця: шпигунка'),
    ('1','en','CHARACTER: Анна\nTIMELESS DETAILS\n— Говорить уривчасто\n\n'
        'AS OF THE BEGINNING OF THIS BOOK, BEFORE SCENE 1. Later events and the details below outweigh this description:\n— Живе з сестрою\n— У сварці з Марком\n\n'
        'FROM SCENE 2. Outweighs the earlier details; an author note, not evidence of past events:\n— Має шрам'),
])
def test_each_category_has_its_heading_from_the_oldest_to_the_newest(scene,language,text):
    from storygen.characters.projection import project_characters
    result=project_characters(dated_card(),scenes(),scene,language)
    assert (result.text,result.warnings)==(text,[])


@pytest.mark.req('CHARACTER-TIME')
def test_moved_scenes_give_the_headings_their_new_numbers():
    from storygen.characters.projection import project_characters
    moved=scenes();moved[2].position=0;moved[0].position=1;moved[1].position=2
    text=project_characters(dated_card(),moved,'1').text
    assert [line.split('.')[0] for line in text.splitlines() if line.startswith('ВІД СЦЕНИ')]==['ВІД СЦЕНИ 1','ВІД СЦЕНИ 3']
    assert text.index('— Працює в порту')<text.index('— Має шрам')


@pytest.mark.req('CHARACTER-TIME')
def test_a_character_first_met_later_still_gets_the_start_of_the_book():
    from storygen.characters.projection import project_characters
    later=scenes();later[0].character_ids=['B'];later[1].character_ids=['B']
    card=dated_card();card[0].entries=[entry for entry in card[0].entries if entry.id=='start']
    assert project_characters(card,later,'2').text==('ПЕРСОНАЖ: Анна\n'
        'СТАНОМ НА ПОЧАТОК ЦІЄЇ КНИГИ, ДО СЦЕНИ 1. Пізніші події та відомості нижче важливіші за цей опис:\n— У сварці з Марком')
