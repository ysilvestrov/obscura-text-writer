"""MEMORY-LOCATIONS API (#67): location cards of a story, merge, split, dismissed suggestions, the author's description
removing a model's place from a scene (R-51), glued place names and the setting entries of a card (LOCATION-ENTRIES)."""
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import Field

from ..domain import DomainModel
from ..locations import DESCRIPTION_LIMIT
from ..storage import location_contradictions as contradictions
from ..storage import locations as store

router = APIRouter()
ID = dict(min_length=1, max_length=64)


class Change(DomainModel):
    expected_revision: int


class Merge(Change):
    into: str = Field(**ID)
    nested: bool = False  # the places inside both with one name are merged too


class Dismiss(Change):
    a: str = Field(**ID)
    b: str = Field(**ID)


class SceneChange(Change):
    scene_id: str = Field(**ID)


class Glue(Change):
    phrase: str = Field(min_length=1, max_length=400)  # the exact 3–200 after collapsing spaces is the store's check


class Unglue(Change):
    key: str = Field(min_length=1, max_length=400)


class Description(Change):
    description: str


class EntryBody(Change):
    # Plain strings: an unknown aspect or a long text is the store's 400 with the catalog text, not a 422.
    aspect: str = Field(max_length=64)
    text: str
    availability: Literal['timeless','from_scene']
    available_from_scene_id: str | None = Field(default=None, max_length=64)


class Resolve(Change):
    action: Literal['keep','replace','both','from_scene']
    text: str | None = None  # of `both`: the text the author joined from the two


class Contradict(Change):
    entry_ids: list[str] = Field(min_length=2, max_length=2)


class Decide(Change):
    action: Literal['choose','merge','since','both','open']
    entry_id: str | None = Field(default=None, max_length=64)  # of `choose`: the one of the two that is true
    text: str | None = None  # of `merge`


class Settle(Change):
    text: str


def change(request, story_id, body, action):
    return store.change_locations(request.app.state.repo, story_id, body.expected_revision, action)


class SettingPreview(DomainModel):
    scene_id: str | None = None


def entry_change(request, story_id, body, action):
    """An entry refusal raised inside the transaction rolls it back and answers with the catalog text as it is."""
    try:
        return change(request, story_id, body, action)
    except store.EntryRefused as refused:
        raise HTTPException(refused.status, str(refused)) from None


@router.get('/api/stories/{story_id}/locations')
def list_locations(story_id: str, request: Request):
    return store.locations_view(request.app.state.repo, story_id)


@router.post('/api/stories/{story_id}/locations/dismiss')
def dismiss(story_id: str, body: Dismiss, request: Request):
    def action(db):
        cards = store.load_locations(db, story_id)
        if body.a not in cards or body.b not in cards or body.a == body.b:
            raise ValueError('Невідома локація')
        store.dismiss_pair(db, story_id, body.a, body.b)
    return change(request, story_id, body, action)


@router.post('/api/stories/{story_id}/locations/glue')
def glue(story_id: str, body: Glue, request: Request):
    repo = request.app.state.repo
    return change(request, story_id, body, lambda db: store.glue_location(repo, db, story_id, body.phrase))


@router.post('/api/stories/{story_id}/locations/unglue')
def unglue(story_id: str, body: Unglue, request: Request):
    repo = request.app.state.repo
    return change(request, story_id, body, lambda db: store.unglue_location(repo, db, story_id, body.key))


@router.post('/api/stories/{story_id}/locations/{location_id}/merge')
def merge(story_id: str, location_id: str, body: Merge, request: Request):
    return change(request, story_id, body, lambda db: store.merge_location(db, story_id, location_id, body.into, body.nested))


@router.post('/api/stories/{story_id}/locations/{location_id}/split')
def split(story_id: str, location_id: str, body: Change, request: Request):
    return change(request, story_id, body, lambda db: store.split_location(db, story_id, location_id))


