"""FACT-CHECK-S06: the queue run `fact_check` — tags new facts, merges their names, then checks one scene after another.

On start the run takes a fresh plan (`fact_check_plan`), which must still match the plan the author saw, and keeps a
checkpoint (phases `tagging → canon → arbiter ⇄ judge`, then `done`). Every call is counted before it is sent, so the run
never makes more than `calls_bound` calls, after a resume or a restart too.

- Nothing inside a step is kept in the checkpoint: a step interrupted anywhere is simply done again, and every request the
  run has an answer for already (its own attempts, by request fingerprint, in order) takes that answer instead of a call.
  So an answer is never bought twice, and a retry is told from a first try by its place in the queue.
- A rejected, empty, cut or damaged answer is asked again once; the arbiter's retry after a cut answer goes without
  reasoning (FACT-CHECK-S12), and a provider's HTTP 400 on that retry leaves the request without an answer. Any other
  failure (provider, refusal, budget) stops the run `failed`; resuming continues within the bound.
- A scene is saved in one transaction after its judge, only while its facts are the ones the requests had. Nothing but the
  rows of `storage.fact_check` is written."""
import hashlib
import json

from pydantic import ValidationError

from ..domain import now
from ..factcheck import prompts, tagging
from ..factcheck.buckets import MAX_BOOK_FACTS, arbiter_requests, dedupe_pairs, drop_transitions, parse_pairs, scene_buckets
from ..factcheck.judging import judge_request, parse_decisions
from ..factcheck.models import FactCanon, FactCoverage, FactFinding, FactSide, FindingJudge, Pair, Record
from ..memory.projection import slot_label
from ..storage import fact_check as rows
from . import stages
from .entities_run import SKIP_BOUND
from .extract_run import UNSENT_FAILURES, _Announced, _cancelling, _cost_nanos, _finish, _save_checkpoint, _unsent
from .fact_check_context import FACT_CHECK_STAGES, TooLarge, build_fact_context, quiet_settings
from .fact_check_input import NO_MEMORY, SERIES_START, find_fact, has_input, prose_text, records_sha, scene_input, story_inputs
from .fact_check_plan import NOT_FOR_SCENE, executors, no_role, stage_calls, stage_prices, story_records, tag_batch_size, untagged_keys
from .fact_check_view import is_pending, judged_sha, scene_state, source_paragraph, text_sha
from .facts_context import pass_effort
from .facts_run import RETRIED_FAILURES, SCENE_GONE

TAGS, CANON, ARBITER, JUDGE = FACT_CHECK_STAGES
ACTIVE_PHASES = frozenset({'tagging', 'canon', 'arbiter', 'judge'})
MAX_REQUESTS = 10  # of the arbiter, per scene
UNTAGGED, NAMES_NOT_MERGED, TOO_MANY_FACTS = 'untagged', 'names_not_merged', 'too_many_facts'
ARBITER_FAILED, ARBITER_TOO_LARGE, JUDGE_TOO_LARGE = 'arbiter_failed', 'arbiter_too_large', 'judge_too_large'
ARBITER_OUTPUT_LIMIT = 'arbiter_output_limit'  # both tries cut, or the retry without reasoning refused (FACT-CHECK-S12)
NO_ARBITER_ANSWER = frozenset({ARBITER_FAILED, ARBITER_OUTPUT_LIMIT})
MATERIAL_CHANGED = 'матеріал сцени змінився під час перевірки; відповіді збережено у спробах'
ORIGIN = {'uk': ('сцена {}', 'попередня книга'), 'en': ('scene {}', 'earlier book')}


class _Ended(Exception):
    """The run was finished, paused or failed; its state is saved."""


class _BoundSpent(Exception):
    pass


class _TagsSpent(Exception):
    pass


def _sha(value) -> str:
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode('utf-8')).hexdigest()


def short_id(record) -> str:
    """The id a tag request shows, as on the bench."""
    return 'v_' + hashlib.sha1(f'{record.claim_id}\n{record.text}'.encode()).hexdigest()[:12]


def owners(records) -> dict[str, str]:
    return {record.key: record.owner for record in records if record.owner}


