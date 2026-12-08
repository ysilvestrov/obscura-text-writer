<a id="storage-boundary"></a>
### Requirement: STORAGE-BOUNDARY — Предметні транзакції сховища

Production-шари поза storage SHALL використовувати публічні предметні операції Repository без прямого SQL, repo.db або приватних методів репозиторію. Storage SHALL не імпортувати generation; спільні RunRequest/Run/RunEvent визначені в незалежному run_models. Валідація літературних схем залишається у сервісах. Універсального SQL API чи зовнішнього callback усередині транзакції немає.

<a id="storage-rollback"></a>
#### Scenario: STORAGE-ROLLBACK
- GIVEN пакет ролей, blueprint, зміна плану/порядку чи відновлення з кошика
- WHEN CAS або перевірка власності/виду матеріалу відхиляє операцію
- THEN SQL-голови, порядок, налаштування й інвалідація не змінюються частково
- AND створені перед транзакцією незмінні файли версій можуть залишитися невибраними.

<a id="storage-event-sequence"></a>
#### Scenario: STORAGE-EVENT-SEQUENCE
- GIVEN два паралельні записи подій одного запуску
- WHEN Repository додає події
- THEN seq призначається разом із INSERT у BEGIN IMMEDIATE і replay має унікальний зростаючий порядок.

