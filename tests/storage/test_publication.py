import io
import sqlite3
from importlib.resources import files

import pytest
from pydantic import ValidationError
from PIL import Image

from storygen.domain import RevisionConflict, SceneCreate, Story, StoryCreate, StorageCorruption
from storygen.generation.dependencies import save_manual_prose
from storygen.publication_models import PublicationCard, PublicationData
from storygen.storage.database import SCHEMA_VERSION
from storygen.storage.repository import Repository
from storygen.storage.integrity import check_integrity


def picture(format='PNG', size=(20, 30)):
    output = io.BytesIO()
    Image.new('RGB', size, 'red').save(output, format=format)
    return output.getvalue()


@pytest.mark.parametrize('story_id',['a'*32,'old'])
def test_schema2_migration_defaults_and_old_export(tmp_path,story_id):
    root=tmp_path/'old'; root.mkdir()
    story=Story(id=story_id,title='Стара книга')
    with sqlite3.connect(root/'storygen.sqlite3') as db:
        for name in ['001_initial.sql','002_trash.sql']:
            db.executescript(files('storygen.storage').joinpath('migrations/'+name).read_text())
        db.execute('INSERT INTO stories VALUES(?,?)',(story.id,story.model_dump_json()))
        db.execute('PRAGMA user_version=2')
    assert check_integrity(root).ok
    repo=Repository(root)
    view=repo.publication('get_card',story_id=story.id)
    assert view.card.revision==0 and view.effective_title=='Стара книга'
    assert view.card.language=='uk' and not view.authors
    with repo.db.connection() as db:
        assert db.execute('PRAGMA user_version').fetchone()[0]==SCHEMA_VERSION
        assert db.execute('SELECT COUNT(*) FROM story_publications').fetchone()[0]==0
        assert db.execute('SELECT payload FROM stories').fetchone()[0]==story.model_dump_json()


def test_card_signature_cas_archive_snapshot_and_no_prose_invalidation(tmp_path):
    repo=Repository(tmp_path); story=repo.create_story(StoryCreate(title='Назва'))
    scene=repo.create_scene(story.id,SceneCreate(title='Розділ'))
    prose=save_manual_prose(repo,scene.id,'Українська проза.',0)
    author=repo.publication('create_signature',display_name='Тінь')
    data=PublicationData(author_ids=[author.id],genres=['foreign_contemporary'],annotation='Анотація',cycle_title='Цикл',cycle_number=2)
    view=repo.publication('save_card',story_id=story.id,data=data,expected_revision=0,expected_signature_revisions={author.id:0})
    assert view.card.revision==1
    snap=repo.publication_snapshot(story.id)
    changed=repo.publication('update_signature',id=author.id,expected_revision=0,display_name='Інша тінь',archived=True)
    assert changed.revision==1 and changed.archived_at
    assert not repo.publication('list_signatures')
    assert repo.publication('get_card',story_id=story.id).authors[0].display_name=='Інша тінь'
    assert snap.publication.authors[0].display_name=='Тінь'
    assert snap.scenes[0][1].id==prose.id and not repo.get_version(prose.id).stale
    with pytest.raises(RevisionConflict):
        repo.publication('save_card',story_id=story.id,data=data,expected_revision=1,expected_signature_revisions={author.id:0})
    assert repo.publication('get_card',story_id=story.id).card.revision==1
    saved=repo.publication('save_card',story_id=story.id,data=data,expected_revision=1,expected_signature_revisions={author.id:1})
    with pytest.raises(RevisionConflict):
        repo.publication('save_card',story_id=story.id,data=data,expected_revision=1,expected_signature_revisions={author.id:1})
    other=repo.create_story(StoryCreate(title='Інше'))
    with pytest.raises(ValueError,match='архів'):
        repo.publication('save_card',story_id=other.id,data=data,expected_revision=0,expected_signature_revisions={author.id:1})
    assert saved.card.annotation=='Анотація' and check_integrity(tmp_path).ok


