"""MEMORY-FACTS fsck: versions of the stable-facts layer, its heads and the author's removed records."""


def check_memory_facts(report, root, stories, scenes, versions):
    from ..memory.facts_models import MemoryFacts
    from .integrity import contained_path

    def read(ref):
        return contained_path(root, ref.relative_path).read_text(encoding='utf-8')

    for ref in versions.values():
        if ref.kind != 'memory_facts':
            continue
        try:
            facts = MemoryFacts.model_validate_json(read(ref))
            prose = versions.get(facts.prose_version_id)
            if (not ref.scene_id or not prose or prose.kind not in {'edited', 'manual'} or prose.story_id != ref.story_id
                    or prose.scene_id != ref.scene_id):
                raise ValueError('The prose is not a version of this scene')
            text = read(prose)
            if any(quote not in text for event in facts.events for quote in [event.quote, *event.supporting_quotes]):
                raise ValueError('A quote is not in the prose')
        except (OSError, ValueError):
            report.add('invalid_memory_facts', ref.id, 'Invalid stable facts, their prose or a quote')
    for story in stories.values():
        for scene_id, version_id in story.memory_facts_heads.items():
            ref, scene = versions.get(version_id), scenes.get(scene_id)
            if (not ref or not scene or scene.story_id != story.id or ref.story_id != story.id or ref.scene_id != scene_id
                    or ref.kind != 'memory_facts' or not ref.complete):
                report.add('invalid_memory_facts_head', story.id, f'Stable facts head of scene {scene_id} is invalid')
        for item in story.memory_facts_removed:
            scene = scenes.get(item.scene_id)
            if not scene or scene.story_id != story.id:
                report.add('invalid_memory_facts_head', story.id, f'A removed stable fact names a foreign scene {item.scene_id}')
