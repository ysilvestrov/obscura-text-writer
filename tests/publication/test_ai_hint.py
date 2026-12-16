"""R16-META-S05: the AI involvement hint from the provenance of each scene's prose head."""
from datetime import datetime, timezone

import pytest

from storygen.domain import (AuthorLineage, ExternalOrigin, GhostRewriteStats, ManuscriptImportOrigin, StorageCorruption,
    VersionRef)
from storygen.publication.ai_hint import MAX_STEPS, aggregate, classify_chain, walk_chain

SHA_A = 'a' * 64
SHA_B = 'b' * 64


def ref(id, kind, sha=SHA_A, parent=None, **extra):
    return VersionRef(id=id, story_id='story', scene_id='scene', kind=kind, sha256=sha, relative_path=f'v/{id}.txt',
        author_lineage=parent, **extra)


def up(id):
    return AuthorLineage(parent_version_id=id)


GHOST = GhostRewriteStats(source_draft_id='d0', blocks=3, blocks_written=3, blocks_skipped=0, peeks=0, peek_ms=0,
    pastes_blocked=0, min_block_chars=200)
IMPORT = ManuscriptImportOrigin(file_name='book.docx', file_sha256='c' * 64,
    imported_at=datetime(2026, 12, 1, tzinfo=timezone.utc))


@pytest.mark.parametrize('chain,expected', [
    ([ref('m', 'manual')], 'manual'),
    ([ref('e', 'edited', source_run_id='run1')], 'generated'),
    ([ref('e', 'edited')], 'generated'),
    ([ref('d', 'draft', external_origin=ExternalOrigin(client='Claude', model=None))], 'generated'),
    ([ref('m', 'manual', sha=SHA_B, parent=up('d')),
      ref('d', 'draft', sha=SHA_A, external_origin=ExternalOrigin(client='Claude'))], 'assisted'),
    ([ref('m', 'manual', sha=SHA_A, parent=up('e')), ref('e', 'edited', sha=SHA_A, source_run_id='run1')], 'generated'),
    ([ref('g', 'draft', sha=SHA_A, parent=up('d'), ghost_rewrite=GHOST), ref('d', 'draft', sha=SHA_A, source_run_id='run1')],
     'assisted'),
    ([ref('m', 'manual', manuscript_import=IMPORT)], 'unknown'),
], ids=['manual', 'edited_run', 'edited_without_run', 'external_no_model', 'author_over_chat', 'model_kept_as_is', 'ghost', 'manuscript'])
def test_classify_chain(chain, expected):
    assert classify_chain(chain) == expected


def test_classify_chain_oldest_author_version_is_assisted():
    # The model text sits on top of an author's own version: not "generated" even when the head keeps it as is.
    chain = [ref('e', 'edited', sha=SHA_A, parent=up('m'), source_run_id='run1'), ref('m', 'manual', sha=SHA_B)]
    assert classify_chain(chain) == 'assisted'


def test_hint_aggregate():
    assert aggregate(['manual', 'manual']) == ('manual', 'all_manual')
    assert aggregate(['generated', 'manual']) == ('assisted', 'mixed')
    assert aggregate(['generated', 'unknown']) == ('unknown', 'imported_or_unknown')
    assert aggregate([]) == ('unknown', 'no_prose')
    assert aggregate(['generated', 'generated']) == ('generated', 'all_generated')
    assert aggregate(['assisted']) == ('assisted', 'mixed')


def lookup_from(versions):
    table = {v.id: v for v in versions}
    def lookup(id):
        return table[id]
    return lookup


def linear(steps):
    """A head with `steps` parent links: v0 → v1 → … → v{steps}."""
    return [ref(f'v{i}', 'manual', parent=up(f'v{i + 1}')) for i in range(steps)] + [ref(f'v{steps}', 'manual')]


def test_walk_chain_follows_parents_from_head():
    versions = linear(2)
    assert [v.id for v in walk_chain(versions[0], lookup_from(versions))] == ['v0', 'v1', 'v2']


def test_walk_chain_step_limit():
    assert MAX_STEPS == 50
    at_limit = linear(50)
    assert len(walk_chain(at_limit[0], lookup_from(at_limit))) == 51
    over_limit = linear(51)
    assert walk_chain(over_limit[0], lookup_from(over_limit)) is None


def test_walk_chain_cycle_is_unknown():
    versions = [ref('a', 'manual', parent=up('b')), ref('b', 'manual', parent=up('a'))]
    assert walk_chain(versions[0], lookup_from(versions)) is None


def test_walk_chain_missing_parent_is_unknown():
    head = ref('a', 'manual', parent=up('gone'))
    assert walk_chain(head, lookup_from([head])) is None


def test_walk_chain_unparsable_parent_is_unknown():
    head = ref('a', 'manual', parent=up('bad'))
    def lookup(id):
        return VersionRef.model_validate_json('{"id": 1}')
    assert walk_chain(head, lookup) is None


def test_walk_chain_corrupt_parent_is_unknown():
    head = ref('a', 'manual', parent=up('bad'))
    def lookup(id):
        raise StorageCorruption('broken payload')
    assert walk_chain(head, lookup) is None
