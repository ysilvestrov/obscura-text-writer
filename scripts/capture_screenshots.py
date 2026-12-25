"""Reproducible screenshots for the user-guide site (#29, DOCS-SITE), in both interface languages.

Seeds neutral stories in a fresh work directory (never the author's data), starts a local server
without any provider keys, and captures pages with Playwright (extra `browser`) into
docs/images/site/{uk,en}/. No model calls.

    python scripts/capture_screenshots.py [--work-dir C:/tmp/shots/my-run] [--port 8811]
"""
import argparse
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
if str(ROOT/'src') not in sys.path:sys.path.insert(0,str(ROOT/'src'))  # this checkout's sources, as the server's PYTHONPATH
OUT=ROOT/'docs/images/site'

STORIES={
    'uk':{'title':'Маяк на пристані','scenes':['Ранок у селищі','Лист без підпису','Шторм','Повернення'],'hero':'Анна',
          'brief':'{"objective":"Анна знаходить лист і вирішує його прочитати","beats":["Анна відчиняє скриньку на пристані","Усередині лежить конверт без підпису","Вітер з моря ледь не вириває папір"],"constraints":["Без флешбеків"],"proposed_changes":[]}',
          'draft':'Анна відчинила скриньку на пристані й побачила конверт без підпису. Вітер з моря шарпав папір.',
          'characters':'## Анна\nДоглядачка маяка, уважна до дрібниць.\n\n## Петро\nРибалка, давній друг родини.\n',
          'location_label':'Локація','locations':['Маяк / ліхтарна','Пристань','Пристань біля маяка','Маяк'],
          'location_description':('Маяк',[('walls','Білений камінь, вологі від солоного вітру.'),('general','Білий маяк на скелі; гвинтові сходи ведуть до ліхтарної.')]),
          # VALID-LINKS-S15: the first scene's own brief, the author's prose of both scenes and the Auditor's verdicts.
          'brief1':'{"objective":"Анна оглядає маяк перед світанком","beats":["Анна піднімається до ліхтарної","Петро махає їй з пристані"],"constraints":[],"proposed_changes":[]}',
          'prose1':'Анна піднялася гвинтовими сходами до ліхтарної. Унизу, на пристані, Петро махав їй рукою.',
          'prose2':'Анна відчинила скриньку на пристані й побачила конверт без підпису. Вона сховала його в кишеню й пішла додому, не читаючи.',
          'verdict1':('Завдання може розходитися з планом.','План називає ранок у селищі, а завдання — огляд маяка перед світанком.','перед світанком'),
          'verdict2':('Проза може розходитися із завданням: Анна не читає листа.','Завдання каже, що Анна вирішує прочитати лист, а в прозі вона його не читає.','пішла додому, не читаючи'),
          # EDITOR-IMPORT-S11: the editor's tracked change in the prose of scene 1 and a comment on the prose of scene 2.
          'import_edit':('махав їй рукою','помахав їй рукою'),'import_note':('конверт без підпису','Редакторка','Чий це конверт? Варто натякнути раніше.')},
    'en':{'title':'Lighthouse pier','scenes':['Morning in the village','An unsigned letter','The storm','Coming back'],'hero':'Anna',
          'brief':'{"objective":"Anna finds the letter and decides to read it","beats":["Anna opens the box on the pier","Inside lies an envelope with no signature","The sea wind almost tears the paper away"],"constraints":["No flashbacks"],"proposed_changes":[]}',
          'draft':'Anna opened the box on the pier and found an envelope with no signature. The sea wind tugged at the paper.',
          'characters':'## Anna\nThe lighthouse keeper, attentive to small things.\n\n## Peter\nA fisherman and an old friend of the family.\n',
          'location_label':'Location','locations':['Lighthouse / lamp room','Pier','Pier by the lighthouse','Lighthouse'],
          'location_description':('Lighthouse',[('walls','Whitewashed stone, damp with salt wind.'),('general','A white lighthouse on the rock; a spiral stair leads to the lamp room.')]),
          'brief1':'{"objective":"Anna inspects the lighthouse before dawn","beats":["Anna climbs to the lamp room","Peter waves to her from the pier"],"constraints":[],"proposed_changes":[]}',
          'prose1':'Anna climbed the spiral stair to the lamp room. Down on the pier, Peter waved to her.',
          'prose2':'Anna opened the box on the pier and found an envelope with no signature. She put it in her pocket and went home without reading it.',
          'verdict1':('The brief may differ from the plan.','The plan names a morning in the village, but the brief has a lighthouse inspection before dawn.','before dawn'),
          'verdict2':('The prose may differ from the brief: Anna does not read the letter.','The brief says Anna decides to read the letter, but in the prose she does not read it.','went home without reading it'),
          'import_edit':('waved to her','waved up at her'),'import_note':('an envelope with no signature','Editor','Whose envelope is it? Worth a hint earlier.')}
}


def seed(data_dir,languages=('uk','en')):
    """Create one neutral story per language; return {lang: {story_id, scene_id}}. Offline, repository only."""
    from storygen.domain import ContentRating, SceneCreate, StoryCreate
    from storygen.storage.repository import Repository
    repo=Repository(Path(data_dir));result={}
    for lang in languages:
        spec=STORIES[lang]
        story=repo.create_story(StoryCreate(title=spec['title'],language=lang))
        story=repo.update_story_rating(story.id,ContentRating(sexual=0,violence=0,themes=0),story.revision)
        # MEMORY-LOCATIONS: each scene names a place; «Пристань біля маяка» looks like «Пристань», so the panel shows a suggestion.
        scenes=[repo.create_scene(story.id,SceneCreate(title=title,beats=f'{spec["hero"]}: {title.lower()}.\n{spec["location_label"]}: {place}'))
                for title,place in zip(spec['scenes'],spec['locations'])]
        from storygen.locations import location_id,normalize
        from storygen.storage.locations import add_entry,change_locations
        path,entries=spec['location_description'];card=location_id(story.id,normalize((path,)))
        def describe(db):  # LOCATION-ENTRIES: the setting entries of the place, written the way the page writes them
            for aspect,text in entries:add_entry(db,story.id,card,aspect,text,'timeless',None)
        change_locations(repo,story.id,repo.get_story(story.id).revision,describe)
        first,scene=scenes[0],scenes[1]
        first_brief=repo.save_version(story.id,first.id,'brief',spec['brief1'],[])
        repo.set_head(first.id,'brief',first_brief.id,repo.get_scene(first.id).revision)
        brief=repo.save_version(story.id,scene.id,'brief',spec['brief'],[])
        repo.set_head(scene.id,'brief',brief.id,repo.get_scene(scene.id).revision)
        draft=repo.save_version(story.id,scene.id,'draft',spec['draft'],[brief.id])
        repo.set_head(scene.id,'draft',draft.id,repo.get_scene(scene.id).revision)
        result[lang]={'story_id':story.id,'scene_id':scene.id,'first_id':first.id}
        result[lang]['verdict_id']=seed_consistency(repo,story.id,first.id,scene.id,spec)
    return result


