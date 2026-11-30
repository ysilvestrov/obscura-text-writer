# Task: is a story fact in the memory records?

Work only with the files in this folder. Do not open any other path on disk. Do not run network commands.

## Context

A program reads a novel scene by scene and keeps short "memory records" (one sentence each) about the story world. A later scene of the novel was changed on purpose so that it contradicts an earlier established fact. We check whether the memory records available before that later scene state the earlier fact, so that a reviewer could notice the contradiction.

## Files

`patches/<id>.json`, one per changed place:
- `fact_quote` — the sentence of the earlier scene that establishes the fact;
- `note` — what the later change contradicts; use it only to see which detail of `fact_quote` matters;
- `records` — memory records, each `{"id": "r001", "text": ...}`, in no particular order.

## How to judge

- The fact is **present** when at least one record states the detail the change contradicts (the relation, place, number, name or event of `fact_quote` named in `note`). A record that only mentions the same people or places without that detail does not state it. A paraphrase that keeps the detail does.
- List the ids of every record that states the detail. If the fact is not present, give an empty list.

## What to return

Return only one JSON object, no prose around it, with one judgement per file in `patches/`:

```
{"judgements": [{"patch": "d01", "present": true, "records": ["r017", "r042"]}, {"patch": "d05", "present": false, "records": []}]}
```
