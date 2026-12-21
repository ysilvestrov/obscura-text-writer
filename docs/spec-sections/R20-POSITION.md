<a id="r20-position"></a>
### Requirement: R20-POSITION — Відновлення місця роботи

Браузер SHALL зберігати успішно відкриті current scene ID/material у localStorage key obscura.workspace.v1.{story_id}, окремо для кожного твору. Payload містить лише scene_id/material із allowlist plan/brief/draft/review/prose/memory; тексти, коментарі та historical version IDs не зберігаються. Відкриття history/blueprint не замінює останнє current місце. Зберігання не є Save рукопису й не відновлює незбережені правки після reload.

workspace-position.js SHALL перевіряти дані, чинний явний scene/material URL має пріоритет над browser preference. Editor capture читає початкову preference до першого automatic loadBuffer; refresh вибирає тільки active scene власного story. Перша сцена відкривається одразу на відновленій вкладці одним переходом (WORKSPACE-TRANSITION, `loadView` в editor.js): плану перед матеріалом немає, названа вкладка відкривається як є, навіть порожня. Material відновлюється лише під час першого відкриття; пізніший fallback (відкриту сцену прибрано ззовні) відкриває plan першої доступної сцени. Новіше введення чи новіший перехід не перезаписуються: відповідь переходу, який замінив новіший, відкидається за його token. Відновлення не викликає моделей.

Кожен успішний current loadBuffer SHALL оновлювати preference та scene/material URL через replaceState; стан завантаження й збою переходу їх не змінює; це не створює history entry на кожну вкладку й не залишає старий deep link пріоритетним після нового вибору. Видалений/чужий scene ID дає план першої доступної сцени; порожній твір не отримує штучного вибору. Недоступний storage/некоректний JSON/відхилений replaceState SHALL не блокувати редагування. Preference діє в поточному browser origin, не синхронізується між пристроями. Серверна схема та API не змінюються.

#### Scenario: R20-POSITION-S01 — Відновлення та розділення творів
GIVEN збережена browser preference для другої сцени й вкладки draft
WHEN сторінку оновлено або повторно відкрито за звичайним посиланням
THEN відкривається ця active scene/material, інший story має власну preference, а явний чинний URL може її перевизначити.

#### Scenario: R20-POSITION-S02 — Безпечний fallback та історія
GIVEN видалена сцена, недоступний storage або historical view
WHEN редактор відновлює місце чи переходить після deep link
THEN invalid scene дає перший plan, storage failure не блокує URL-відновлення, historical view не замінює current preference, а новий current вибір оновлює URL без збереження авторського тексту.