def link_states(repo,story_id,scene_id):
    """{link: LinkState} of a scene on a fresh view (the status and the fingerprint a decision or verdict must name)."""
    from storygen.storage.context_view import ContextView
    from storygen.storage.links import link_state
    with repo.db.connection() as db:
        view=ContextView(repo,db,story_id)
        return {link:link_state(view,scene_id,link) for link in ('brief','prose','memory')}


def seed_consistency(repo,story_id,first_id,second_id,spec):
    """VALID-LINKS-S15: the author's prose and memory of the first two scenes, a cloud Auditor with a stored tariff (the scene preview is
    ready without a key and shows a price) and the Auditor's discrepancies on the brief of scene 1 and the prose of
    scene 2, which then shows: brief not checked, prose with a quote, memory consistent, its calls with the price bound.
    Returns the id of the verdict on scene 1 (the stop of the book validation)."""
    from datetime import timedelta
    from storygen.authoring.blueprints import save_role_settings
    from storygen.billing.models import Tariff,utcnow
    from storygen.billing.service import save_tariff,set_limit
    from storygen.generation.dependencies import save_manual_prose
    from storygen.memory.journal import MemoryJournal,_add_event
    from storygen.memory.service import save_scene_memory
    from storygen.providers.models import ProviderSettings,RoleSettings
    from storygen.storage.link_decisions import decide_link,write_auditor_verdict
    from storygen.storage.links import decision_marker
    # A cloud Auditor with a stored manual tariff: the preview prices from the tariff only, so it shows «N викл., до $X» with no key and no network.
    auditor=ProviderSettings(provider='openrouter',model='neutral/auditor')
    save_role_settings(repo,story_id,'auditor',RoleSettings(provider=auditor,temperature=0.2,context_tokens=32768,max_input_chars=60000,max_output_tokens=2048),
        repo.get_story(story_id).revision)
    save_tariff(repo,Tariff(provider='openrouter',model='neutral/auditor',base_url=auditor.base_url,input_per_million='1',output_per_million='2',
        source='neutral screenshot tariff',kind='manual',expires_at=(utcnow()+timedelta(days=1)).isoformat()))
    set_limit(repo,'story:'+story_id,'10',0)  # a cloud run needs an explicit budget limit before its preview is ready
    # The editor role is set too, so the run row offers no «Налаштувати редактора».
    save_role_settings(repo,story_id,'editor',RoleSettings(provider=ProviderSettings(provider='local',base_url='http://127.0.0.1:11434/v1',model='neutral-editor'),
        temperature=0.2,context_tokens=32768,max_input_chars=60000,max_output_tokens=2048),repo.get_story(story_id).revision)
    journal=MemoryJournal()
    for scene_id,text in ((first_id,spec['prose1']),(second_id,spec['prose2'])):
        prose=save_manual_prose(repo,scene_id,text,repo.get_scene(scene_id).revision)
        fact=text.split('.')[0]
        event=_add_event('facts',fact,prose.id,fact,len(journal.events))
        journal=MemoryJournal(source_prose_ids=journal.source_prose_ids+[prose.id],events=journal.events+[event])
        save_scene_memory(repo,scene_id,journal.model_dump_json(),repo.get_scene(scene_id).revision)
    for scene_id in (first_id,second_id):
        memory=link_states(repo,story_id,scene_id)['memory']
        if memory.status!='valid':decide_link(repo,scene_id,'memory','approve',memory.fingerprint,decision_marker(repo.context_view(story_id),scene_id,'memory'))
    verdicts=[]
    for scene_id,link,confidence,(summary,text,quote) in ((first_id,'brief',64,spec['verdict1']),(second_id,'prose',72,spec['verdict2'])):
        state=link_states(repo,story_id,scene_id)[link]
        status,verdict_id=write_auditor_verdict(repo,story_id,scene_id,link,fingerprint=state.fingerprint,marker=None,outcome='discrepancy',
                                                confidence=confidence,discrepancies=[{'text':text,'quote':quote}],reason=summary)
        if status!='written':raise RuntimeError(f'висновок Ревізора не записано: {scene_id} {link} {status}')
        verdicts.append(verdict_id)
    states={link:value.status for link,value in link_states(repo,story_id,second_id).items()}
    if states!={'brief':'unchecked','prose':'discrepancy','memory':'valid'}:raise RuntimeError(f'сцена 2 не в очікуваному стані: {states}')
    return verdicts[0]


def seed_stopped_validation(data_dir,ids):
    """VALID-UI-S06: a book validation stopped for the author on the brief of scene 1 (needs_review). Written while the
    server runs, after the general shots, so the story menu there still reads «Валідація книги (N)», as workspace.md says."""
    from storygen.domain import new_id
    from storygen.run_models import Run,RunRequest
    from storygen.storage import run_store
    from storygen.storage.repository import Repository
    repo=Repository(Path(data_dir));story_id,first_id,verdict_id=ids['story_id'],ids['first_id'],ids['verdict_id']
    run=Run(id=new_id(),story_id=story_id,request_id='shots-'+new_id(),
            request=RunRequest(story_id=story_id,scene_id=None,mode='audit',audit_scope='story',audit_plan_fingerprint='0'*64),  # a stand-in plan: the shot never resumes it
            state='needs_review',tasks=[],
            planned_telemetry={'roles':{'auditor':{'provider':'openrouter','model':'neutral/auditor'}},'calls':4,'cost_bound_usd':'0.0210','scenes':2},
            checkpoint={'scene_id':first_id,'link':'brief','outcome':'discrepancy','verdict_id':verdict_id,'reason':None,'phase':'awaiting_author'})
    # Inserted already stopped, so the server's worker never takes it as a queued run.
    run_store.enqueue_run(repo,run)
    for kind,data in (('stage_started',{'stage':'audit_brief','scene_id':first_id,'link':'brief','model':'neutral/auditor','provider':'openrouter'}),
                      ('stage_finished',{'attempt_id':'shot-1','state':'completed','usage':{'cost':{'usd':0.0052}}}),
                      ('audit_step',{'scene_id':first_id,'link':'brief','outcome':'discrepancy','verdict_id':verdict_id,'attempt_id':'shot-1'})):
        run_store.append_run_event(repo,run.id,kind,data)


