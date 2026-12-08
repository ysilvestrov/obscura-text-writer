<a id="onboarding-key"></a>
### Requirement: ONBOARDING-KEY — Безкоштовна перевірка ключа OpenRouter

Obscura SHALL перевіряти ключ OpenRouter без виклику моделі й без витрат, а новий ключ SHALL зберігати лише після того, як OpenRouter його прийняв, щоб помилково вставлений ключ не затер робочого (дизайн `docs/superpowers/specs/2026-12/2026-12-05-onboarding-openrouter-design.md`, §4). Відповідь MUST NOT містити значення ключа.

Технічний опис. `onboarding/key_check.py::check_key(value, client) -> KeyCheck {ok, reason ∈ invalid|network|key_limit|env_set | null, key_label, is_free_tier, source ∈ env|store | null}`; `POST /api/onboarding/openrouter/key {value?}` повертає `KeyCheck`. Порядок: якщо передано `value`, а ключ задано змінною середовища чи `.env` (`key_source = env`; вони мають перевагу над сховищем), відповідь 409 `reason='env_set'` без запиту й запису — замінити такий ключ можна лише там. Без `value` перевіряється ключ, який Obscura вже має; без жодного ключа — 400 «Вставте ключ OpenRouter». Переданий `value` спершу обрізається від пробілів і переносів на краях (вставлений ключ часто їх приносить). Формат — непорожній ASCII-рядок до 512 символів без пробілів усередині, інакше `invalid` без мережевого запиту. Далі `GET https://openrouter.ai/api/v1/key` з `Authorization: Bearer <ключ>` і таймаутом 10 с: 401/403 → `invalid`; мережевий збій, інший статус чи відповідь без об'єкта `data` → `network`; `limit_remaining ≤ 0` → `key_limit`; інакше `ok` з `label` (OpenRouter віддає його вже скороченим) і `is_free_tier`, а переданий `value` записується `store_key('OPENROUTER_API_KEY', …)` лише тепер. Ендпоінт ключа безкоштовний, тож перевірка не проходить облік витрат і не зачіпає BUDGET-001; моделей вона не викликає. Тексти для людини (інструкція, порада поповнити рахунок для `is_free_tier`) додає майстер.

<a id="onboarding-key-s01"></a>
#### Scenario: ONBOARDING-KEY-S01 — Перевірка й збереження ключа
- GIVEN робочий ключ у сховищі або ключ у змінній середовища
- WHEN людина вставляє новий ключ чи перевіряє наявний
- THEN прийнятий OpenRouter ключ зберігається, а відхилений, неправильний за формою, з вичерпаним лімітом чи без зв'язку не змінює сховища й має відповідну причину
- AND ключ середовища не замінюється (409 `env_set`), відповідь ніколи не містить значення ключа, а єдиний мережевий запит — `GET /api/v1/key`.

<a id="onboarding-key-s02"></a>
#### Scenario: ONBOARDING-KEY-S02 — Відповіді живого OpenRouter
- GIVEN справжній ключ OpenRouter власника і свідомо зіпсована його копія
- WHEN їх перевіряє `POST /api/onboarding/openrouter/key`
- THEN справжній ключ дає `ok` з реальними `key_label` та `is_free_tier`, а зіпсований — `invalid`
- AND облік витрат не має нових записів.


