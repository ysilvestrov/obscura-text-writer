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
        {'id':'unknown','text':'Непозначений опис','availability':'unclassified','available_from_scene_id':None,'origin':'author','sources':[]}]}]))


def test_future_fact_excluded_until_its_stable_scene_and_unknown_warns():
    from storygen.characters.projection import project_characters
    for index in (0,1,2):
        result=project_characters(cards(),scenes(),str(index))
        assert ('ТАЄМНИЦЯ ФІНАЛУ' in result.text)==(index==2)
        assert 'Фотографка' in result.text and result.warnings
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


def unmarked_card(id,name,availability='unclassified',extra=()):
    from storygen.characters.models import CharacterRecord,CharacterEntry
    return CharacterRecord(id=id,name=name,entries=[CharacterEntry(id=id+'-e',text='Опис '+name,availability=availability,origin='author'),*extra])


def cast_scene(ids):
    return [Scene(id='s',story_id='story',title='s',position=0,character_ids=list(ids))]


def test_unmarked_warning_names_scene_characters_with_unclassified_entries():
    from storygen.characters.projection import project_characters
    cards=[unmarked_card('a','Дарина'),unmarked_card('b','Гліб','timeless'),unmarked_card('c','Микола Іванович'),unmarked_card('d','Поза сценою')]
    assert project_characters(cards,cast_scene('abc'),'s').warnings==[
        'Не розмічено відомості про персонажів: Дарина, Микола Іванович. Через це текст сцени може містити спойлери.']


def test_unmarked_warning_uses_the_name_current_in_the_scene():
    from storygen.characters.models import CharacterEntry
    from storygen.characters.projection import project_characters
    renamed=CharacterEntry(id='n',text='Інше ім’я: Ліна',availability='from_scene',available_from_scene_id='s',origin='author')
    assert project_characters([unmarked_card('a','Анна',extra=[renamed])],cast_scene('a'),'s').warnings==[
        'Не розмічено відомості про персонажів: Ліна. Через це текст сцени може містити спойлери.']


def test_no_unmarked_warning_when_every_entry_is_marked():
    from storygen.characters.projection import project_characters
    assert project_characters([unmarked_card('a','Анна','timeless')],cast_scene('a'),'s').warnings==[]


def test_unmarked_warning_lists_ten_names_then_the_rest_count():
    from storygen.characters.projection import unmarked_warning
    ten=[f'Ім{i}' for i in range(10)]
    assert unmarked_warning(ten)==('Не розмічено відомості про персонажів: '+', '.join(ten)+
        '. Через це текст сцени може містити спойлери.')
    assert unmarked_warning(ten+['Зайвий'])==('Не розмічено відомості про персонажів: '+', '.join(ten)+
        ' (+1). Через це текст сцени може містити спойлери.')


def test_unmarked_warning_caps_each_shown_name_at_100_characters():
    from storygen.characters.projection import unmarked_warning
    assert unmarked_warning(['А'*101,'Б'*100])==('Не розмічено відомості про персонажів: '+'А'*100+'…, '+'Б'*100+
        '. Через це текст сцени може містити спойлери.')