@pytest.mark.parametrize('data',[
    {'isbn':'1234567890'}, {'publication_date':'2026-02-30'}, {'language':'not a language'},
    {'cycle_number':1}, {'genres':['unknown']}, {'keywords':['x']*31}, {'author_ids':['bad']},
    {'cycle_title':'Цикл','cycle_number':True}, {'title':'x'*301}, {'keywords':['x','x']},
])
def test_invalid_publication_fields(data):
    with pytest.raises(ValueError): PublicationData(**data)


def test_complete_fields_roundtrip_and_isbn_normalization(tmp_path):
    repo=Repository(tmp_path); story=repo.create_story(StoryCreate(title='Назва'))
    data=PublicationData(title='Видання',annotation=' ',genres=['sf_fantasy'],keywords=['літо'],publisher='Видавець',
        isbn='978-0-306-40615-7',rights='Авторський текст',publication_date='2026-10-22',source_language='en',
        cycle_title='Цикл',cycle_number=1)
    view=repo.publication('save_card',story_id=story.id,data=data,expected_revision=0,expected_signature_revisions={})
    assert view.card.isbn=='9780306406157' and view.card.annotation=='' and view.effective_title=='Видання'
    assert Repository(tmp_path).publication('get_card',story_id=story.id).card==view.card


def test_cover_owner_hash_normalization_and_removal(tmp_path):
    repo=Repository(tmp_path); story=repo.create_story(StoryCreate(title='Книга'))
    other=repo.create_story(StoryCreate(title='Інша'))
    blob=picture()
    asset=repo.publication('upload_cover',story_id=story.id,content=blob)
    assert asset.mime_type=='image/png' and (asset.width,asset.height)==(20,30)
    assert repo.publication('read_cover',story_id=story.id,id=asset.id)[0]
    with pytest.raises(KeyError): repo.publication('read_cover',story_id=other.id,id=asset.id)
    with pytest.raises(ValueError):
        repo.publication('save_card',story_id=other.id,data=PublicationData(cover_id=asset.id),expected_revision=0,expected_signature_revisions={})
    repo.publication('save_card',story_id=story.id,data=PublicationData(cover_id=asset.id),expected_revision=0,expected_signature_revisions={})
    snap=repo.publication_snapshot(story.id)
    repo.publication('save_card',story_id=story.id,data=PublicationData(),expected_revision=1,expected_signature_revisions={})
    assert snap.publication.cover.id==asset.id and repo.files.resolve(asset.relative_path).exists()
    assert check_integrity(tmp_path).ok
    repo.files.resolve(asset.relative_path).write_bytes(b'wrong')
    with pytest.raises(StorageCorruption): repo.publication('read_cover',story_id=story.id,id=asset.id)
    assert 'hash_mismatch' in {i.code for i in check_integrity(tmp_path).issues}


@pytest.mark.parametrize('content',[b'<svg/>',b'wrong',b'x'*(10*1024*1024+1)],ids=['svg','corrupt','oversize'])
def test_reject_invalid_cover_without_asset(tmp_path,content):
    repo=Repository(tmp_path); story=repo.create_story(StoryCreate(title='Книга'))
    with pytest.raises(ValueError): repo.publication('upload_cover',story_id=story.id,content=content)
    with repo.db.connection() as db: assert db.execute('SELECT COUNT(*) FROM publication_assets').fetchone()[0]==0


def test_archived_story_blocks_publication(tmp_path):
    repo=Repository(tmp_path); story=repo.create_story(StoryCreate(title='Книга'))
    repo.set_story_trashed(story.id,0,False)
    with pytest.raises(KeyError): repo.publication('get_card',story_id=story.id)
    with pytest.raises(KeyError): repo.publication('upload_cover',story_id=story.id,content=picture())


def test_fsck_detects_publication_payload_and_foreign_asset(tmp_path):
    repo=Repository(tmp_path); story=repo.create_story(StoryCreate(title='Книга'))
    repo.publication('save_card',story_id=story.id,data=PublicationData(),expected_revision=0,expected_signature_revisions={})
    with repo.db.connection() as db: db.execute('UPDATE story_publications SET revision=99')
    assert 'invalid_publication' in {i.code for i in check_integrity(tmp_path).issues}