def editor_import_docx(repo,story_id,lang):
    """EDITOR-IMPORT-S11: the DOCX an editor returns — the story's own manuscript export with a tracked change in scene 1
    and a comment in scene 2. The export is recorded in the data folder, so it is made after the other shots."""
    if str(ROOT) not in sys.path:sys.path.insert(0,str(ROOT))  # run as `python scripts/capture_screenshots.py`
    from storygen.application.exports import export_story
    from tests.publication.editor_import_helpers import edit,ranged,run,split,tracked
    spec=STORIES[lang];(old,new),(phrase,author,note)=spec['import_edit'],spec['import_note']
    content=export_story(repo,story_id,'docx',allow_incomplete=True).read_bytes()
    return edit(content,lambda xml:split(split(xml,old,tracked(old,new)),phrase,ranged(7,run(phrase))),[(7,author,note)])


# MANUSCRIPT-IMPORT-S11: a neutral manuscript in the same lighthouse world; the long second chapter (over 2 500 words)
# gets a proposed boundary, a separator splits the first one and the epilogue is a chapter without a number.
MANUSCRIPTS={
    'uk':{'name':'lysty-z-maiaka.md','title':'Листи з маяка','chapter':'Глава','chapters':['Ранок на пристані','Шторм'],'epilogue':'Епілог',
          'paragraphs':['Анна піднялася гвинтовими сходами до ліхтарної й протерла скло. Над морем ще висів туман, а внизу на пристані Петро перевіряв сіті.',
                        'Вітер змінився ближче до полудня. Хвилі почали бити в каміння біля маяка, і чайки сховалися за дахом старого складу.',
                        'Петро прив’язав човен подвійним вузлом і гукнув, що ввечері прийде допомогти з ліхтарем. Анна махнула йому рукою з галереї.',
                        'У скриньці на пристані лежав конверт без підпису. Анна поклала його в кишеню й вирішила прочитати пізніше, коли стихне вітер.',
                        'До вечора небо потемніло. Анна запалила ліхтар, записала в журнал час і силу вітру й довго дивилася на темну воду.'],
          'epilogue_text':'Уранці море стихло. Анна відчинила вікно ліхтарної й нарешті розгорнула лист.'},
    'en':{'name':'lighthouse-letters.md','title':'Letters from the lighthouse','chapter':'Chapter','chapters':['Morning on the pier','The storm'],'epilogue':'Epilogue',
          'paragraphs':['Anna climbed the spiral stair to the lamp room and wiped the glass. Fog still hung over the sea, and down on the pier Peter was checking his nets.',
                        'The wind changed closer to noon. Waves began to beat against the rocks by the lighthouse, and the gulls hid behind the roof of the old shed.',
                        'Peter tied the boat with a double knot and called up that he would come in the evening to help with the lamp. Anna waved to him from the gallery.',
                        'In the box on the pier lay an envelope with no signature. Anna put it in her pocket and decided to read it later, when the wind dropped.',
                        'By evening the sky had darkened. Anna lit the lamp, wrote the time and the strength of the wind in the log and watched the dark water for a long time.'],
          'epilogue_text':'In the morning the sea was calm. Anna opened the window of the lamp room and at last unfolded the letter.'},
}


def manuscript_sample(lang):
    """(file name, Markdown bytes) of the neutral manuscript for the import dialog shot; no author material."""
    spec=MANUSCRIPTS[lang];text=spec['paragraphs']
    first,second=spec['chapters']
    lines=[f'# {spec["title"]}',f'## {spec["chapter"]} 1. {first}',text[0],text[1],'***',text[2],text[3],
           f'## {spec["chapter"]} 2. {second}',*[text[i%len(text)] for i in range(140)],f'## {spec["epilogue"]}',spec['epilogue_text']]
    return spec['name'],'\n\n'.join(lines).encode('utf-8')


def free_port():
    with socket.socket() as sock:sock.bind(('127.0.0.1',0));return sock.getsockname()[1]


def ensure_port_free(port):
    """Refuse a busy port: otherwise the author's own running server could answer and be photographed."""
    with socket.socket() as sock:
        try:sock.bind(('127.0.0.1',port))
        except OSError:raise SystemExit(f'порт {port} зайнятий: зупиніть інший сервер або вкажіть інший --port')


def server_env():
    """Environment for the seed server: our sources first, no provider keys.

    The OS credential store is replaced with an empty one (null backend): a key stored on this computer would
    otherwise skip the key step of the first-run wizard. An empty store still reads as available, so the key
    field looks as it does for a new user, unlike the fail backend that shows "store unavailable".
    """
    env={k:v for k,v in os.environ.items() if not k.upper().endswith('_API_KEY')}
    env['PYTHONPATH']=str(ROOT/'src');env['PYTHON_KEYRING_BACKEND']='keyring.backends.null.Keyring';return env


def server_command(data,port,env_file):
    """Seed server command: an explicit empty env file, so the repository `.env` keys are never loaded."""
    return [sys.executable,'-m','storygen.server','--data-dir',str(data),'--port',str(port),'--env-file',str(env_file)]


def resolve_work_dir(value):
    """Absolute work directory: the server runs with cwd=ROOT, so a relative path would point elsewhere."""
    return Path(value).resolve()


def wait_for(url,server,timeout=30):
    deadline=time.monotonic()+timeout
    while time.monotonic()<deadline:
        if server.poll() is not None:raise RuntimeError(f'сервер знімків завершився з кодом {server.poll()}')
        try:
            with urllib.request.urlopen(url,timeout=2):
                if server.poll() is not None:raise RuntimeError(f'сервер знімків завершився з кодом {server.poll()}')
                return
        except OSError:time.sleep(0.3)
    raise TimeoutError(f'сервер не відповів: {url}')