@router.post('/api/stories/{story_id}/locations/{location_id}/remove-from-scene')
def remove_from_scene(story_id: str, location_id: str, body: SceneChange, request: Request):
    repo = request.app.state.repo
    return change(request, story_id, body, lambda db: store.remove_scene_place(repo, db, story_id, location_id, body.scene_id))


@router.put('/api/stories/{story_id}/locations/{location_id}')
def describe(story_id: str, location_id: str, body: Description, request: Request):
    raise HTTPException(400, 'Опис локації замінено відомостями')


@router.post('/api/stories/{story_id}/locations/{location_id}/entries')
def add_entry(story_id: str, location_id: str, body: EntryBody, request: Request):
    return entry_change(request, story_id, body, lambda db: store.add_entry(
        db, story_id, location_id, body.aspect, body.text, body.availability, body.available_from_scene_id))


@router.put('/api/stories/{story_id}/locations/{location_id}/entries/{entry_id}')
def edit_entry(story_id: str, location_id: str, entry_id: str, body: EntryBody, request: Request):
    return entry_change(request, story_id, body, lambda db: store.edit_entry(
        db, story_id, location_id, entry_id, body.aspect, body.text, body.availability, body.available_from_scene_id))


@router.delete('/api/stories/{story_id}/locations/{location_id}/entries/{entry_id}')
def delete_entry(story_id: str, location_id: str, entry_id: str, body: Change, request: Request):
    return entry_change(request, story_id, body, lambda db: store.delete_entry(db, story_id, location_id, entry_id))


@router.post('/api/stories/{story_id}/locations/{location_id}/conflicts/{conflict_id}/resolve')
def resolve_conflict(story_id: str, location_id: str, conflict_id: str, body: Resolve, request: Request):
    return entry_change(request, story_id, body, lambda db: store.resolve_conflict(
        request.app.state.repo, db, story_id, location_id, conflict_id, body.action, body.text))


@router.post('/api/stories/{story_id}/locations/{location_id}/contradictions')
def mark_contradiction(story_id: str, location_id: str, body: Contradict, request: Request):
    return entry_change(request, story_id, body, lambda db: contradictions.mark(db, story_id, location_id, body.entry_ids))


@router.post('/api/stories/{story_id}/locations/{location_id}/contradictions/{record_id}/resolve')
def decide_contradiction(story_id: str, location_id: str, record_id: str, body: Decide, request: Request):
    return entry_change(request, story_id, body, lambda db: contradictions.decide(
        db, story_id, location_id, record_id, body.action, body.entry_id, body.text))


@router.post('/api/stories/{story_id}/locations/{location_id}/disagreements/{aspect}/settle')
def settle_disagreement(story_id: str, location_id: str, aspect: str, body: Settle, request: Request):
    return entry_change(request, story_id, body, lambda db: store.settle_disagreement(db, story_id, location_id, aspect, body.text))


@router.post('/api/stories/{story_id}/place-setting/preview')
def preview_place_setting(story_id: str, request: Request, body: SettingPreview | None = None):
    """LOCATION-ENTRIES (design §4.1): the scenes waiting for their setting, the calls, the cost and the plan fingerprint
    of the separate `place_setting` run, of one scene when the body names it; read-only."""
    from ..generation.setting_plan import readiness
    from ..billing.stale_refresh import refresh_for_request
    refresh_for_request(request, story_id)
    from ..run_models import RunRequest
    return readiness(request.app.state.repo, RunRequest(story_id=story_id, mode='place_setting',
                                                               scene_id=body.scene_id if body is not None else None))


@router.post('/api/stories/{story_id}/place-compare/preview')
def preview_place_compare(story_id: str, request: Request, body: SettingPreview | None = None):
    """LOCATION-ENTRIES-S16: the same preview of the separate `place_compare` run: the scenes with texts waiting for the
    comparison; read-only."""
    from ..generation.setting_plan import compare_readiness
    from ..billing.stale_refresh import refresh_for_request
    refresh_for_request(request, story_id)
    from ..run_models import RunRequest
    return compare_readiness(request.app.state.repo, RunRequest(story_id=story_id, mode='place_compare',
                                                                scene_id=body.scene_id if body is not None else None))