def tag_batches(keys, records, size=tagging.TAG_BATCH) -> list[list[str]]:
    """Batches of up to `size` keys in order; two records with one short id never meet in a batch."""
    batches, ids, rest = [], set(), list(keys)
    while rest:
        batch, later, ids = [], [], set()
        for n, key in enumerate(rest):
            if len(batch) == size:
                later += rest[n:]
                break
            id = short_id(records[key])
            if id in ids:
                later.append(key)
            else:
                ids.add(id)
                batch.append(key)
        batches.append(batch)
        rest = later
    return batches


def publish(run, partial: bool, exhausted: bool = False) -> dict:
    """The phase `done` checkpoint with the summary of the scenes checked so far. `exhausted`: the calls bound is spent, and
    the scenes still to check are skipped with `SKIP_BOUND`; on cancel they are simply not checked."""
    from .audit_cost import usd
    checkpoint = run.checkpoint
    skipped = [list(pair) for pair in checkpoint['skipped']]
    if exhausted:
        skipped += [[scene_id, SKIP_BOUND] for scene_id in checkpoint['pending']]
    return {'phase': 'done', 'summary': {
        'scenes': checkpoint['checked'], 'findings': checkpoint['found'], 'partial_scenes': checkpoint['partial_scenes'],
        'skipped': [{'scene_id': scene_id, 'reason': reason} for scene_id, reason in skipped],
        'partial': partial, 'calls': checkpoint['calls'], 'cost_usd': usd(checkpoint['cost_nanos'])}}


def _start(repo, run) -> dict | str:
    """The checkpoint of a fresh plan, or the reason the run cannot start."""
    from .fact_check_plan import PLAN_CHANGED, fact_check_plan
    request, view = run.request, repo.context_view(run.story_id)
    plan = fact_check_plan(repo, run.story_id, request.scene_id, request.fact_check_again, view)
    if request.fact_check_plan_fingerprint is not None and plan['plan_fingerprint'] != request.fact_check_plan_fingerprint:
        return PLAN_CHANGED
    if not plan['ready']:
        return plan['reason']
    found = executors(repo, run.story_id)
    if reason := no_role(found):
        return reason
    records = story_records(story_inputs(view))
    keys = untagged_keys(repo, run.story_id, view.story.language, records, found[TAGS].provider.model)
    prices, _ = stage_prices(repo, found)
    return {'phase': 'tagging', 'tag_model': found[TAGS].provider.model, 'tag_pending': tag_batches(keys, records, tag_batch_size(found[TAGS])),
            'canon_failed': False, 'pending': plan['scenes'], 'scene': None,
            'calls': 0, 'tag_calls': 0, 'tag_bound': stage_calls(len(keys), 0)[TAGS], 'calls_bound': plan['calls_bound'], 'cost_nanos': 0,
            'per_call_nanos': prices, 'checked': 0, 'found': 0, 'partial_scenes': 0,
            'skipped': [[item['scene_id'], item['reason']] for item in plan['skipped']]}


def _category(attempt) -> str | None:
    return (attempt.context.get('fact_check_failure') or {}).get('category')


def _rejected(attempt) -> bool:
    """The provider refused the request itself (HTTP 400): a model with mandatory reasoning refuses `none` so."""
    failure = attempt.context.get('fact_check_failure') or {}
    return attempt.state == 'failed' and failure.get('category') == 'provider_error' and failure.get('http_status') == 400


