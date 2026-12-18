# Стан перевірки проєкту

**ПЕРЕВІРКА НЕ ПРОЙШЛА** — свідчення конкретного запуску, не поточного довільного стану.

- Початок (UTC): 2026-12-18T20:46:57.730932+00:00
- Завершення (UTC): 2026-12-18T20:56:51.898723+00:00
- Базовий commit: `f5a3b1b937f72aa2c0a47e28e8bb05963b03a213`
- Незакомічені зміни під час перевірки: `false`
- SHA-256 вихідного знімка: `a040f89a57491ea77a883fb1bea703d0512702332e52f8da4f7b4854b61a49e5`
- Зміна знімка під час прогону: `false`
- Exit code: `1`
- Фактичні testcase результати JUnit: passed: 7840 · failed: 2 · errors: 0 · skipped: 4
- Тривалість: 594.17 с

Точні argv по одному на рядок, у порядку запуску (JSON, не shell-команди):

```json
["C:\\Projects\\text-generator\\.venv\\Scripts\\python.exe", "-m", "pytest", "-q", "-n", "auto", "-m", "not serial", "--junitxml=C:\\Projects\\text-generator\\.claude\\worktrees\\beautiful-albattani-aa844b\\artifacts\\verification-b0l_aieq\\junit-parallel.xml"]
["C:\\Projects\\text-generator\\.venv\\Scripts\\python.exe", "-m", "pytest", "-q", "-m", "serial", "--junitxml=C:\\Projects\\text-generator\\.claude\\worktrees\\beautiful-albattani-aa844b\\artifacts\\verification-b0l_aieq\\junit-serial.xml"]
```

Результат стосується лише наведеної команди й вихідного знімка. Якщо в argv зазначено окремі файли або фільтри, це часткова перевірка. Збір (collection) не є виконанням; skipped не зараховано до passed. Відсутній або непридатний XML позначається непідтвердженим. Після зміни вихідних файлів звіт історичний. Власний STATUS і artifacts виключено зі знімка; початкова ревізія може мати dirty=true, оскільки звіт створюється до коміту.

Цей прогін не є доказом літературної якості, реальної поведінки моделей або виконання ручних процедур. Коди виходу та лічильники не замінюють аналізу тестів.

Архітектура: [SPEC.MD](../SPEC.MD). Способи перевірки: [інструкція та матриця](verification/README.md). Мотиви рішень: [ADR](adr/README.md). Подальша робота: [беклог](superpowers/plans/2026-10-20-remediation-backlog.md).