def capture(base,ids,languages):
    from playwright.sync_api import sync_playwright
    shots=[]
    with sync_playwright() as p:
        browser=p.chromium.launch()
        try:
            for lang in languages:
                spec=STORIES[lang]
                story,scene=ids[lang]['story_id'],ids[lang]['scene_id'];folder=OUT/lang;folder.mkdir(parents=True,exist_ok=True)
                for viewport,suffix in [({'width':1280,'height':800},'desktop'),({'width':390,'height':844},'mobile')]:
                    page=browser.new_page(viewport=viewport,locale='uk-UA' if lang=='uk' else 'en-US')
                    page.goto(base+'/');page.locator(f'[data-ui-locale={lang}]').click();page.wait_for_load_state('networkidle')
                    if suffix=='desktop':
                        page.request.post(f'{base}/api/stories/{story}/sources',multipart={'characters':{'name':'characters.md','mimeType':'text/plain','buffer':spec['characters'].encode('utf-8')}})
                        page.goto(base+'/');page.wait_for_load_state('networkidle');shot(page,folder/'library-desktop.png',shots)
                    page.goto(f'{base}/stories/{story}?scene={scene}&material=draft');page.wait_for_load_state('networkidle')
                    page.locator('#workspace-scene-status').wait_for();shot(page,folder/f'workspace-{suffix}.png',shots)
                    if suffix=='desktop':
                        # BRIEF-FORM: the writer's brief as a form.
                        page.goto(f'{base}/stories/{story}?scene={scene}&material=brief');page.wait_for_load_state('networkidle')
                        page.locator('#brief-form').wait_for(state='visible');shot(page,folder/'brief-form-desktop.png',shots)
                    if suffix=='desktop':
                        # MEMORY-LOCATIONS-S12: the «Locations» page with a suggestion and the entries of a place.
                        page.set_viewport_size({'width':1280,'height':2400})  # the whole page in one shot
                        page.goto(f'{base}/stories/{story}/locations?scene={scene}&material=memory');page.wait_for_load_state('networkidle')
                        section=page.locator('#locations-page')
                        section.locator('.location-row').first.wait_for();section.locator('.location-entry').first.wait_for()
                        page.wait_for_timeout(300)
                        section.screenshot(path=str(folder/'locations-desktop.png'));shots.append(folder/'locations-desktop.png')
                        page.set_viewport_size(viewport);page.goto(f'{base}/stories/{story}?scene={scene}&material=draft');page.wait_for_load_state('networkidle')
                    page.locator('#story-menu-toggle').click();page.locator('#story-menu').wait_for();shot(page,folder/f'story-menu-{suffix}.png',shots)
                    if suffix=='desktop':
                        for path,name in [(f'/stories/{story}/characters','characters'),
                                          (f'/stories/{story}/settings?section=models','settings-models'),(f'/stories/{story}/publication','publication')]:
                            page.goto(base+path);page.wait_for_load_state('networkidle');shot(page,folder/f'{name}-desktop.png',shots)
                        # R16-COVER-S04: the cover panel after "Create text cover"; the card itself stays unsaved.
                        page.locator('#publication-cover-palette').select_option('wine');page.locator('#publication-cover-generate').click()
                        page.locator('#publication-cover').wait_for(state='visible');page.locator('#notice-close').click()
                        section=page.locator('section[aria-labelledby=publication-cover-title]');section.scroll_into_view_if_needed()
                        page.wait_for_timeout(300);section.screenshot(path=str(folder/'publication-cover-desktop.png'));shots.append(folder/'publication-cover-desktop.png')
                    page.close()
        finally:browser.close()
    return shots


def capture_validation(base,ids,lang):
    """VALID-LINKS-S15, VALID-UI-S06: after seed_stopped_validation — the «Узгодженість сцени» panel of scene 2 (brief not
    checked, prose with the Auditor's quote, memory consistent, «Перевірити Ревізором» with its calls) and the expanded
    run row of the stopped book validation with «Перейти до сцени 1». Element shots on a tall page, so the sticky tabs
    never cover them."""
    from playwright.sync_api import sync_playwright
    shots=[];folder=OUT/lang;folder.mkdir(parents=True,exist_ok=True);story,scene=ids['story_id'],ids['scene_id']
    with sync_playwright() as p:
        browser=p.chromium.launch()
        try:
            page=browser.new_page(viewport={'width':1280,'height':800},locale='uk-UA' if lang=='uk' else 'en-US')
            page.goto(base+'/');page.locator(f'[data-ui-locale={lang}]').click();page.wait_for_load_state('networkidle')
            page.set_viewport_size({'width':1280,'height':1800})
            page.goto(f'{base}/stories/{story}?scene={scene}&material=draft');page.wait_for_load_state('networkidle')
            panel=page.locator('#scene-consistency')
            panel.locator('.consistency-cost').wait_for(state='visible')
            page.locator('#run-stop-scene').wait_for(state='visible')
            page.mouse.move(0,0);page.wait_for_timeout(300)
            path=folder/'scene-consistency-desktop.png';panel.screenshot(path=str(path));shots.append(path)
            path=folder/'run-progress-desktop.png';page.locator('#workspace-status-row').screenshot(path=str(path));shots.append(path)
            page.close()
        finally:browser.close()
    return shots


def capture_editor_import(base,ids,lang,docx):
    """EDITOR-IMPORT-S11: the import dialog with the summary of the editor's DOCX; nothing is imported."""
    from playwright.sync_api import sync_playwright
    folder=OUT/lang;folder.mkdir(parents=True,exist_ok=True);story,scene=ids['story_id'],ids['scene_id']
    with sync_playwright() as p:
        browser=p.chromium.launch()
        try:
            page=browser.new_page(viewport={'width':1280,'height':800},locale='uk-UA' if lang=='uk' else 'en-US')
            page.goto(base+'/');page.locator(f'[data-ui-locale={lang}]').click();page.wait_for_load_state('networkidle')
            page.goto(f'{base}/stories/{story}?scene={scene}&material=draft');page.wait_for_load_state('networkidle')
            page.locator('#story-menu-toggle').click();page.locator('#import-edition').click()
            dialog=page.locator('#editor-import-dialog');dialog.wait_for(state='visible')
            dialog.locator('#editor-import-file').set_input_files({'name':'edition.docx','buffer':docx,
                'mimeType':'application/vnd.openxmlformats-officedocument.wordprocessingml.document'})
            dialog.locator('#editor-import-summary').wait_for(state='visible')
            page.mouse.move(0,0);path=folder/'editor-import-desktop.png';shot(page,path,[])
            page.close()
        finally:browser.close()
    return [path]


def capture_manuscript_import(base,lang,sample):
    """MANUSCRIPT-IMPORT-S11: the library dialog on its preview step with the neutral manuscript; nothing is imported."""
    from playwright.sync_api import sync_playwright
    folder=OUT/lang;folder.mkdir(parents=True,exist_ok=True);name,content=sample
    with sync_playwright() as p:
        browser=p.chromium.launch()
        try:
            page=browser.new_page(viewport={'width':1280,'height':900},locale='uk-UA' if lang=='uk' else 'en-US')
            page.goto(base+'/');page.locator(f'[data-ui-locale={lang}]').click();page.wait_for_load_state('networkidle')
            page.locator('#manuscript-import-open').click()
            dialog=page.locator('#manuscript-import-dialog');dialog.wait_for(state='visible')
            dialog.locator('#manuscript-import-file').set_input_files({'name':name,'buffer':content,'mimeType':'text/markdown'})
            dialog.locator('#manuscript-import-preview').wait_for(state='visible')
            # The scenes from the first chapter on: the separator split, the proposed boundary and the epilogue in view.
            dialog.locator('.manuscript-import-scene').nth(1).evaluate('node=>node.scrollIntoView({block:"start"})')
            page.mouse.move(0,0);path=folder/'manuscript-import-desktop.png';shot(page,path,[])
            page.close()
        finally:browser.close()
    return [path]