def test_exif_orientation_removed_and_large_or_animated_rejected(tmp_path):
    repo=Repository(tmp_path); story=repo.create_story(StoryCreate(title='Книга'))
    output=io.BytesIO(); image=Image.new('RGB',(20,30),'red'); exif=Image.Exif();exif[274]=6;exif[270]='private'
    image.save(output,format='JPEG',exif=exif)
    cover=repo.publication('upload_cover',story_id=story.id,content=output.getvalue())
    assert (cover.width,cover.height)==(30,20)
    result=Image.open(io.BytesIO(repo.publication('read_cover',story_id=story.id,id=cover.id)[0]))
    assert not result.getexif()
    output=io.BytesIO(); Image.new('1',(4500,4500)).save(output,format='PNG')
    with pytest.raises(ValueError,match='20 мільйонів'):
        repo.publication('upload_cover',story_id=story.id,content=output.getvalue())
    output=io.BytesIO(); Image.new('RGB',(2,2),'red').save(output,format='PNG',save_all=True,append_images=[Image.new('RGB',(2,2),'blue')],duration=10)
    with pytest.raises(ValueError,match='статичне'):
        repo.publication('upload_cover',story_id=story.id,content=output.getvalue())


def test_without_pillow_metadata_still_works(tmp_path,monkeypatch):
    import builtins
    original=builtins.__import__
    def unavailable(name,*args,**kwargs):
        if name=='PIL' or name.startswith('PIL.'):raise ImportError('missing')
        return original(name,*args,**kwargs)
    monkeypatch.setattr(builtins,'__import__',unavailable)
    repo=Repository(tmp_path); story=repo.create_story(StoryCreate(title='Книга'))
    assert repo.publication('get_card',story_id=story.id).effective_title=='Книга'
    with pytest.raises(ValueError,match='Pillow'):
        repo.publication('upload_cover',story_id=story.id,content=b'not empty')


def test_generate_cover_registers_asset_without_touching_card(tmp_path):
    repo=Repository(tmp_path); story=repo.create_story(StoryCreate(title='Маяк'))
    author=repo.publication('create_signature',display_name='А. Маяківна')
    before=repo.publication('get_card',story_id=story.id).card.revision
    asset=repo.publication('generate_cover',story_id=story.id,palette='wine',title='',cycle_title='Світло',
        cycle_number=2,author_ids=[author.id],language='')
    assert (asset.mime_type,asset.width,asset.height)==('image/png',1600,2560)
    assert repo.publication('read_cover',story_id=story.id,id=asset.id)[0]
    view=repo.publication('get_card',story_id=story.id)
    assert view.card.revision==before and view.card.cover_id is None
    assert check_integrity(tmp_path).ok


@pytest.mark.parametrize('overrides,trash',[({'author_ids':['f'*32]},False),({'story_id':'e'*32},False),({},True)],
                         ids=['unknown_signature','foreign_story','trashed_story'])
def test_generate_cover_refusals_leave_no_asset(tmp_path,overrides,trash):
    repo=Repository(tmp_path); story=repo.create_story(StoryCreate(title='Маяк'))
    repo.set_story_trashed(story.id,0,False) if trash else None
    args={**dict(story_id=story.id,palette='ink',title='',cycle_title='',cycle_number=None,author_ids=[],language=''),**overrides}
    with pytest.raises(KeyError):repo.publication('generate_cover',**args)
    with repo.db.connection() as db:assert db.execute('SELECT COUNT(*) FROM publication_assets').fetchone()[0]==0
    assert not [p for p in tmp_path.rglob('*') if p.suffix in {'.png','.jpg'}], 'no cover file is written'


