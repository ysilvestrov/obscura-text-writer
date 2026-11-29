# Task: scoring rules and control scenes for a memory probe

Work only with the files in this folder. Do not open any other path on disk. Do not run network commands.

## Context

A program reads a novel scene by scene and, after each scene, writes short "memory records" (one sentence each, e.g. "Matthew went to Bright River to meet a boy from the asylum"). We test whether these records state stable incidental facts of the story world: relations between characters, names of places or institutions, where someone lives or comes from, ages and biography, lasting physical traits.

Records are checked automatically with a keyword rule. A rule is a list of groups; each group is a list of alternative words or short phrases. The rule matches a record when **every group** has **at least one** of its alternatives as a case-insensitive substring of the record text. Rules must be specific enough not to match unrelated records, and loose enough to match natural paraphrases (e.g. allow "sister" and "siblings" when the fact is that two people are brother and sister). Prefer word stems that survive inflection ("twin" matches "twins").

## Files

- `patches.json` — 9 items. Each has `id`, `scene` (scene id), `fact_quote` (the sentence of the scene that establishes a fact), `note` (what the fact is, as used later in the book), and `text` (the full scene).
- `candidates/<scene id>.txt` — the full text of other scenes of the same two books.

## What to return

Return only one JSON object, no prose around it:

```
{
  "patch_rules": {"d01": [["word", "alternative"], ["word2"]], ...},
  "control_scenes": ["anne1-0NN", ...],
  "notes": "short remarks, may be empty"
}
```

1. `patch_rules`: for each of the 9 items, one rule that matches a memory record stating the fact that `fact_quote` establishes (as described by `note`; ignore the part of `note` about the later contradiction, only the fact established in this scene matters).
2. `control_scenes`: choose 5 or 6 scenes from `candidates/` that each contain at least 3 stable incidental facts of the kind described above, stated in passing (not the main event of the scene). Spread them across both books (`anne1-…` and `anne2-…`) and across the scene list. Use only scene ids that exist in `candidates/`.