EXTRACT={
    'uk':{'title':'Човен біля маяка','scenes':[('Пірс','Олена стояла на пірсі. Марко махнув їй з човна й гукнув: «Оленко, я повернуся до ночі!»'),
                                              ('Шторм','Уночі Марко запалив маяк, і той світив до ранку. Олена бачила світло з вікна.')],
          'hero':'Олена','new':'Марко','other':[('Марк',True),('рибалка',False)],'alias':'Оленка',
          'quotes':['Марко махнув їй з човна','Уночі Марко запалив маяк'],
          'places':[[('Пірс',True)],[('Маяк',True),('Маяк / ліхтарна',False)]]},
    'en':{'title':'A boat by the lighthouse','scenes':[('The pier','Helen stood on the pier. Mark waved to her from the boat and called: "Nell, I will be back by night!"'),
                                                      ('The storm','At night Mark lit the lighthouse, and it shone until morning. Helen saw the light from her window.')],
          'hero':'Helen','new':'Mark','other':[('Marky',True),('fisherman',False)],'alias':'Nell',
          'quotes':['Mark waved to her from the boat','At night Mark lit the lighthouse'],
          'places':[[('Pier',True)],[('Lighthouse',True),('Lighthouse / lamp room',False)]]},
}


def seed_character_proposal(data_dir,lang):
    """CHARACTER-EXTRACT (R-51, spec §6): a second neutral book with the author's prose of two scenes, card of the heroine
    and a finished character search whose proposal is waiting: a new card with two quotes and other names (one not
    suggested), a new name for the heroine, the heroine as the main character, both casts and the places of both scenes
    (spec 2: new cards; the lamp room is not named in the prose, so it is not suggested). No model calls."""
    from storygen.domain import ContentRating, SceneCreate, StoryCreate, new_id
    from storygen.generation.dependencies import save_manual_prose
    from storygen.generation.extract_run import proposal_fingerprint
    from storygen.run_models import Run, RunRequest
    from storygen.storage.repository import Repository
    repo=Repository(Path(data_dir));spec=EXTRACT[lang]
    story=repo.create_story(StoryCreate(title=spec['title'],language=lang))
    story=repo.update_story_rating(story.id,ContentRating(sexual=0,violence=0,themes=0),story.revision)
    scenes=[]
    for title,text in spec['scenes']:
        scene=repo.create_scene(story.id,SceneCreate(title=title))
        save_manual_prose(repo,scene.id,text,repo.get_scene(scene.id).revision);scenes.append(repo.get_scene(scene.id))
    from storygen.characters.service import save_character_material
    save_character_material(repo,story.id,[{'id':None,'schema_version':2,'name':spec['hero'],'entries':[]}],repo.get_story(story.id).revision)
    from storygen.characters.models import load_characters
    story=repo.get_story(story.id);hero=load_characters(repo.read_text(story.characters_version_id))[0].id
    scenes=[repo.get_scene(scene.id) for scene in scenes]
    quote=lambda scene,text:{'version_id':scene.heads['prose'],'scene_id':scene.id,'quote':text}
    body={'cards':[{'key':'n1','name':spec['new'],'other_names':[{'name':name,'suggested':flag} for name,flag in spec['other']],
                    'quotes':[quote(scene,text) for scene,text in zip(scenes,spec['quotes'])],'first_scene_id':scenes[0].id}],
          'name_updates':[{'card_id':hero,'names':[{'name':spec['alias'],'suggested':True}]}],
          'protagonist':{'ref':hero,'scores':[1.0,1.0]},
          'casts':[{'scene_id':scenes[0].id,'mode':'set','participants':[hero,'n1']},{'scene_id':scenes[1].id,'mode':'set','participants':[hero,'n1']}],
          'locations':[{'scene_id':scene.id,'mode':'set','places':[{'ref':f'l{index}{number}','path':path,'new':True,'suggested':flag}
                                                                   for number,(path,flag) in enumerate(places,1)]}
                       for index,(scene,places) in enumerate(zip(scenes,spec['places']),1)],
          'skipped_scenes':[],'calls':2,'partial':False,'cost_usd':'0.0040',
          'source':{'scenes':{s.id:{'version_id':s.heads['prose'],'sha256':repo.get_version(s.heads['prose']).sha256} for s in scenes},
                    'start_cards_version_id':story.characters_version_id,'group_words':5000}}
    body['fingerprint']=proposal_fingerprint(body)
    repo.enqueue_run(Run(id=new_id(),story_id=story.id,request_id='extract-'+new_id(),state='completed',tasks=[],
                         request=RunRequest(story_id=story.id,mode='character_extract',group_words=5000),checkpoint={'phase':'done','proposal':body}))
    return story.id


def capture_character_proposal(base,story,lang):
    """CHARACTER-EXTRACT (R-51): the «Пошук персонажів і місць у прозі» section of the characters page with the waiting proposal;
    nothing is accepted."""
    from playwright.sync_api import sync_playwright
    folder=OUT/lang;folder.mkdir(parents=True,exist_ok=True)
    with sync_playwright() as p:
        browser=p.chromium.launch()
        try:
            page=browser.new_page(viewport={'width':1280,'height':1600},locale='uk-UA' if lang=='uk' else 'en-US')
            page.goto(base+'/');page.locator(f'[data-ui-locale={lang}]').click();page.wait_for_load_state('networkidle')
            page.goto(f'{base}/stories/{story}/characters');page.wait_for_load_state('networkidle')
            section=page.locator('#character-extract');page.locator('#character-proposal-accept').wait_for(state='visible')
            # The dry-run line settles from «Перевіряю вибране…» to the count of the memory that would go stale.
            page.wait_for_function("()=>!(document.querySelector('#character-proposal-stale')?.textContent||'…').includes('…')")
            page.mouse.move(0,0);page.wait_for_timeout(300)
            path=folder/'character-proposal-desktop.png';section.screenshot(path=str(path))
            page.close()
        finally:browser.close()
    return [path]


