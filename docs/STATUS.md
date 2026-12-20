# Стан перевірки проєкту

**ПЕРЕВІРКА ПРОЙШЛА** — свідчення конкретного запуску, не поточного довільного стану.

- Початок (UTC): 2026-12-20T00:23:11.838218+00:00
- Завершення (UTC): 2026-12-20T00:32:27.085914+00:00
- Базовий commit: `dae65c200d041239205682ec2ed3ac0029ee9f11`
- Незакомічені зміни під час перевірки: `false`
- SHA-256 вихідного знімка: `b89758680cd2a4e77071499739d9763c579bb67701e42d9b9ba854f626bfd2dc`
- Зміна знімка під час прогону: `false`
- Exit code: `0`
- Фактичні testcase результати JUnit: passed: 8176 · failed: 0 · errors: 0 · skipped: 4
- Тривалість: 555.25 с

Точні argv по одному на рядок, у порядку запуску (JSON, не shell-команди):

```json
["C:\\Projects\\text-generator\\.venv\\Scripts\\python.exe", "-m", "pytest", "-q", "-n", "auto", "-m", "not serial", "--junitxml=C:\\Projects\\text-generator\\.claude\\worktrees\\event-wait-flake\\artifacts\\verification-cbripwtl\\junit-parallel.xml"]
["C:\\Projects\\text-generator\\.venv\\Scripts\\python.exe", "-m", "pytest", "-q", "-m", "serial", "--junitxml=C:\\Projects\\text-generator\\.claude\\worktrees\\event-wait-flake\\artifacts\\verification-cbripwtl\\junit-serial.xml"]
```

Результат стосується лише наведеної команди й вихідного знімка. Якщо в argv зазначено окремі файли або фільтри, це часткова перевірка. Збір (collection) не є виконанням; skipped не зараховано до passed. Відсутній або непридатний XML позначається непідтвердженим. Після зміни вихідних файлів звіт історичний. Власний STATUS і artifacts виключено зі знімка; початкова ревізія може мати dirty=true, оскільки звіт створюється до коміту.

Цей прогін не є доказом літературної якості, реальної поведінки моделей або виконання ручних процедур. Коди виходу та лічильники не замінюють аналізу тестів.

Архітектура: [SPEC.MD](../SPEC.MD). Способи перевірки: [інструкція та матриця](verification/README.md). Мотиви рішень: [ADR](adr/README.md). Подальша робота: [беклог](superpowers/plans/2026-10-20-remediation-backlog.md).
