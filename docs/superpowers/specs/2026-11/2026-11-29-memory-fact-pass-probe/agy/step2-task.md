# Task: expected facts for control scenes of a memory probe

Work only with the files in this folder. Do not open any other path on disk. Do not run network commands.

## Context

A program reads a novel scene by scene and, after each scene, writes short "memory records". We test whether new records state stable incidental facts of the story world that the scene establishes in passing: relations between characters, names of places or institutions, where someone lives or comes from, ages and biography, lasting physical traits.

Records are checked automatically with a keyword rule: a list of groups, each a list of alternative words or short phrases; the rule matches a record when every group has at least one alternative as a case-insensitive substring of the record text. Rules must be specific enough not to match unrelated records and loose enough to match natural paraphrases; prefer stems ("twin" matches "twins").

## Files

For each chosen scene `<id>`:
- `scenes/<id>.txt` — the full scene text;
- `memory/<id>.txt` — the text of every memory record that already exists before this scene, one per line.

## What to return

Return only one JSON object, no prose around it:

```
{
  "facts": [
    {"scene": "<id>", "fact": "one-sentence statement", "quote": "verbatim sentence or clause from the scene", "rule": [["word", "alternative"], ["word2"]]},
    ...
  ],
  "notes": "short remarks, may be empty"
}
```

For each scene give 3 to 5 facts that are stable (still true later in the story), stated in passing rather than being the main event, supported by a verbatim quote from the scene, and **not already stated** in `memory/<id>.txt`. Each rule should match a record stating that fact.