FACTS={
    'uk':{'title':'Човен Петра','scenes':['Ранок','Шторм'],'prose':['Синій човен Петра стояв біля пристані.','Анна впізнала червоний човен Петра здалеку.'],
          'facts':['Човен Петра синій','Човен Петра червоний'],'why':'Раніше човен Петра був синій, а в цій сцені він червоний.'},
    'en':{'title':"Peter's boat",'scenes':['Morning','The storm'],'prose':["Peter's blue boat stood by the pier.","Anna knew Peter's red boat from afar."],
          'facts':["Peter's boat is blue","Peter's boat is red"],'why':"Earlier Peter's boat was blue, and in this scene it is red."},
}


def seed_fact_finding(data_dir,lang):
    """FACT-CHECK-S10: a neutral book of two scenes with memory and one stored finding. No model calls."""
    from storygen.domain import ContentRating,SceneCreate,StoryCreate,now
    from storygen.factcheck.models import FactCoverage,FactFinding,FactSide
    from storygen.generation.dependencies import save_manual_prose
    from storygen.generation.fact_check_input import records_sha,scene_input
    from storygen.memory.journal import MemoryJournal,_add_event
    from storygen.memory.service import save_scene_memory
    from storygen.storage import fact_check as rows
    from storygen.storage.link_decisions import decide_link
    from storygen.storage.links import decision_marker
    from storygen.storage.repository import Repository
    repo=Repository(Path(data_dir));spec=FACTS[lang]
    story=repo.create_story(StoryCreate(title=spec['title'],language=lang))
    story=repo.update_story_rating(story.id,ContentRating(sexual=0,violence=0,themes=0),story.revision)
    scenes=[repo.create_scene(story.id,SceneCreate(title=title)) for title in spec['scenes']]
    journal=MemoryJournal()
    for scene,text,fact in zip(scenes,spec['prose'],spec['facts']):
        prose=save_manual_prose(repo,scene.id,text,repo.get_scene(scene.id).revision)
        event=_add_event('facts',fact,prose.id,text,len(journal.events))
        journal=MemoryJournal(source_prose_ids=journal.source_prose_ids+[prose.id],events=journal.events+[event])
        save_scene_memory(repo,scene.id,journal.model_dump_json(),repo.get_scene(scene.id).revision)
        memory=link_states(repo,story.id,scene.id)['memory']
        if memory.status!='valid':decide_link(repo,scene.id,'memory','approve',memory.fingerprint,decision_marker(repo.context_view(story.id),scene.id,'memory'))
    last=scenes[1].id;view=repo.context_view(story.id);item=scene_input(view,view.peek_scene(last))
    own,past=(FactSide(claim_id=r.claim_id,text=r.text,quote=r.quote) for r in (item.own[0],item.past[0]))
    key=rows.finding_key(last,own,item.past[0].source,past)
    rows.publish_scene(repo,FactCoverage(story_id=story.id,scene_id=last,input_fingerprint='0'*64,records_sha=records_sha(item),models={},prompts={},
        finding_keys=[key],scenes_without_facts=item.scenes_without_facts,state='complete',reasons=[],run_id='shot',at=now()),
        {key:FactFinding(story_id=story.id,scene_id=last,own=own,source=item.past[0].source,book=past,confidence=95,explanation=spec['why'],
                         dismissed_at=None,judge=None,run_id='shot',attempt_id='shot')})
    return story.id,last


def capture_fact_check(base,story,scene,lang):
    """FACT-CHECK-S10: the open «Факти» panel with one finding; nothing is started."""
    from playwright.sync_api import sync_playwright
    folder=OUT/lang;folder.mkdir(parents=True,exist_ok=True)
    with sync_playwright() as p:
        browser=p.chromium.launch()
        try:
            page=browser.new_page(viewport={'width':1280,'height':1200},locale='uk-UA' if lang=='uk' else 'en-US')
            page.goto(base+'/');page.locator(f'[data-ui-locale={lang}]').click();page.wait_for_load_state('networkidle')
            page.goto(f'{base}/stories/{story}?scene={scene}&material=prose');page.wait_for_load_state('networkidle')
            section=page.locator('#facts-section');section.locator('summary').first.click()
            section.locator('.fact-finding').wait_for();page.mouse.move(0,0);page.wait_for_timeout(300)
            path=folder/'fact-check-desktop.png';section.screenshot(path=str(path))
            page.close()
        finally:browser.close()
    return [path]


def capture_author_mode(base,ids,lang):
    """WRITING-MODE-S09 (R-49): the workspace of a «Пишу сам» story offers «Писати прозу» instead of a model run."""
    from playwright.sync_api import sync_playwright
    story,scene=ids['story_id'],ids['scene_id'];folder=OUT/lang;shots=[]
    with sync_playwright() as p:
        browser=p.chromium.launch()
        try:
            page=browser.new_page(viewport={'width':1280,'height':800},locale='uk-UA' if lang=='uk' else 'en-US')
            page.goto(base+'/');page.locator(f'[data-ui-locale={lang}]').click();page.wait_for_load_state('networkidle')
            revision=page.request.get(f'{base}/api/stories/{story}').json()['story']['revision']
            page.request.put(f'{base}/api/stories/{story}/writing-mode',data={'writing_mode':'author','expected_revision':revision})
            page.goto(f'{base}/stories/{story}?scene={scene}&material=plan');page.wait_for_load_state('networkidle')
            page.locator('#workspace-scene-status').wait_for();shot(page,folder/'workspace-author-desktop.png',shots)
        finally:browser.close()
    return shots


# ONBOARDING-WIZARD: the steps of /welcome. Steps 1–2 come from the main server (no key); steps 5–7 from a server of their
# own with a placeholder key in its .env and a route saved from an offline catalog, so no request leaves the computer.
# Step 3 needs the live OpenRouter catalog and is described on the site in words only.
RESULT={
    'uk':{'title':'Пірс на світанку','scenes':[('Пірс','Олена стояла на пірсі. Марко махнув їй з човна.'),
                                              ('Шторм','Уночі Марко запалив маяк, і той світив до ранку.'),('Ранок','Зранку човен повернувся до пірса.')],
          'hero':'Олена','quote':'Олена стояла на пірсі','memory':'Олена чекає на пірсі, Марко пливе до неї.','memory_quote':'Марко махнув їй з човна'},
    'en':{'title':'The pier at dawn','scenes':[('The pier','Helen stood on the pier. Mark waved to her from the boat.'),
                                              ('The storm','At night Mark lit the lighthouse, and it shone until morning.'),('Morning','In the morning the boat came back to the pier.')],
          'hero':'Helen','quote':'Helen stood on the pier','memory':'Helen waits on the pier while Mark sails to her.','memory_quote':'Mark waved to her from the boat'},
}
PLACEHOLDER_KEY='sk-or-v1-screenshot-placeholder'  # never sent: the shots make no provider request


