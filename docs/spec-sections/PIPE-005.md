<a id="pipe-005"></a>
### Requirement: PIPE-005 — Пауза і скасування

Пауза SHALL діяти на межі етапів. Скасування SHALL перевірятися між етапами й під час читання потоку; воно SHALL не трактувати частковий текст як завершену версію.

<a id="pipe-005-s01"></a>
#### Scenario: PIPE-005-S01 — Скасування потокової генерації
- GIVEN модель уже надсилає текст
- WHEN виконавець помічає запит скасування
- THEN частковий матеріал залишається діагностичним
- AND не стає поточною прозою.

Скасування SHALL не змінювати payload або журнал для completed/failed/cancelled та повторного cancellation_requested. Для queued результат — cancelled; running/pause_requested — cancellation_requested. Для paused/interrupted/needs_review/alternative результат — cancelled зі збереженням error, cursor, текстів і версій. Повторна пауза також не створює зайвих подій.

<a id="pipe-005-cancel-finished"></a>
#### Scenario: PIPE-005-CANCEL-FINISHED — Повторне скасування
- GIVEN запуск завершено, він невдалий або вже скасований
- WHEN надходить cancel
- THEN стан, діагностика, cursor та журнал подій не змінюються.

<a id="pipe-005-cancel-stopped"></a>
#### Scenario: PIPE-005-CANCEL-STOPPED — Скасування зупиненого запуску
- GIVEN запуск paused/interrupted/needs_review/alternative
- WHEN автор обирає cancel
- THEN запуск стає cancelled без видалення матеріалів.

