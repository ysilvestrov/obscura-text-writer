<a id="budget-002"></a>
### Requirement: BUDGET-002 — Достовірне завершення обліку

Ledger SHALL відрізняти provider actual від priced_usage_estimate та
unresolved. Пріоритет — валідна reported cost; інакше повна фінальна usage
і snapshot тарифу; інакше весь reserve лишається counted. Перезапуск,
скасування й новий attempt ID не звільняють невизначений попередній виклик.
Manual reconcile потребує суми, джерела та власного scope й не дозволений
для активного workflow. Реальний overrun зберігається, а не обрізається.

<a id="budget-002-s01"></a>
#### Scenario: BUDGET-002-S01 — Usage без підтвердженої вартості
- GIVEN завершена відповідь має обидва невід’ємні цілі token counts
- WHEN reported cost відсутня
- THEN reserve зменшується до розрахунку за зафіксованим тарифом;
  UI позначає його розрахунком, actual лишається null.

<a id="budget-002-s02"></a>
#### Scenario: BUDGET-002-S02 — Збій після POST
- GIVEN завершення або вартість невідомі
- WHEN виконується recovery або авторський retry
- THEN counted reserve збережений; наступний виклик потребує окремого резерву.



### Захист активного виклику та фінальна usage

Runtime утримує неблокувальний OS lease `billing-locks/<hash(call_id)>/worker.lock`
від резервування до завершення обліку. Ручна звірка SHALL захопити той самий
lease; для активного виклику вона відхиляється. Crash звільняє OS lock, але
не грошовий резерв. Standalone evaluation/calibration і budget CLI утримують
кореневий AppInstanceLock, сумісний із R-02 backup; dry-run його не потребує.
Local/Codex standalone без явного scope обліковуються у `cli:evaluator`.
Scope нових записів перевіряється до запису: `story:<id>` або `cli:<name>`;
для story scope потрібен чинний твір.

Невалідний usage container нормалізується до порожнього telemetry без втрати
тексту чи refusal. Лічильники stream SHALL братися з одного останнього usage
snapshot; поля з різних chunks не складаються в удавано повний фінальний usage.
Зберігаються лише дозволені числові лічильники/деталі та валідна cost.

<a id="budget-002-s03"></a>
#### Scenario: BUDGET-002-S03 — Ручна звірка під час активного standalone виклику
- GIVEN CLI вже відправив запит і тримає lease виклику
- WHEN інший клієнт намагається звірити його до нуля
- THEN операція відхиляється і доступний залишок не збільшується.

<a id="budget-002-s04"></a>
#### Scenario: BUDGET-002-S04 — Неповний останній usage
- GIVEN ранній chunk має обидва лічильники, а останній usage — лише один
- WHEN потік завершується без валідної reported cost
- THEN отриманий текст збережений, виклик unresolved, повний резерв лишається.