def test_generate_cover_falls_back_to_story_title_and_language(tmp_path,monkeypatch):
    from storygen.publication import text_cover
    seen={}
    real=text_cover.render_text_cover
    def spy(**kwargs):
        seen.update(kwargs); return real(**kwargs)
    monkeypatch.setattr(text_cover,'render_text_cover',spy)
    repo=Repository(tmp_path); story=repo.create_story(StoryCreate(title='Маяк'))
    repo.publication('generate_cover',story_id=story.id,palette='ink',title='',cycle_title='Світло',
        cycle_number=3,author_ids=[],language='')
    assert seen['title']=='Маяк' and seen['series']=='СВІТЛО · КНИГА 3' and seen['authors']==[]


def test_generate_cover_rejects_unknown_palette_and_long_title(tmp_path):
    repo=Repository(tmp_path); story=repo.create_story(StoryCreate(title='Маяк'))
    base=dict(story_id=story.id,title='',cycle_title='',cycle_number=None,author_ids=[],language='')
    with pytest.raises(ValueError,match='палітра'):repo.publication('generate_cover',**{**base,'palette':'neon'})
    with pytest.raises(ValueError,match='title'):repo.publication('generate_cover',**{**base,'palette':'ink','title':'x'*301})


def test_generate_cover_blank_effective_title_is_a_clear_refusal(tmp_path):
    repo=Repository(tmp_path); story=repo.create_story(StoryCreate(title='   '))
    with pytest.raises(ValueError,match='назв'):
        repo.publication('generate_cover',story_id=story.id,palette='ink',title='',cycle_title='',cycle_number=None,author_ids=[],language='')
    with repo.db.connection() as db:assert db.execute('SELECT COUNT(*) FROM publication_assets').fetchone()[0]==0


def test_generate_cover_language_is_stripped_and_falls_back_to_story_language(tmp_path,monkeypatch):
    from storygen.publication import text_cover
    seen=[]
    real=text_cover.render_text_cover
    def spy(**kwargs):
        seen.append(kwargs['series']); return real(**kwargs)
    monkeypatch.setattr(text_cover,'render_text_cover',spy)
    repo=Repository(tmp_path); story=repo.create_story(StoryCreate(title='Lighthouse',language='en'))
    args=dict(story_id=story.id,palette='ink',title='',cycle_title='Light',cycle_number=3,author_ids=[])
    repo.publication('generate_cover',**args,language='')
    repo.publication('generate_cover',**args,language=' uk ')
    assert seen==['LIGHT · BOOK 3','LIGHT · КНИГА 3']


def test_ai_involvement_roundtrip_and_old_payload(tmp_path):
    repo=Repository(tmp_path); story=repo.create_story(StoryCreate(title='Назва'))
    old=PublicationCard(story_id=story.id,revision=1,title='Стара').model_dump_json()
    with repo.db.connection() as db:
        db.execute('INSERT INTO story_publications VALUES(?,?,?)',(story.id,1,old))
    assert '"ai_involvement"' not in old
    card=repo.publication('get_card',story_id=story.id).card
    assert card.ai_involvement is None
    revision=repo.get_story(story.id).revision
    repo.publication('save_card',story_id=story.id,data=PublicationData(ai_involvement='assisted'),expected_revision=1,expected_signature_revisions={})
    assert repo.publication('get_card',story_id=story.id).card.ai_involvement=='assisted'
    assert repo.get_story(story.id).revision==revision
    repo.publication('save_card',story_id=story.id,data=PublicationData(ai_involvement=None),expected_revision=2,expected_signature_revisions={})
    with repo.db.connection() as db:
        payload=db.execute('SELECT payload FROM story_publications WHERE story_id=?',(story.id,)).fetchone()[0]
    assert '"ai_involvement"' not in payload
    with pytest.raises(ValidationError,match='ai_involvement'):
        PublicationData(ai_involvement='robot')


@pytest.mark.parametrize('value',['manual','assisted','ai_edited','generated','unknown'])
def test_ai_involvement_accepts_each_declared_value(value):
    assert PublicationData(ai_involvement=value).ai_involvement==value


@pytest.mark.parametrize('value',['ai-edited','AI_EDITED','edited','',' ai_edited'])
def test_ai_involvement_refuses_near_misses(value):
    with pytest.raises(ValidationError,match='ai_involvement'):
        PublicationData(ai_involvement=value)
