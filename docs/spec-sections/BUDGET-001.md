<a id="budget-001"></a>
### Requirement: BUDGET-001 — Явні ліміти й резерв виклику

Кожний cloud completion SHALL мати явний scope limit, чинний official/manual
тариф і атомарний reserve до POST. Story scope накопичувальний; optional run
cap фіксується на перший reserve запуску. Немає типового дозволеного $1.
Повтор call ID SHALL не надсилатися вдруге. Readiness не створює резервів.
Local/Codex — unpriced: usage зберігається без вигаданого USD-рахунку.
Anthropic і OpenAI цін у каталозі не мають: для них чинний лише manual
тариф із джерелом і expires_at (DIRECT-PROVIDERS).

<a id="budget-001-s01"></a>
#### Scenario: BUDGET-001-S01 — Конкурентні резерви
- GIVEN залишку бюджету вистачає лише на один із двох викликів
- WHEN виклики одночасно резервують кошти
- THEN BEGIN IMMEDIATE допускає лише один reserve; другий не переходить до POST.

<a id="budget-001-s02"></a>
#### Scenario: BUDGET-001-S02 — Відсутній або прострочений тариф
- GIVEN немає чинного каталожного тарифу
- WHEN неможливо оновити офіційний каталог
- THEN cloud completion блокується до explicit manual тарифу з джерелом
  та expires_at; невідоме не стає нулем.