def offline_catalog():
    """An OpenRouter client that answers from the bundle file itself (MockTransport): the route is saved without a network."""
    import httpx
    from storygen.onboarding.bundles import load_bundles
    models=sorted({c.model for b in load_bundles().bundles for cs in b.roles.values() for c in cs})
    def handle(request):
        return httpx.Response(200,json={'data':[{'id':m,'name':m,'context_length':131072,'top_provider':{'max_completion_tokens':32768},
            'pricing':{'prompt':'0.0000001','completion':'0.0000004'}} for m in models]})
    return httpx.Client(transport=httpx.MockTransport(handle))


def seed_welcome_route(data_dir):
    from storygen.onboarding.bundles import materialize
    from storygen.onboarding.route import DefaultRoute, save_route
    from storygen.storage.repository import Repository
    repo=Repository(Path(data_dir))
    previous=os.environ.get('OPENROUTER_API_KEY');os.environ['OPENROUTER_API_KEY']=PLACEHOLDER_KEY  # the catalog is offline
    try:profile_id,version=materialize(repo,'cheap',offline_catalog())
    finally:
        if previous is None:os.environ.pop('OPENROUTER_API_KEY',None)
        else:os.environ['OPENROUTER_API_KEY']=previous
    save_route(repo,DefaultRoute(kind='openrouter',revision=0,profile_id=profile_id,profile_version=version,writing_mode='obscura',
                                 bundle_id='cheap',bundle_data_version=1),None)
    return repo


def wizard_story(repo,story_id):
    from storygen.onboarding.wizard import load_record, save_record
    record=load_record(repo);save_record(repo,record.model_copy(update={'story_id':story_id}),record.revision)


def seed_welcome_result(repo,lang):
    """A book whose first scene is the whole first range, with an accepted card and the memory of that scene: step 7."""
    import json
    from datetime import datetime, timezone
    from storygen.domain import ContentRating, ManuscriptImportOrigin, StoryCreate
    from storygen.memory.service import save_scene_memory
    from storygen.onboarding.route import apply_route
    from storygen.storage.manuscript_store import publish_manuscript
    from storygen.storage.scene_cast import apply_cast
    spec=RESULT[lang]
    origin=ManuscriptImportOrigin(file_name='pier.md',file_sha256='d'*64,imported_at=datetime.now(timezone.utc))
    story,scenes=publish_manuscript(repo,StoryCreate(title=spec['title'],language=lang,content_rating=ContentRating(sexual=0,violence=0,themes=0)),
                                    [(title,text,'markdown',None,8000 if n==0 else len(text.split())) for n,(title,text) in enumerate(spec['scenes'])],origin,False)
    apply_route(repo,story.id)
    entry={'id':'q1','text':f'«{spec["quote"]}»' if lang=='uk' else f'“{spec["quote"]}”','availability':'from_scene','available_from_scene_id':scenes[0].id,
           'origin':'model','sources':[{'version_id':scenes[0].heads['prose'],'quote':spec['quote']}]}
    cards=repo.save_version(story.id,None,'character_cards',json.dumps([{'id':'A','schema_version':2,'name':spec['hero'],'entries':[entry]}],ensure_ascii=False),[])
    repo.publish_story_material(story.id,'characters_version_id',cards.id,repo.get_story(story.id).revision)
    apply_cast(repo,story.id,{scene.id:['A'] for scene in scenes},repo.get_story(story.id).revision)
    first=repo.get_scene(scenes[0].id);prose_id=first.heads['prose']
    save_scene_memory(repo,first.id,json.dumps({'source_prose_ids':[prose_id],'facts':[{'text':spec['memory'],'source_version_id':prose_id,
                      'quote':spec['memory_quote']}]},ensure_ascii=False),first.revision)
    return story.id


def capture_welcome_start(base,lang):
    """Steps 1 and 2 on the main server: the way, then the key step without a key."""
    import json
    from playwright.sync_api import sync_playwright
    folder=OUT/lang;folder.mkdir(parents=True,exist_ok=True);paths=[]
    with sync_playwright() as p:
        browser=p.chromium.launch()
        try:
            page=browser.new_page(viewport={'width':1280,'height':900},locale='uk-UA' if lang=='uk' else 'en-US')
            page.goto(base+'/');page.locator(f'[data-ui-locale={lang}]').click();page.wait_for_load_state('networkidle')
            page.goto(base+'/welcome');page.locator('#welcome[data-step="way"]').wait_for()
            page.mouse.move(0,0);path=folder/'welcome-way-desktop.png';shot(page,path,paths)
            page.locator('#welcome-way-openrouter').click();page.locator('#welcome-key-input').wait_for(state='visible')
            page.mouse.move(0,0);path=folder/'welcome-key-desktop.png';shot(page,path,paths)
            page.close()
        finally:browser.close()
    return paths


def capture_welcome_book(work,lang):
    """Steps 5–7 on a server of their own: the manuscript step, the first chapters of the built-in sample and the result."""
    from playwright.sync_api import sync_playwright
    from storygen.onboarding.sample import import_sample
    data=work/lang/'welcome'/'data';data.mkdir(parents=True)
    repo=seed_welcome_route(data)
    env_file=work/lang/'welcome'/'placeholder.env';env_file.write_text(f'OPENROUTER_API_KEY={PLACEHOLDER_KEY}\n',encoding='utf-8')
    port=free_port();ensure_port_free(port);base=f'http://127.0.0.1:{port}'
    env=server_env();env['PYTHON_KEYRING_BACKEND']='keyring.backends.fail.Keyring'  # never the OS store of this computer
    server=subprocess.Popen(server_command(data,port,env_file),cwd=ROOT,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,env=env)
    folder=OUT/lang;folder.mkdir(parents=True,exist_ok=True);paths=[]
    try:
        wait_for(base+'/welcome',server)
        with sync_playwright() as p:
            browser=p.chromium.launch()
            try:
                page=browser.new_page(viewport={'width':1280,'height':900},locale='uk-UA' if lang=='uk' else 'en-US')
                page.goto(base+'/welcome');page.locator(f'[data-ui-locale={lang}]').click();page.wait_for_load_state('networkidle')
                page.goto(base+'/welcome');page.locator('#welcome[data-step="manuscript"]').wait_for()
                page.mouse.move(0,0);path=folder/'welcome-manuscript-desktop.png';shot(page,path,paths)
                wizard_story(repo,import_sample(repo,lang)['story_id'])
                page.goto(base+'/welcome');page.locator('#welcome-first-action[data-kind="extract"] .welcome-cost').wait_for()
                page.mouse.move(0,0);path=folder/'welcome-first-desktop.png';shot(page,path,paths)
                wizard_story(repo,seed_welcome_result(repo,lang))
                page.goto(base+'/welcome');page.locator('#welcome-result-rest').wait_for(state='visible')
                page.mouse.move(0,0);path=folder/'welcome-result-desktop.png';shot(page,path,paths)
                page.close()
            finally:browser.close()
    finally:
        server.terminate()
        try:server.wait(timeout=10)
        except subprocess.TimeoutExpired:server.kill()
    return paths


