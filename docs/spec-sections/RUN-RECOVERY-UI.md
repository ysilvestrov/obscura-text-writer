### Requirement: RUN-RECOVERY-UI — Видимі дії відновлення

Місце показу дій відновлення — рядок стану під матеріалом (R20-WORKSPACE-S03); зміст вимоги не змінюється.

Після відкриття сторінки оповідання, reload або повернення з налаштувань UI SHALL завантажувати останній збережений запуск без inference. Для failed/interrupted/cancelled кнопка repeat лишається видимою; для paused/needs_review/alternative — resume. Async readiness, dirty/saving/busy та configuration blocker лише вимикають належну кнопку й показують причину; вони не приховують її. Виняток ([VALID-UI-S06](VALID-UI.md#valid-ui-s06)): валідація книги в `needs_review`, чия сцена зупинки є в творі, показує продовження «Продовжити валідацію» в панелі «Узгодженість сцени» сцени зупинки, а не в рядку. State gate незмінний: completed/active не отримують repeat. Продовження вимагає чинного backend preflight та явного підтвердження автора; visibility не є дозволом API dispatch. API/SQL/states незмінні.

#### Scenario: RUN-RECOVERY-UI-S01 — Повернення до невдалого запуску

GIVEN збережений failed run і повернення зі сторінки налаштувань
WHEN readiness ще очікує або повідомляє про несумісні налаштування
THEN repeat SHALL бути видимим, disabled з поясненням; після дозволу preflight доступність відновлюється; завантаження сторінки не викликає resume/inference.


