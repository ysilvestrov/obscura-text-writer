"""DRAFT-CHAIN: a story whose four steps are answered by a fake gateway, and a driver of the queue without its thread."""
import json

from storygen.authoring.blueprints import save_role_settings
from storygen.domain import ContentRating, SceneCreate, StoryCreate
from storygen.generation.draft_chain import advance, chain_runs, start
from storygen.generation.draft_chain_plan import chain_plan
from storygen.generation.worker import RunCoordinator
from storygen.providers.models import ProviderSettings, RoleSettings
from storygen.providers.streaming import GenerationEvent
from storygen.storage.repository import Repository
from tests.generation.test_audit_run import drive
from tests.storage.test_links import save_manual_brief

DRAFT = 'Кіт спав на лаві.\n\nЛампа горіла. Вона йшов до дому.'
EDITED = 'Кіт спав на лаві.\n\nЛампа горіла. Вона йшла додому.'
FINAL = 'Кіт спав на лаві.\n\nЛампа ледь блимала. Вона йшла додому.'
NOTE = {'title': 'Пласко', 'quotes': [{'scene': 1, 'text': 'Лампа горіла'}], 'comment': 'Оживіть.'}
LOST = {'title': 'Чуже', 'quotes': [{'scene': 1, 'text': 'Цього в сцені немає'}], 'comment': 'Перевірте.'}
UNUSABLE = '{"notes":['


def notes(*items):
    return json.dumps({'notes': list(items)}, ensure_ascii=False)


class Gateway:
    """Answers by stage in order, the last one again when they run out; an exception is raised; `during[stage]` runs inside a call."""

    def __init__(self, **answers):
        self.answers = {'draft': [DRAFT], 'edit': [EDITED], 'literary': [notes(NOTE)], 'rewrite': [FINAL], **answers}
        self.during, self.calls = {}, []

    def stream(self, context, cancel):
        self.calls.append(context.stage)
        if context.stage in self.during:
            self.during[context.stage]()
        answers = self.answers[context.stage]
        answer = answers.pop(0) if len(answers) > 1 else answers[0]
        if isinstance(answer, Exception):
            raise answer
        yield GenerationEvent(type='delta', text=answer)
        yield GenerationEvent(type='terminal', finish_reason='stop')


def role(repo, story_id, name, **values):
    settings = RoleSettings(**{'provider': ProviderSettings(model=name), 'context_tokens': 100_000, 'max_output_tokens': 8_000,
                               'max_input_chars': 500_000, **({'edit_mode': 'diff', 'edit_pass_limit': 3} if name == 'editor' else {}), **values})
    save_role_settings(repo, story_id, name, settings, repo.get_story(story_id).revision)


class Book:
    def __init__(self, tmp_path, **answers):
        self.repo = Repository(tmp_path)
        self.story = self.repo.create_story(StoryCreate(title='Твір', writing_mode='obscura', content_rating=ContentRating(sexual=0, violence=0, themes=0)))
        self.scene = self.repo.create_scene(self.story.id, SceneCreate(title='Сцена', beats='Студія'))
        for name in ('writer', 'editor', 'literary'):
            role(self.repo, self.story.id, name)
        save_manual_brief(self.repo, self.scene)
        self.gateway = Gateway(**answers)
        self.worker = RunCoordinator(self.repo, lambda _: self.gateway, retry_wait_s=0)

    def start(self, request_id='chain'):
        return start(self.worker, self.scene.id, request_id, chain_plan(self.worker, self.scene.id)['plan_fingerprint'])

    def step(self, run):
        """One run of the queue with what the worker does after it; the current run of the chain."""
        try:
            drive(self.worker, run.id)
        except RuntimeError as error:  # the queue's thread records it so
            failed = self.repo.get_run(run.id)
            failed.state, failed.error = 'failed', self.worker._failure_message(failed, error)
            self.repo.save_run(failed)
        return self.go_on(run)

    def go_on(self, run):
        advance(self.worker, run.id)
        return self.current(run)

    def current(self, run):
        return chain_runs(self.repo, run)[-1]

    def until(self, step):
        """A chain whose run of `step` is queued."""
        run = self.start()
        for _ in range(('draft', 'edit', 'literary', 'rewrite').index(step)):
            run = self.step(run)
        assert (run.request.draft_chain.step, run.state) == (step, 'queued'), self.words(run)
        return run

    def text(self, head):
        return self.repo.read_text(self.repo.get_scene(self.scene.id).heads[head])

    def words(self, run):
        """What the chain said about the run: its stops and its end."""
        return [(event.type, event.data) for event in self.repo.list_run_events(run.id, types=('draft_chain_stopped', 'draft_chain_done'))]

    def stop_of(self, run):
        [(kind, data)] = self.words(run)
        assert kind == 'draft_chain_stopped'
        return data['step'], data['reason'], data['final']
