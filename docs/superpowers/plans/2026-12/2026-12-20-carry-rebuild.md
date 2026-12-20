# Перебудова пам'яті від сцени зупинки переносу — план

**Спека:** `docs/superpowers/specs/2026-12/2026-12-20-carry-rebuild-design.md` (затверджено 2026-12-20).

**Виконання:** одна мала задача, inline (`detent-pr-slicing`: код повністю в плані, два файли плюс тести, без нового рішення).

## Global Constraints

- Змінюється лише перевірка перед запуском для `rebuild_memory`; інші режими, ранній вихід `rewrite`/`edit_loop`, `require_not_carrying` і рішення зв'язків — без змін.
- Тексти відмов ті самі (`CARRY_BLOCKED`, `CARRY_PENDING` через `carry_refusal`).

## Review Focus

1. Ціль, що `pending` без блокера (перенос ще йде), відмовляє і в перебудові.
2. Пізніша ціль, що чекає на сцену поза запуском, відмовляє весь перегляд.
3. Перебудова від сцени після сцени зупинки відмовляє.

## Задача 1: правило допуску перебудови

**Файли:** `src/storygen/memory/carry.py`, `src/storygen/generation/readiness.py`, `tests/memory/test_memory_carry.py`, `docs/spec-sections/VALID-MEMORY.md`.

- [ ] Тести в `tests/memory/test_memory_carry.py` на `failed_book(tmp_path, 4)` + `run_carries`, роль «Пам'ять» `local_role()` і `Gateway` з `tests/generation/test_place_setting_run.py`:
  - `test_rebuild_from_the_failed_scene_is_ready_and_carries_to_the_end`: перегляд `rebuild_memory` від `scenes[1]` → `(ready, reason) == (True, None)`; запуск `completed`, `gateway.calls == [('memory', s.id) for s in scenes[1:]]`; після `run_carries` стани `scenes[1:]` — `['current'] * 3`.
  - параметризований `test_rebuild_is_refused_when_a_target_waits_outside_the_run`: (а) `stage`/`memory` від `scenes[3]`; (б) `rebuild_memory` від `scenes[2]`; (в) `remaining` від `scenes[1]` → `ready is False` і причина `== CARRY_BLOCKED.replace('{p0}', scenes[1].title)`.
  - параметризований `test_rebuild_from_an_earlier_scene_or_up_to_the_stop_is_ready`: `rebuild_memory` від `scenes[0]`; від `scenes[1]` з `memory_until_scene_id=scenes[1].id` → `(True, None)`.
  - `test_rebuild_waits_for_a_running_carry`: `new_memory(repo, scenes[0])` у `book(tmp_path, 3)` без `run_carries` → перегляд від `scenes[0]` відмовляє з `CARRY_PENDING`.
- [ ] Запустити — нові тести «дозволено» падають з `CARRY_BLOCKED`.
- [ ] `memory/carry.py`:

```python
def carry_waits_outside(view, target_ids: list[str]) -> str | None:
    """MEMORY-CARRY (design 2026-12-20 carry-rebuild §2): the first target of a memory rebuild whose model stages wait
    for a scene the run does not rebuild before it; None when every wait is on an earlier target of the run."""
    for index, scene_id in enumerate(target_ids):
        if not carry_blocks(view, scene_id):
            continue
        blocker = carry_blocker(view, scene_id)
        scene = view.scenes.get(scene_id)
        if blocker is None and scene is not None:
            from .previous import previous_memory
            predecessor = _predecessor(previous_memory(view, scene, peek=True, require=False))
            blocker = carry_blocker(view, predecessor) if predecessor else None
        if blocker is None or blocker not in target_ids[:index]:
            return scene_id
    return None
```

- [ ] `generation/readiness.py`, перевірка `MEMORY-CARRY`: для `rebuild_memory` очікувана ціль — `carry_waits_outside(view, [t.id for t in targets if t is not None])`, для решти — як зараз.
- [ ] VALID-MEMORY, «Відмова «Пам'ять переноситься»»: речення-виняток для `rebuild_memory` (§2 спеки); тести з `req('VALID-MEMORY')`.
- [ ] Ворота, коміт.
