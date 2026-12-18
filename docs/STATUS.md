# Стан перевірки проєкту

**ПЕРЕВІРКА НЕ ПРОЙШЛА** — свідчення конкретного запуску, не поточного довільного стану.

- Початок (UTC): 2026-12-18T19:33:55.557117+00:00
- Завершення (UTC): 2026-12-18T19:40:57.718360+00:00
- Базовий commit: `ca737c84da72f1716879de1e4460006208cc7ad1`
- Незакомічені зміни під час перевірки: `false`
- SHA-256 вихідного знімка: `3520a0d4f97e0fd3113c538e0b3eda069ac0d314b0a45568fb5c76126949fec9`
- Зміна знімка під час прогону: `false`
- Exit code: `1`
- Фактичні testcase результати JUnit: passed: 7783 · failed: 1 · errors: 0 · skipped: 4
- Тривалість: 422.16 с

Точні argv по одному на рядок, у порядку запуску (JSON, не shell-команди):

```json
["C:\\Projects\\text-generator\\.claude\\worktrees\\scene-settings-keep\\.venv\\Scripts\\python.exe", "-m", "pytest", "-q", "-n", "auto", "-m", "not serial", "--junitxml=C:\\Projects\\text-generator\\.claude\\worktrees\\scene-settings-keep\\artifacts\\verification-vm7z4apb\\junit-parallel.xml"]
["C:\\Projects\\text-generator\\.claude\\worktrees\\scene-settings-keep\\.venv\\Scripts\\python.exe", "-m", "pytest", "-q", "-m", "serial", "--junitxml=C:\\Projects\\text-generator\\.claude\\worktrees\\scene-settings-keep\\artifacts\\verification-vm7z4apb\\junit-serial.xml"]
```

Результат стосується лише наведеної команди й вихідного знімка. Якщо в argv зазначено окремі файли або фільтри, це часткова перевірка. Збір (collection) не є виконанням; skipped не зараховано до passed. Відсутній або непридатний XML позначається непідтвердженим. Після зміни вихідних файлів звіт історичний. Власний STATUS і artifacts виключено зі знімка; початкова ревізія може мати dirty=true, оскільки звіт створюється до коміту.

Цей прогін не є доказом літературної якості, реальної поведінки моделей або виконання ручних процедур. Коди виходу та лічильники не замінюють аналізу тестів.

Архітектура: [SPEC.MD](../SPEC.MD). Способи перевірки: [інструкція та матриця](verification/README.md). Мотиви рішень: [ADR](adr/README.md). Подальша робота: [беклог](superpowers/plans/2026-10-20-remediation-backlog.md).
