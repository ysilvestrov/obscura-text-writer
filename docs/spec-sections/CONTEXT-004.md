<a id="context-004"></a>
### Requirement: CONTEXT-004 — Перевірений профіль і ручна активація

Профіль SHALL прив’язуватися до provider/endpoint/model, відомої revision
tokenizer або explicit unknown, system prompt hash, message shape, response
schema та input-affecting provider options. Потрібно ≥40 різних body hashes:
train≥30, holdout10 за детермінованим порядком digest; size range≥4×,
≥5 кириличних/ASCII/JSON user contents кожного типу та кожен тип в обох
частинах. Max train tokens/bytes ×1.20 +256 SHALL не недооцінювати holdout.
Eligible не означає active: активація лише через явний локальний CLI.

<a id="context-004-s01"></a>
#### Scenario: CONTEXT-004-S01 — Недостатні або повторні спостереження
- GIVEN повтори того самого body або usage без додатного цілого prompt_tokens
- WHEN будується профіль
- THEN повтори не збільшують distinct samples, відсутня usage не навчальна;
  недостатній набір не активується.

<a id="context-004-s02"></a>
#### Scenario: CONTEXT-004-S02 — Зміна моделі, діапазону або фактична недооцінка
- GIVEN активний перевірений профіль
- WHEN identity не збігається, body поза min/max або профілю більше7 днів
- THEN цей запит використовує fallback.
- WHEN нова фактична usage перевищує прогноз у чинному діапазоні
- THEN профіль атомарно деактивується до нового build і явного activate.

