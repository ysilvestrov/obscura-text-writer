<a id="scene-cast-display"></a>
### Requirement: SCENE-CAST-DISPLAY — Імена замість редагування ID

У параметрах сцени UI SHALL показувати нередагований текст «Учасники сцени»
з розпізнаними іменами. Порожній склад та відсутня картка мають повідомлення
без raw ID. Підказка спрямовує до рядків учасників у плані; форма назви/обсягу
SHALL не надсилати character_ids, не змінюючи їх прихованим значенням.

GET `/api/stories/{id}` SHALL додавати `character_names` (ID→ім’я) без описів.
Story/scenes/registry читаються з одного captured view. Блок складу показує
останній server cast вибраної сцени та його імена після refresh, не підміняючи
текст/metadata CAS ревізію авторського буфера. Domain/API character_ids та
можливість явної metadata зміни через API лишаються; SQL2 незмінна.

<a id="scene-cast-display-s01"></a>
#### Scenario: SCENE-CAST-DISPLAY-S01 — Імена після збереження плану
- GIVEN план містить двох розпізнаних учасників
- WHEN автор зберігає план і UI оновлюється
- THEN блок показує їхні імена, не editable UUID поле
- AND збереження обсягу не надсилає character_ids.

