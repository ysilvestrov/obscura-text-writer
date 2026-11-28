"""MEMORY-LOCATIONS API (#67): location cards of a story, merge, split, dismissed suggestions, the author's description
removing a model's place from a scene (R-51), glued place names and LOCATION-DETAILS marks of memory records as place
details (mode, hidden at a place, move to the description)."""
from typing import Literal

from fastapi import APIRouter, Request
from pydantic import Field

from ..domain import DomainModel
from ..locations import DESCRIPTION_LIMIT
from ..storage import locations as store

router = APIRouter()
ID = dict(min_length=1, max_length=64)


class Change(DomainModel):
    expected_revision: int


class Merge(Change):
    into: str = Field(**ID)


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
    description: str = Field(max_length=DESCRIPTION_LIMIT)


def change(request, story_id, body, action):
    return store.change_locations(request.app.state.repo, story_id, body.expected_revision, action)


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
    return change(request, story_id, body, lambda db: store.merge_location(db, story_id, location_id, body.into))


@router.post('/api/stories/{story_id}/locations/{location_id}/split')
def split(story_id: str, location_id: str, body: Change, request: Request):
    return change(request, story_id, body, lambda db: store.split_location(db, story_id, location_id))


@router.post('/api/stories/{story_id}/locations/{location_id}/remove-from-scene')
def remove_from_scene(story_id: str, location_id: str, body: SceneChange, request: Request):
    repo = request.app.state.repo
    return change(request, story_id, body, lambda db: store.remove_scene_place(repo, db, story_id, location_id, body.scene_id))


@router.put('/api/stories/{story_id}/locations/{location_id}')
def describe(story_id: str, location_id: str, body: Description, request: Request):
    return change(request, story_id, body, lambda db: store.set_description(db, story_id, location_id, body.description))


class DetailMode(Change):
    mode: Literal['auto', 'shown', 'hidden']


class DetailHidden(Change):
    hidden: bool


class DetailMove(Change):
    text: str | None = Field(None, max_length=DESCRIPTION_LIMIT)


def mark_response(story, claim_id):
    mark = story.location_detail_marks.get(claim_id)
    return {'story_revision': story.revision, 'claim_id': claim_id, 'mark': mark.model_dump() if mark else None}


@router.put('/api/stories/{story_id}/location-details/{claim_id}')
def put_detail_mode(story_id: str, claim_id: str, body: DetailMode, request: Request):
    story = request.app.state.repo.set_location_detail_mark(story_id, claim_id, body.mode, body.expected_revision)
    return mark_response(story, claim_id)


@router.put('/api/stories/{story_id}/locations/{location_id}/details/{claim_id}')
def put_detail_hidden(story_id: str, location_id: str, claim_id: str, body: DetailHidden, request: Request):
    story = request.app.state.repo.set_location_detail_mark(story_id, claim_id, None, body.expected_revision,
                                                            location_id=location_id, hidden=body.hidden)
    return mark_response(story, claim_id)


@router.post('/api/stories/{story_id}/locations/{location_id}/details/{claim_id}/to-description')
def detail_to_description(story_id: str, location_id: str, claim_id: str, body: DetailMove, request: Request):
    return request.app.state.repo.move_location_detail(story_id, location_id, claim_id, body.text, body.expected_revision)