class _Check:
    def __init__(self, coordinator, run):
        self.coordinator, self.repo, self.run_id, self.story_id = coordinator, coordinator.repo, run.id, run.story_id
        self.again, self.cursor, self.checkpoint = run.request.fact_check_again, run.cursor, run.checkpoint
        self.language = self.repo.get_story(run.story_id).language
        self.answers: dict[str, list[tuple[str | None, str]]] = {}
        cost, cut = 0, set()  # scenes whose last arbiter try was cut: a 400 after it is the quiet retry's
        for attempt in self.repo.list_attempts(run.story_id, run.id):
            if attempt.stage not in FACT_CHECK_STAGES:
                continue
            quiet_refused = attempt.stage == ARBITER and attempt.scene_id in cut and _rejected(attempt)
            if attempt.state == 'completed':
                answer = attempt.context['fact_check_answer']
            elif attempt.state == 'failed' and (_category(attempt) in RETRIED_FAILURES or quiet_refused):
                answer = None  # paid for and unreadable: the next try is the retry
            else:
                if attempt.state != 'failed' or _category(attempt) not in UNSENT_FAILURES:
                    cost += self._cost(attempt)
                continue
            cost += self._cost(attempt)
            if attempt.stage == ARBITER:  # only tries the run keeps: a failure that stopped it (a 500) is no try of the queue
                (cut.add if _category(attempt) == 'output_limit' else cut.discard)(attempt.scene_id)
            self.answers.setdefault(attempt.context['fingerprint'], []).append((answer, attempt.id))
        self.checkpoint['cost_nanos'] = max(cost, self.checkpoint['cost_nanos'])  # a crash may have lost the last one

    # --- the queue

    def _cost(self, attempt) -> int:
        from .audit_cost import usd
        nanos = self.checkpoint['per_call_nanos'][attempt.stage]
        return _cost_nanos(attempt, None if nanos is None else usd(nanos))

    def save(self):
        return _save_checkpoint(self.coordinator, self.run_id, self.checkpoint)

    def end(self, state, error=None, partial=None, exhausted=False):
        with self.coordinator.condition:
            run = self.coordinator.get_run(self.run_id)
            run.checkpoint = self.checkpoint
            if partial is not None:
                run.checkpoint = publish(run, partial, exhausted)
            _finish(self.coordinator, run, state, error)
        raise _Ended

    def gate(self):
        """A pause or a cancel takes effect between steps and before every call."""
        with self.coordinator.condition:
            run = self.coordinator.get_run(self.run_id)
            cancelling, paused = _cancelling(self.coordinator, run), run.state in {'pause_requested', 'paused'}
        if cancelling:
            self.end('cancelled', partial=True)
        if paused:
            self.end('paused')

    def failed(self, message):
        with self.coordinator.condition:
            cancelling = _cancelling(self.coordinator, self.coordinator.get_run(self.run_id))
        if cancelling:
            self.end('cancelled', partial=True)
        self.end('failed', message)

    # --- one request

    def settings(self, stage):
        found = executors(self.repo, self.story_id)
        if reason := no_role(found):
            self.failed(reason)
        return found[stage]

    def build(self, stage, scene_id, user, refs, settings=None):
        settings = settings or self.settings(stage)
        try:
            return build_fact_context(self.repo, self.story_id, scene_id, stage, settings, user, refs)
        except ValidationError:
            raise
        except ValueError as exc:  # the edition limit
            self.failed(str(exc))

    def ask(self, stage, scene_id, bundle, quiet=False) -> tuple[str | None, str]:
        """(answer, attempt id); None for an answer that cannot be read, and for a `quiet` retry the provider refused with
        HTTP 400. An answer the run has already costs nothing."""
        checkpoint, known = self.checkpoint, self.answers.get(bundle.fingerprint)
        if known:
            return known.pop(0)
        self.gate()
        if stage == TAGS and checkpoint['tag_calls'] >= checkpoint['tag_bound']:
            raise _TagsSpent
        if checkpoint['calls'] >= checkpoint['calls_bound']:
            raise _BoundSpent
        self._count(stage, 1)  # counted before the call is sent: an interrupted call still spends the bound
        self.save()
        settings, gateway = bundle.settings, None
        data = {'stage': stage, 'scene_id': scene_id, 'model': settings.provider.model, 'provider': settings.provider.provider,
                'estimated_tokens': bundle.estimated_tokens, 'streaming': False}
        try:
            gateway = _Announced(self.coordinator.gateway_factory(settings.provider),
                                 lambda: self.coordinator.event(self.run_id, 'stage_started', data))
            attempt = stages.execute_stage(self.repo, scene_id, stage, bundle, gateway, self.coordinator.cancel_event, lambda _text: None,
                                           self.run_id, task_cursor=self.cursor)
        except ValidationError:
            raise
        except ValueError as exc:  # a budget refusal, a model policy block: shown as is; resuming asks again
            if _unsent(exc, gateway):
                self._count(stage, -1)
            self.failed(str(exc))
        category = _category(attempt)
        if attempt.state == 'failed' and category in UNSENT_FAILURES:
            self._count(stage, -1)
        else:
            checkpoint['cost_nanos'] += self._cost(attempt)
        self.save()
        self.coordinator.event(self.run_id, 'stage_finished', {'attempt_id': attempt.id, 'state': attempt.state, 'usage': attempt.usage,
                                                               'finish_reason': attempt.finish_reason})
        if attempt.state == 'completed':
            return attempt.context['fact_check_answer'], attempt.id
        if attempt.state == 'cancelled':
            self.end('cancelled', partial=True)
        if category in RETRIED_FAILURES or (quiet and _rejected(attempt)):
            return None, attempt.id
        self.failed(attempt.error)  # a provider or network error, a refusal: the run stops and can be resumed

    def _count(self, stage, n):
        self.checkpoint['calls'] += n
        if stage == TAGS:
            self.checkpoint['tag_calls'] += n

    def twice(self, stage, scene_id, bundle, parse):
        """(parsed answer, attempt id), or None when both tries cannot be read."""
        for _ in range(2):
            answer, attempt_id = self.ask(stage, scene_id, bundle)
            if answer is None and stage == TAGS and _category(self.repo.get_attempt(attempt_id)) == 'output_limit':
                return None  # the same batch would be cut again: halve it
            if answer is not None:
                try:
                    return parse(answer), attempt_id
                except ValueError:
                    pass
        return None

    def arbitrate(self, scene_id, bundle, parse) -> tuple[tuple | None, str | None]:
        """((parsed answer, attempt id), None), or (None, the scene's reason) when neither try can be read. After a cut
        answer the retry goes without reasoning where the provider has such a level (FACT-CHECK-S12)."""
        quiet = False
        for n in range(2):
            answer, attempt_id = self.ask(ARBITER, scene_id, bundle, quiet)
            if answer is not None:
                try:
                    return (parse(answer), attempt_id), None
                except ValueError:
                    pass
            attempt = self.repo.get_attempt(attempt_id)
            if n == 1:
                return None, ARBITER_OUTPUT_LIMIT if _category(attempt) == 'output_limit' or _rejected(attempt) else ARBITER_FAILED
            settings = quiet_settings(bundle.settings) if _category(attempt) == 'output_limit' else None
            if settings is not None:
                built = self.build(ARBITER, scene_id, bundle.user_text, bundle.input_refs, settings)
                if isinstance(built, TooLarge):
                    return None, ARBITER_OUTPUT_LIMIT
                if built.api_request != bundle.api_request:
                    bundle, quiet = built, True

    @staticmethod
    def refs(view, sources) -> list[str]:
        """Versions that name the scenes of the request: its rating and its edition limit are theirs."""
        out = []
        for source in dict.fromkeys(sources):
            if source == SERIES_START:
                out.append(view.peek_story(view.story.id).series_start_version_id)
                continue
            try:
                heads = view.peek_scene(source).heads
            except KeyError:
                continue
            out.append(heads.get('prose') or heads.get('memory'))
        return [ref for ref in out if ref]

    # --- tags and names

    def load_tags(self, keys) -> dict:
        """Tags of the current model and, when the author changed it to resume this run, of the one the run started with."""
        prompt, out = prompts.prompt_id(TAGS, self.language), {}
        for model in dict.fromkeys((self.checkpoint['tag_model'], self.settings(TAGS).provider.model)):
            out.update(rows.load_tags(self.repo, self.story_id, keys, model, prompt))
        return out

    def tag(self):
        checkpoint = self.checkpoint
        while checkpoint['tag_pending']:
            self.gate()
            view = self.repo.context_view(self.story_id)
            records = story_records(story_inputs(view))
            model, prompt = self.settings(TAGS).provider.model, prompts.prompt_id(TAGS, self.language)
            batch = [key for key in checkpoint['tag_pending'][0] if key in records]  # the rest is gone from the book
            known = self.load_tags(batch)
            batch = [key for key in batch if key not in known]
            if batch:
                by_id = {short_id(records[key]): key for key in batch}
                found = None
                bundle = self.build(TAGS, None, tagging.tag_user([
                    Record(id, records[key].text, '', '', slot_label(records[key].slot, records[key].owner, self.language))
                    for id, key in by_id.items()], self.language), self.refs(view, (records[key].source for key in batch)))
                if not isinstance(bundle, TooLarge):
                    try:
                        found = self.twice(TAGS, None, bundle, lambda raw: tagging.parse_tags(raw, list(by_id)))
                    except _TagsSpent:  # the rest stays untagged and its scenes partial
                        checkpoint['tag_pending'] = []
                        break
                if found:
                    rows.save_tags(self.repo, self.story_id, {by_id[id]: tag for id, tag in found[0].items()}, model, prompt)
                elif len(batch) > 1:
                    half = len(batch) // 2
                    checkpoint['tag_pending'][0:1] = [batch[:half], batch[half:]]
                    self.save()
                    continue
            checkpoint['tag_pending'].pop(0)
            self.save()
        checkpoint['phase'] = 'canon'
        self.save()

    def merge_names(self):
        checkpoint = self.checkpoint
        self.gate()
        view = self.repo.context_view(self.story_id)
        records = story_records(story_inputs(view))
        model, prompt = self.settings(CANON).provider.model, prompts.prompt_id(CANON, self.language)
        tags = tagging.with_owners(self.load_tags(records), owners(records.values()))
        names = sorted({name for tag in tags.values() for name in tag.entities})
        sha, old = _sha(names), rows.load_canon(self.repo, self.story_id)
        if names and (old is None or (old.names_sha, old.model, old.prompt_id) != (sha, model, prompt)):
            refs = self.refs(view, (records[key].source for key, tag in tags.items() if tag.entities))
            bundle = self.build(CANON, None, tagging.canon_user(names, self.language), refs)
            found = None if isinstance(bundle, TooLarge) else self.twice(CANON, None, bundle, lambda raw: tagging.parse_canon(raw, names))
            if found:
                rows.save_canon(self.repo, self.story_id, FactCanon(names_sha=sha, model=model, prompt_id=prompt, map=found[0]))
            else:
                checkpoint['canon_failed'] = True
        checkpoint['phase'] = 'arbiter'
        self.save()

    # --- one scene

    def skip(self, reason):
        self.checkpoint['skipped'].append([self.checkpoint['pending'].pop(0), reason])
        if self.checkpoint['phase'] not in ('tagging', 'canon'):
            self.checkpoint['phase'] = 'arbiter'
        self.checkpoint['scene'] = None
        self.save()

    def check_scene(self, scene_id):
        self.gate()
        view = self.repo.context_view(self.story_id)
        scene = _active_scene(view, scene_id)
        if scene is None:
            return self.skip(SCENE_GONE)
        if not has_input(view, scene):
            return self.skip(NOT_FOR_SCENE)
        item = scene_input(view, scene)
        reasons, fingerprint, found = list(item.reasons), _sha([]), {}
        if NO_MEMORY not in reasons:
            labels = _Labels(view, self.language, item)
            fingerprint, found = self.find(view, scene_id, item, labels, reasons)
            self.judge(view, scene_id, labels, found, reasons)
        self.save_scene(scene_id, item, fingerprint, found, reasons)

    def find(self, view, scene_id, item, labels, reasons) -> tuple[str, dict[str, FactFinding]]:
        """(fingerprint of the input, finding key -> finding); `reasons` gets why the check is not complete."""
        keys = [record.key for record in (*item.own, *item.past)]
        tags = tagging.with_owners(self.load_tags(keys), owners((*item.own, *item.past)))
        if any(key not in tags for key in keys):
            reasons.append(UNTAGGED)
        canon = rows.load_canon(self.repo, self.story_id)
        if self.checkpoint['canon_failed']:
            reasons.append(NAMES_NOT_MERGED)
        buckets = scene_buckets([r.key for r in item.own], [r.key for r in item.past], item.prior, tags, canon.map if canon else {})
        ready, too_large = self.requests(view, scene_id, buckets, labels, MAX_BOOK_FACTS)
        if len(ready) > MAX_REQUESTS:  # no more were built
            ready = ready[:MAX_REQUESTS]
            reasons.append(TOO_MANY_FACTS)
        if too_large:
            reasons.append(f'{ARBITER_TOO_LARGE}: {too_large}')
        fingerprint = self.input_fingerprint(ready, labels)
        old = rows.load_coverage(self.repo, self.story_id, scene_id).get(scene_id)
        if old is not None and not self.again and not NO_ARBITER_ANSWER & set(old.reasons) and old.input_fingerprint == fingerprint:
            return fingerprint, rows.load_findings(self.repo, self.story_id, old.finding_keys)
        pairs: dict[Pair, str] = {}
        for n, (request, bundle) in enumerate(ready):
            self.checkpoint.update(phase='arbiter', scene={'scene_id': scene_id, 'arbiter_left': len(ready) - n})
            answer, reason = self.arbitrate(scene_id, bundle, lambda raw: parse_pairs(raw, request))
            if answer is None:
                if reason not in reasons:
                    reasons.append(reason)
                continue
            for pair in answer[0]:
                pairs.setdefault(pair, answer[1])
        found: dict[str, FactFinding] = {}
        for pair in dedupe_pairs(drop_transitions(list(pairs), item.prior)):
            finding = labels.finding(self.story_id, scene_id, pair, self.run_id, pairs[pair])
            key = rows.finding_key(scene_id, finding.own, finding.source, finding.book)
            if key not in found or finding.confidence > found[key].confidence:
                found[key] = finding
        return fingerprint, found

    def requests(self, view, scene_id, buckets, labels, limit, built=0):
        """([(request, its bundle)], why some request cannot be sent or None). A request over a limit is split by its facts of
        the book, down to one of them."""
        ready, problem = [], None
        for request in arbiter_requests(buckets, labels.records, self.language, limit):
            if len(ready) + built > MAX_REQUESTS:
                break
            self.gate()
            sources = [scene_id, *(labels.past[key].source for key in request.b.values())]
            bundle = self.build(ARBITER, scene_id, request.user, self.refs(view, sources))
            if not isinstance(bundle, TooLarge):
                ready.append((request, bundle))
            elif len(request.b) == 1:
                problem = bundle.reason
            else:
                more, why = self.requests(view, scene_id, request.buckets, labels, max(1, len(request.b) // 2), built + len(ready))
                ready, problem = ready + more, why or problem
        return ready, problem

    def input_fingerprint(self, ready, labels) -> str:
        """The requests and, since a finding carries them, the quotes and sources of the facts they show."""
        settings = self.settings(ARBITER)
        facts = sorted({(key, r.source, r.quote) for request, _ in ready for key, r in
                        [*((k, labels.own[k]) for k in request.s.values()), *((k, labels.past[k]) for k in request.b.values())]})
        return _sha([[request.user for request, _ in ready], facts, settings.provider.provider, settings.provider.model,
                     pass_effort(settings), prompts.prompt_id(ARBITER, self.language)])

    def judge(self, view, scene_id, labels, found, reasons):
        """Decisions for the findings the author would see below the threshold without a valid one."""
        saved, threshold = rows.load_findings(self.repo, self.story_id, found), view.peek_story(self.story_id).fact_threshold
        ask: dict[tuple[str, str], str] = {}
        items = []
        for key, finding in found.items():
            old = saved.get(key)
            if old is not None:
                finding = found[key] = finding.model_copy(update={'judge': finding.judge or old.judge, 'dismissed_at': old.dismissed_at})
            pair = labels.pair(finding)
            if pair is not None and not finding.dismissed_at and is_pending(view, finding, threshold, labels.slots(pair)):
                ask[pair.own, pair.book] = key
                items.append((pair, source_paragraph(view, finding.source, finding.book.quote)))
        if not items:
            return
        prose = prose_text(view, scene_id)
        request = judge_request(labels.scene(scene_id), prose, items, labels.records, self.language)
        bundle = self.build(JUDGE, scene_id, request.user, self.refs(view, [scene_id, *(found[key].source for key in ask.values())]))
        if isinstance(bundle, TooLarge):
            reasons.append(f'{JUDGE_TOO_LARGE}: {bundle.reason}')
            return
        self.checkpoint.update(phase='judge', scene={'scene_id': scene_id, 'arbiter_left': 0})
        decided: dict[int, tuple[str, str]] = {}
        for _ in range(2):
            answer, _id = self.ask(JUDGE, scene_id, bundle)
            if answer is not None:
                decided = {**parse_decisions(answer, len(request.keys)), **decided}
            if len(decided) == len(request.keys):
                break
        for n, (decision, reason) in decided.items():
            key = ask[request.keys[n - 1]]
            finding = found[key]
            found[key] = finding.model_copy(update={'judge': FindingJudge(
                decision=decision, reason=reason, model=bundle.settings.provider.model, prompt_id=prompts.prompt_id(JUDGE, self.language),
                scene_prose_sha=judged_sha(prose, labels.slots(labels.pair(finding))), at=now(),
                source_paragraph_sha=text_sha(source_paragraph(view, finding.source, finding.book.quote)))})

    def save_scene(self, scene_id, item, fingerprint, found, reasons):
        checkpoint, sha = self.checkpoint, records_sha(item)
        settings = {stage: self.settings(stage) for stage in FACT_CHECK_STAGES}
        result = FactCoverage(
            story_id=self.story_id, scene_id=scene_id, input_fingerprint=fingerprint, records_sha=sha, finding_keys=list(found),
            models={stage: s.provider.model for stage, s in settings.items()},
            prompts={stage: prompts.prompt_id(stage, self.language) for stage in FACT_CHECK_STAGES},
            scenes_without_facts=item.scenes_without_facts, state='partial' if reasons else 'complete', reasons=reasons,
            run_id=self.run_id, at=now())

        def still(view):
            current = scene_input(view, view.peek_scene(scene_id))
            return current is not None and records_sha(current) == sha
        if not rows.publish_scene(self.repo, result, found, still):
            return self.skip(MATERIAL_CHANGED)
        checkpoint['pending'].pop(0)
        checkpoint['checked'] += 1
        checkpoint['partial_scenes'] += bool(reasons)
        checkpoint['found'] += len(scene_state(self.repo, self.repo.context_view(self.story_id), scene_id)['findings'])
        checkpoint.update(phase='arbiter', scene=None)
        self.save()

    def go(self):
        try:
            view = self.repo.context_view(self.story_id)
            # With nothing left to check there is no labelling and no merging; a scene restored before its turn needs them.
            if any(_active_scene(view, scene_id) for scene_id in self.checkpoint['pending']):
                if self.checkpoint['phase'] == 'tagging':
                    self.tag()
                if self.checkpoint['phase'] == 'canon':
                    self.merge_names()
            while self.checkpoint['pending']:
                self.check_scene(self.checkpoint['pending'][0])
            self.end('completed', partial=False)
        except _BoundSpent:  # no resume would stay within the bound
            try:
                self.end('completed', partial=True, exhausted=True)
            except _Ended:
                return
        except _Ended:
            return


def _active_scene(view, scene_id):
    try:
        scene = view.peek_scene(scene_id)
    except KeyError:
        return None
    return None if scene.trashed_at else scene


class _Labels:
    """The facts of a scene as its requests name them."""

    def __init__(self, view, language, item):
        self.words = ORIGIN[language]
        self.order = {scene.id: n for n, scene in enumerate(view.peek_scenes(view.story.id), 1)}
        self.own, self.past = {r.key: r for r in item.own}, {r.key: r for r in item.past}
        self.records = {key: Record(key, r.text, r.quote, self.scene(r.source), slot_label(r.slot, r.owner, language))
                        for key, r in {**self.past, **self.own}.items()}

    def scene(self, source) -> str:
        return self.words[1] if source == SERIES_START else self.words[0].format(self.order.get(source, '?'))

    def finding(self, story_id, scene_id, pair, run_id, attempt_id) -> FactFinding:
        own, book = self.own[pair.own], self.past[pair.book]
        return FactFinding(story_id=story_id, scene_id=scene_id, own=FactSide(claim_id=own.claim_id, text=own.text, quote=own.quote),
                           source=book.source, book=FactSide(claim_id=book.claim_id, text=book.text, quote=book.quote),
                           confidence=pair.confidence, explanation=pair.explanation, dismissed_at=None, judge=None, run_id=run_id, attempt_id=attempt_id)

    def pair(self, finding) -> Pair | None:
        own, book = find_fact(self.own.values(), finding.own), find_fact(self.past.values(), finding.book, finding.source)
        return None if own is None or book is None else Pair(own.key, book.key, finding.explanation, finding.confidence)

    def slots(self, pair) -> tuple[str | None, str | None]:
        return self.own[pair.own].slot, self.past[pair.book].slot


def execute(coordinator, run_id: str) -> None:
    with coordinator.condition:
        run = coordinator.get_run(run_id)
        fresh = (run.checkpoint or {}).get('phase') not in ACTIVE_PHASES
    if fresh:
        started = _start(coordinator.repo, run)
        with coordinator.condition:
            run = coordinator.get_run(run_id)
            if isinstance(started, str):
                return _finish(coordinator, run, 'failed', started)
            run.checkpoint = started
            coordinator._save(run)
    else:  # the author may have changed a model to resume: a call without a settled price counts as the dearer of the two
        found = executors(coordinator.repo, run.story_id)
        if reason := no_role(found):
            with coordinator.condition:
                return _finish(coordinator, coordinator.get_run(run_id), 'failed', reason)
        prices, _ = stage_prices(coordinator.repo, found)
        old = run.checkpoint['per_call_nanos']
        run.checkpoint['per_call_nanos'] = {stage: max((p for p in (old[stage], prices[stage]) if p is not None), default=None) for stage in old}
    _Check(coordinator, run).go()
