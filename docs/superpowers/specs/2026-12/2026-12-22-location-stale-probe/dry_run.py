"""Dry run of the stale-record rule on a book's cards, in memory; the library is opened read-only."""
import sqlite3,sys,json,hashlib,pathlib,copy
sys.stdout.reconfigure(encoding='utf-8')
root=pathlib.Path(sys.argv[1]);sid=sys.argv[2];SHOW='--text' in sys.argv
from storygen.storage.locations import StoryLocation
from storygen.storage.location_setting import _subtree,setting_key
from storygen.location_setting import (_retract,_purge,_reopened,rerun_setting,parse_setting)
from storygen.location_entries import LocationEntry,norm
from storygen.domain import Scene
db=sqlite3.connect((root/'storygen.sqlite3').resolve().as_uri()+'?mode=ro',uri=True)
q=lambda s,*a:[json.loads(r[0]) for r in db.execute(s,a)]
cards={c.id:c for c in (StoryLocation.model_validate(d) for d in q('select payload from story_locations where story_id=?',sid))}
scenes=sorted((s for s in (Scene.model_validate(d) for d in q('select payload from scenes where story_id=?',sid)) if not s.trashed_at),key=lambda s:s.position)
positions={s.id:s.position for s in scenes};num={s.id:s.position+1 for s in scenes}
vers={d['id']:d for d in q('select payload from versions')}
text=lambda vid:(root/vers[vid]['relative_path']).read_text(encoding='utf-8')
T=lambda s:s if SHOW else f'<{len(s)}>'
print('== records whose card is outside the scene subtree / quote gone from prose')
for s in scenes:
    sub=set(_subtree(cards,s.location_ids));own=set(s.location_ids);prose=norm(text(s.heads['prose'])) if s.heads.get('prose') else ''
    merged={c.id:c.merged_into for c in cards.values()}
    from storygen.locations import canonical
    n=dict(e_out=0,e_gone=0,c_out=0,c_gone=0,e_ok=0,c_ok=0)
    for c in cards.values():
        out=canonical(merged,c.id) not in sub
        for e in c.entries:
            for x in e.sources:
                if x.scene_id==s.id:
                    gone=norm(x.quote) not in prose;n['e_out' if out else 'e_gone' if gone else 'e_ok']+=1
        for k in c.conflicts:
            if k.scene_id==s.id:
                gone=norm(k.quote) not in prose;n['c_out' if out else 'c_gone' if gone else 'c_ok']+=1
                print('   conflict from',num[s.id],'on',c.path,T(k.text),'OUT' if out else '','QUOTE GONE' if gone else 'quote present')
    print(num[s.id],'waiting' if setting_key(s)!=s.place_setting_key else 'ok',n)
print('== cascade: retract scenes whose records are outside the subtree')
watch={s.id:list(s.location_ids) for s in scenes if s.place_setting_key is not None}
for s in scenes:
    sub=set(_subtree(cards,s.location_ids))
    out=[c for c in cards.values() if canonical(merged,c.id) not in sub]
    r=_retract(out,s.id,positions)
    if r.emptied or r.withdrawn or r.slots:
        print(num[s.id],'emptied',len(r.emptied),'withdrawn',len(r.withdrawn),'kept with other sources',len(r.slots),'reopened',[num[i] for i in _reopened(r.cards,r.emptied,r.withdrawn,s.id,watch)])
print('== stored answers for scenes 2,3 and replay after accept-both')
att={}
for a in q('select payload from stage_attempts where story_id=?',sid):
    if a.get('stage')=='place_setting' and a['state']=='completed' and a['created_at']>att.get(a['scene_id'],{}).get('created_at',''):att[a['scene_id']]=a
for s in scenes:
    if s.position+1 in(2,3):
        a=att[s.id];raw=(root/a['partial_path']).read_text(encoding='utf-8');items=parse_setting(raw).entries
        for i in items: print(num[s.id],i.place,i.aspect,T(i.text),'| same_as',i.same_as)
s=scenes[1];a=att[s.id];f=a['context']['fragments'];items=parse_setting((root/a['partial_path']).read_text(encoding='utf-8')).entries
card=next(c for c in cards.values() if c.conflicts and any(k.scene_id==s.id for k in c.conflicts))
for keep in(False,True):
    m=copy.deepcopy(cards);c=m[card.id];e=next(e for e in c.entries if e.aspect=='floor');k=next(k for k in c.conflicts if k.scene_id==s.id)
    joined=LocationEntry(id=e.id,aspect='floor',text=e.text+'; '+k.text,availability=e.availability,available_from_scene_id=e.available_from_scene_id,origin='author',sources=e.sources)
    c.entries=[joined if x.id==e.id else x for x in c.entries]
    kept=[x.model_copy(update={'status':'kept'}) for x in c.conflicts if x.id==k.id]
    if keep: kept.append(k.model_copy(update={'id':'lc_first','text':e.text,'status':'kept'}))
    c.conflicts=kept if keep else []
    n=[0]
    def new(p): n[0]+=1;return p+str(n[0])
    o=rerun_setting(list(m.values()),s.id,positions,text(s.heads['prose']),json.loads(f['place_setting_places']),json.loads(f['place_setting_refs']),items,new)
    print('kept parts' if keep else 'no trace','-> conflicts raised',o.conflicts,[T(x.text) for q_ in o.cards for x in q_.conflicts if x.status=='open' and x.aspect=='floor'])
