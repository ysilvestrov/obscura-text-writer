<a id="run-accepted"></a>
### Requirement: RUN-ACCEPTED — Продовження після прийнятої альтернативи

Після явного вибору актуального результату зупиненого етапу автор SHALL мати окреме продовження без повторного inference цього етапу. Предметна транзакція SHALL перевіряти стан run, точний cursor/task, останню відповідну спробу/result ID, selected head, scene revision, freshness і чинний acceptance ID за наявності рішення. Автоматичного просування від самого вибору голови немає. Cancellation та story/model refusal block SHALL не обходитися.

<a id="run-accepted-s01"></a>
#### Scenario: RUN-ACCEPTED-S01 — Без повтору й підміни історії
- GIVEN remaining зупинився на alternative і автор прийняв саме цей результат
- WHEN явно продовжує після нього
- THEN лише правильний cursor просувається й наступні етапи читають актуальні входи
- AND історичний alternative лишається alternative; cancelled або змінений baseline не дозволяє продовження.

