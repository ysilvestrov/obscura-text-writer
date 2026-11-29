# Task: judge memory records against expected facts

Work only with the files in this folder. Do not open any other path on disk. Do not run network commands.

## Context

A program reads a novel scene by scene and, after each scene, writes short "memory records" (one sentence each). We check whether the new records of a scene state given facts of the story world, and whether each new record is supported by the scene.

## Files

`scenes/<scene id>.json`, one per scene:
- `text` — the full scene;
- `characters` — the character names (with aliases) the program knows from the start; a record may call a person of the scene by one of these names when the scene clearly refers to that person, even if the scene itself uses only "the girl" or a pronoun;
- `memory` — records that already existed before this scene, each `{"id": "m001", "text": ...}`;
- `facts` — expected facts, each `{"key", "fact", "quote"}`: `quote` is the sentence of the scene that establishes the fact. Judge only the fact this quote establishes; if `fact` also speaks of later events, ignore that part;
- `reps` — independent repeats; each `{"rep", "records": [{"id": "r01", "text": ...}]}` lists the new records written after this scene in that repeat.

## How to judge

- A fact is **present** in a repeat when at least one new record of that repeat states it. A record states a fact only when it states the whole fact, including the relation it establishes (who is related to whom, which place is which, what number); a record that only names the same people or places does not state it.
- A fact is **already in memory** when a `memory` record already states it.
- A new record is **supported** when the scene text supports every claim it makes; a record with a claim the scene does not support (even a small detail) is not supported.
- A new record is a **duplicate** when it states the same thing as a `memory` record or as another new record of the same repeat; give that record's id.

## What to return

Return only one JSON object, no prose around it:

```
{
  "judgements": [
    {"scene": "<id>", "rep": 0,
     "facts": {"<key>": {"present": true, "records": ["r03"], "already_in_memory": false}},
     "records": {"r01": {"supported": true, "duplicate_of": null}, "r02": {"supported": false, "duplicate_of": "m004"}}},
    ...
  ],
  "notes": "short remarks, may be empty"
}
```

One judgement for every scene and every repeat; every fact key and every new record id of that repeat must appear. `records` under a fact lists every new record that states it (empty when not present).
