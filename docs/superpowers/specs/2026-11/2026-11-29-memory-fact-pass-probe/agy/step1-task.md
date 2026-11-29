# Task: choose control scenes for a memory probe

Work only with the files in this folder. Do not open any other path on disk. Do not run network commands.

## Context

A program reads a novel scene by scene and, after each scene, writes short "memory records" (one sentence each). We test whether these records state stable incidental facts of the story world: relations between characters, names of places or institutions, where someone lives or comes from, ages and biography, lasting physical traits.

## Files

- `candidates/<scene id>.txt` — the full text of scenes of two books.

## What to return

Return only one JSON object, no prose around it:

```
{
  "control_scenes": ["anne1-0NN", ...],
  "notes": "short remarks, may be empty"
}
```

`control_scenes`: choose 6 scenes from `candidates/` that each contain at least 3 stable incidental facts of the kind described above, stated in passing (not the main event of the scene). Spread them across both books (`anne1-…` and `anne2-…`) and across the scene list. Use only scene ids that exist in `candidates/`.
