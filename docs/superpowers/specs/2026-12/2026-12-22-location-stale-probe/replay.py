"""Replays the stored `place_setting` answers of every book in scene order from cards without stage records, with the
current rule and with two code rules (join items of one answer; a text whose words are all in the current entry is a
repeat). In memory only; the library is opened read-only. --text prints the texts."""
import sqlite3,sys,json,pathlib,re
sys.stdout.reconfigure(encoding='utf-8')
root=pathlib.Path(sys.argv[1]);SHOW='--text' in sys.argv
from storygen.storage.locations import StoryLocation
from storygen.location_setting import apply_setting,parse_setting,SINGLE_ASPECTS
from storygen.location_entries import norm,current_entries
from storygen.locations import canonical
db=sqlite3.connect((root/'storygen.sqlite3').resolve().as_uri()+'?mode=ro',uri=True)
q=lambda s,*a:[json.loads(r[0]) for r in db.execute(s,a)]
words=lambda t:set(re.findall(r'\w+',norm(t)))
T=lambda s:s if SHOW else f'<{len(s)}>'
def join(items):
    out=[];seen={}
    for i in items:
        k=(i.place,i.aspect)
        if i.aspect in SINGLE_ASPECTS and k in seen:
            j=seen[k]
            if not words(i.text)<=words(out[j].text): out[j]=out[j].model_copy(update={'text':out[j].text+'; '+i.text})
        else: seen[k]=len(out);out.append(i)
    return out
stories={r[0] for r in db.execute('select distinct story_id from stage_attempts')}
for sid in stories:
    att={}
    for a in q('select payload from stage_attempts where story_id=?',sid):
        if a.get('stage')=='place_setting' and a['state']=='completed': att.setdefault(a['scene_id'],[]).append(a)
    if not att: continue
    pos={s['id']:s['position'] for s in q('select payload from scenes where story_id=?',sid) if not s.get('trashed_at')}
    res={}
    for mode in('now','join','join+subset'):
        cards=[StoryLocation.model_validate(d) for d in q('select payload from story_locations where story_id=?',sid)]
        cards=[c.model_copy(update={'entries':[e for e in c.entries if e.origin in('author','imported')],'conflicts':[]}) for c in cards]
        n=[0];log=[];rep=[]
        def new(p): n[0]+=1;return f'{p}{n[0]}'
        for s in sorted((s for s in att if s in pos),key=pos.get):
            a=max(att[s],key=lambda a:a['created_at']);f=a['context']['fragments']
            try: items=parse_setting((root/a['partial_path']).read_text(encoding='utf-8')).entries
            except Exception as x: print('skip',pos[s]+1,type(x).__name__);continue
            places=json.loads(f['place_setting_places']);v=a['context']['input_refs'][0]
            r=q('select payload from versions where id=?',v)[0];prose=(root/r['relative_path']).read_text(encoding='utf-8')
            if mode!='now': items=join(items)
            for i in items:
                if mode=='join+subset' and i.aspect in SINGLE_ASPECTS and i.place in places:
                    by={c.id:c for c in cards};cid=canonical({c.id:c.merged_into for c in cards},places[i.place])
                    cur=next((e for e in current_entries(by,[cid],pos,pos[s])[cid] if e.aspect==i.aspect),None)
                    if cur and norm(cur.text)!=norm(i.text) and words(i.text)<=words(cur.text): rep.append((pos[s]+1,T(i.text),'in',T(cur.text)));continue
                o=apply_setting(cards,s,pos,prose,places,{},[i],new);cards=o.cards
                if o.conflicts: log.append((pos[s]+1,i.aspect,T(i.text)))
        print(sid[:6],mode,'scenes',len(att),'conflicts',len(log),log,'subset repeats',rep)
