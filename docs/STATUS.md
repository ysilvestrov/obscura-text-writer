# Стан перевірки проєкту

**ПЕРЕВІРКА НЕ ПРОЙШЛА** — свідчення конкретного запуску, не поточного довільного стану.

- Початок (UTC): 2026-12-18T20:57:20.988970+00:00
- Завершення (UTC): 2026-12-18T21:03:03.352847+00:00
- Базовий commit: `894c3683836990a67084235ac8aa1c57cd5d93a7`
- Незакомічені зміни під час перевірки: `true`
- SHA-256 вихідного знімка: `7c25435c8585b9bf5459e457aa6c4f230a18fe7c297a3c17b706204717d71d57`
- Зміна знімка під час прогону: `false`
- Exit code: `1`
- Фактичні testcase результати JUnit: passed: 7817 · failed: 1 · errors: 0 · skipped: 4
- Тривалість: 342.36 с

Точні argv по одному на рядок, у порядку запуску (JSON, не shell-команди):

```json
["C:\\Projects\\text-generator\\.venv\\Scripts\\python.exe", "-m", "pytest", "-q", "-n", "auto", "-m", "not serial", "--junitxml=C:\\Projects\\text-generator\\.claude\\worktrees\\jolly-mestorf-c95f02\\artifacts\\verification-uvlymjlj\\junit-parallel.xml"]
["C:\\Projects\\text-generator\\.venv\\Scripts\\python.exe", "-m", "pytest", "-q", "-m", "serial", "--junitxml=C:\\Projects\\text-generator\\.claude\\worktrees\\jolly-mestorf-c95f02\\artifacts\\verification-uvlymjlj\\junit-serial.xml"]
```

Результат стосується лише наведеної команди й вихідного знімка. Якщо в argv зазначено окремі файли або фільтри, це часткова перевірка. Збір (collection) не є виконанням; skipped не зараховано до passed. Відсутній або непридатний XML позначається непідтвердженим. Після зміни вихідних файлів звіт історичний. Власний STATUS і artifacts виключено зі знімка; початкова ревізія може мати dirty=true, оскільки звіт створюється до коміту.

Цей прогін не є доказом літературної якості, реальної поведінки моделей або виконання ручних процедур. Коди виходу та лічильники не замінюють аналізу тестів.

Архітектура: [SPEC.MD](../SPEC.MD). Способи перевірки: [інструкція та матриця](verification/README.md). Мотиви рішень: [ADR](adr/README.md). Подальша робота: [беклог](superpowers/plans/2026-10-20-remediation-backlog.md).