def capture_welcome_claude(work,lang):
    """ONBOARDING-WIZARD-S16, S17: the Claude Desktop step after «Записати» and step 6 while Claude works, on a server of
    their own whose Claude Desktop settings live in the work folder (never this computer's Claude)."""
    from playwright.sync_api import sync_playwright
    from storygen.onboarding.claude_open import prepare
    from storygen.onboarding.route import ClaudeChatRoute, save_route
    from storygen.onboarding.sample import import_sample
    from storygen.onboarding.wizard import load_record, save_record
    from storygen.storage.repository import Repository
    root=work/lang/'claude';data=root/'data';data.mkdir(parents=True)
    repo=Repository(data)
    record=load_record(repo);save_record(repo,record.model_copy(update={'route_kind':'claude_chat','step':'claude'}),record.revision)
    profile=root/'profile';(profile/'local'/'AnthropicClaude').mkdir(parents=True);(profile/'roaming'/'Claude').mkdir(parents=True)
    (profile/'roaming'/'Claude'/'claude_desktop_config.json').write_text('{"mcpServers": {}}',encoding='utf-8')
    env_file=root/'empty.env';env_file.write_text('',encoding='utf-8')
    env=server_env();env.update(LOCALAPPDATA=str(profile/'local'),APPDATA=str(profile/'roaming'),USERPROFILE=str(profile),
                                PYTHON_KEYRING_BACKEND='keyring.backends.fail.Keyring')
    port=free_port();ensure_port_free(port);base=f'http://127.0.0.1:{port}'
    server=subprocess.Popen(server_command(data,port,env_file),cwd=ROOT,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,env=env)
    folder=OUT/lang;folder.mkdir(parents=True,exist_ok=True);paths=[]
    try:
        wait_for(base+'/welcome',server)
        with sync_playwright() as p:
            browser=p.chromium.launch()
            try:
                page=browser.new_page(viewport={'width':1280,'height':900},locale='uk-UA' if lang=='uk' else 'en-US')
                page.goto(base+'/welcome');page.locator(f'[data-ui-locale={lang}]').click();page.wait_for_load_state('networkidle')
                page.goto(base+'/welcome');page.locator('#welcome[data-step="claude"]').wait_for()
                page.locator('#welcome-claude-connect').click();page.locator('#welcome-claude-result .actions button').first.wait_for()
                page.mouse.move(0,0);path=folder/'welcome-claude-desktop.png';shot(page,path,paths)
                save_route(repo,ClaudeChatRoute(kind='claude_chat',revision=0,writing_mode='chat'),None)  # as «Далі» of the mode step
                story_id=import_sample(repo,lang)['story_id'];wizard_story(repo,story_id);prepare(repo,story_id,'extract')
                page.goto(base+'/welcome');page.locator('#welcome-first-action[data-kind="chat"]').wait_for()
                page.mouse.move(0,0);path=folder/'welcome-claude-first-desktop.png';shot(page,path,paths)
                page.close()
            finally:browser.close()
    finally:
        server.terminate()
        try:server.wait(timeout=10)
        except subprocess.TimeoutExpired:server.kill()
    return paths


def shot(page,path,shots):
    page.wait_for_timeout(300);page.screenshot(path=str(path));shots.append(path)


def main(argv=None):
    if hasattr(sys.stdout,'reconfigure'):sys.stdout.reconfigure(encoding='utf-8')
    parser=argparse.ArgumentParser(description='Зняти знімки сайту інструкцій з нейтральних творів.')
    parser.add_argument('--work-dir',help='порожній каталог для тимчасових даних (типово новий у C:\\tmp\\shots)')
    parser.add_argument('--port',type=int)
    parser.add_argument('--only',choices=['welcome'],help='зняти лише знімки майстра першого запуску')
    args=parser.parse_args(argv)
    if args.work_dir:
        work=resolve_work_dir(args.work_dir)
    else:
        container=None
        if sys.platform=='win32':
            base=Path(r'C:\tmp\shots')
            try:
                base.mkdir(parents=True,exist_ok=True)
                container=str(base)
            except OSError:
                container=None
        work=Path(tempfile.mkdtemp(prefix='obscura-shots-',dir=container))
    shots=[]
    for lang in STORIES:  # one data folder and server per language: each library shows only its own story
        data=work/lang/'data'
        if data.exists() and any(data.iterdir()):raise SystemExit(f'{data} не порожній: знімки беруться лише з нового seed')
        ids=seed(data,[lang]);port=args.port or free_port();ensure_port_free(port);base=f'http://127.0.0.1:{port}'
        env_file=work/lang/'empty.env';env_file.write_text('',encoding='utf-8')
        server=subprocess.Popen(server_command(data,port,env_file),cwd=ROOT,
                                stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,env=server_env())
        try:
            wait_for(base+'/',server)
            if args.only is None:
                shots+=capture(base,ids,[lang])
                seed_stopped_validation(data,ids[lang])
                shots+=capture_validation(base,ids[lang],lang)
                from storygen.storage.repository import Repository
                shots+=capture_editor_import(base,ids[lang],lang,editor_import_docx(Repository(data),ids[lang]['story_id'],lang))
                shots+=capture_manuscript_import(base,lang,manuscript_sample(lang))
                shots+=capture_character_proposal(base,seed_character_proposal(data,lang),lang)
                shots+=capture_fact_check(base,*seed_fact_finding(data,lang),lang)
                shots+=capture_author_mode(base,ids[lang],lang)  # it switches the story to «Пишу сам»
            shots+=capture_welcome_start(base,lang)  # last: it writes the wizard record
        finally:
            server.terminate()
            try:server.wait(timeout=10)
            except subprocess.TimeoutExpired:server.kill()
        shots+=capture_welcome_book(work,lang)
        shots+=capture_welcome_claude(work,lang)
    for path in shots:print(path.relative_to(ROOT).as_posix())
    print(f'Знімків: {len(shots)}; тимчасові дані: {work}')
    return 0


if __name__=='__main__':sys.exit(main())
