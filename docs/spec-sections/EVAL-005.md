<a id="eval-005"></a>
### Requirement: EVAL-005 — Відмова і фактична причина помилки

Оцінювач SHALL розрізняти refused, error, incomplete та літературні passed/failed. Явна API/структурована/розпізнана текстова відмова SHALL не створювати балів або preliminary_verdict. Технічна помилка SHALL показувати відому причину, HTTP status, provider code/type/request ID та безпечне пояснення, якщо вони надані. Ключі, Authorization, raw stderr/HTTP body і відлуння запиту не публікуються як діагностика. Невідома причина прямо позначається невідомою.

<a id="eval-005-cause"></a>
#### Scenario: EVAL-005-CAUSE — Помилка квоти
- GIVEN провайдер явно повідомляє insufficient_quota
- WHEN runner формує результат
- THEN status=error з причиною квоти й доступними кодами, а не refused або літературним failed.

<a id="eval-005-refusal"></a>
#### Scenario: EVAL-005-REFUSAL — Явна відмова
- GIVEN модель явно відмовила через контент або без пояснення
- WHEN формується outcome
- THEN status=refused, без літературних балів; сирий результат і usage зберігаються за наявності.

