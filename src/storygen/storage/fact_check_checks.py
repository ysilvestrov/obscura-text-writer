"""FACT-CHECK fsck: key shape, model and ownership of every row."""
import re

from ..factcheck.models import FactCanon, FactCoverage, FactFinding, FactTagRow
from .fact_check import CANON, COVERAGE, FINDING, TAGS, finding_key, rows

SERIES = 'series_start'


def check_fact_rows(db, report, stories, scenes):
    def owns(story_id, scene_id):
        return story_id in stories and scene_id in scenes and scenes[scene_id].story_id == story_id

    def tags(story_id, record, payload):
        FactTagRow.model_validate_json(payload)
        return story_id in stories and re.fullmatch('[a-f0-9]{64}', record)

    def canon(story_id, rest, payload):
        FactCanon.model_validate_json(payload)
        return story_id in stories and not rest

    def finding(story_id, key, payload):
        item = FactFinding.model_validate_json(payload)
        return (item.story_id == story_id and owns(story_id, item.scene_id) and key == finding_key(item.scene_id, item.own, item.source, item.book)
                and (item.source == SERIES or owns(story_id, item.source)))

    def coverage(story_id, scene_id, payload):
        item = FactCoverage.model_validate_json(payload)
        return (item.story_id == story_id and item.scene_id == scene_id and owns(story_id, scene_id)
                and all(f'{FINDING}{story_id}:{key}' in findings for key in item.finding_keys))

    findings = {key for key, _ in rows(db, FINDING)}
    for prefix, check in ((TAGS, tags), (CANON, canon), (FINDING, finding), (COVERAGE, coverage)):
        for key, payload in rows(db, prefix):
            story_id, _, rest = key[len(prefix):].partition(':')
            try:
                if not check(story_id, rest, payload):
                    raise ValueError('Foreign row')
            except (ValueError, TypeError):
                report.add('invalid_fact_row', key, 'Invalid format or ownership of a fact check row')
