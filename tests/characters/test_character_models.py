import json
import pytest


@pytest.mark.req('CHARACTER-TIME')
def test_legacy_card_tells_the_start_of_the_book_without_rewriting_text():
    from storygen.characters.models import load_characters
    raw=json.dumps([{'id':'A','name':'Анна','description':'Знайомиться з B у фіналі.',
        'sources':[{'version_id':'source','quote':'Анна'}]}])
    first=load_characters(raw)
    assert first==load_characters(raw)
    assert first[0].entries[0].availability=='book_start'
    assert first[0].entries[0].text=='Знайомиться з B у фіналі.'


@pytest.mark.parametrize('changes',[
    {'availability':'from_scene','available_from_scene_id':None},
    {'availability':'timeless','available_from_scene_id':'scene'},
    {'available_from_scene_id':'scene'},
    {'availability':'unknown'},
    {'origin':'imported','sources':[]},
    {'text':' '},
])
def test_invalid_temporal_entry_rejected(changes):
    from storygen.characters.models import CharacterEntry
    value={'id':'entry','text':'Факт','availability':'unclassified',
        'available_from_scene_id':None,'origin':'author','sources':[]}
    value.update(changes)
    with pytest.raises(ValueError):CharacterEntry.model_validate(value)


@pytest.mark.req('CHARACTER-TIME')
@pytest.mark.parametrize('stored,read',[({'availability':'unclassified'},'book_start'),({},'book_start'),({'availability':'timeless'},'timeless')])
def test_the_old_state_is_read_as_the_start_of_the_book(stored,read):
    from storygen.characters.models import CharacterEntry
    assert CharacterEntry.model_validate({'id':'e','text':'Факт','origin':'author',**stored}).availability==read


@pytest.mark.req('CHARACTER-TIME')
def test_saving_an_old_card_untouched_changes_no_card_and_no_old_bytes(tmp_path):
    from storygen.characters.service import read_character_material,save_character_material
    from storygen.domain import SceneCreate,StoryCreate
    from storygen.storage.repository import Repository
    repo=Repository(tmp_path);story=repo.create_story(StoryCreate(title='Старі картки'))
    scene=repo.create_scene(story.id,SceneCreate(title='Перша',character_ids=['A']))
    brief=repo.save_version(story.id,scene.id,'brief','{}',[]);repo.set_head(scene.id,'brief',brief.id,repo.get_scene(scene.id).revision)
    raw=json.dumps([{'schema_version':2,'id':'A','name':'Анна','entries':[{'id':'e','text':'Факт','availability':'unclassified',
        'available_from_scene_id':None,'origin':'author','sources':[]}]}])
    old=repo.save_version(story.id,None,'character_cards',raw,[])
    repo.publish_story_material(story.id,'characters_version_id',old.id,repo.get_story(story.id).revision)
    data=read_character_material(repo,story.id)
    saved=save_character_material(repo,story.id,data['cards'],data['revision'])
    assert (saved['changed_character_ids'],saved['dependent_scene_ids'])==([],[])
    assert saved['cards'][0]['entries'][0]['availability']=='book_start'
    assert repo.read_text(old.id)==raw
