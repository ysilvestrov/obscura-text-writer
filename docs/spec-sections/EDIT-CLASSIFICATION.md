<a id="edit-classification"></a>
### Requirement: EDIT-CLASSIFICATION — Окремі необов’язкові поради

`RoleSettings.classification` SHALL бути None або допоміжним профілем редактора з provider/context_tokens/max_output_tokens/max_input_chars/temperature. Це не п’ята основна роль; shared-provider чотирьох ролей не перепризначає цей профіль. Ключі — лише через key_env. UI редагує JSON із прикладом і безпечними помилками назв полів; робочі профілі не заповнюються платною моделлю автоматично.

Класифікація SHALL запускатися лише явною кнопкою через окремий queued RunRequest mode=classify з scene_id/proposal_attempt_id/proposal_fingerprint та окремою StageAttempt stage=classify. Вхід — оригінал, кандидат і вже обчислені пронумеровані зміни v2. Вихід: changes[index,category,assessment,explanation]; category — grammar/spelling/punctuation/wording/style/meaning/formatting/mixed/uncertain, assessment — improvement/regression/neutral/uncertain. Схема не містить замін; кожен індекс SHALL зустрічатися рівно один раз. Зміна actual proposal через результат не допускається.

Операція SHALL використовувати штатні тариф/бюджет/usage/токенний preflight, чергу, скасування й відновлення. Точні settings/prompt/request/partial/result зберігаються. Активна класифікація тієї самої пропозиції не дублюється; request_id лишається ідемпотентним. Приймання та продовження оригінального run SHALL працювати без класифікатора й не чекати його результату. Поради не змінюють прапорці, original/replacement, fingerprint, prose-head, рішення автора або cursor вихідного запуску. UI показує останню валідну пораду й окрему історію спроб; вона може помилятися.

<a id="edit-classification-s01"></a>
#### Scenario: EDIT-CLASSIFICATION-S01 — Помилка чи відмова класифікатора
- GIVEN готова пропозиція v2
- WHEN класифікатор повертає відмову, технічну помилку, неправильні індекси/схему або неповну відповідь
- THEN причина та сирий partial зберігаються окремо; автоматичних повторів і заміни моделі немає
- AND ручне прийняття diff лишається доступним.

Відмова класифікатора SHALL блокувати наступні classify-виклики цього provider/base_url/model для всього оповідання, включно з відмовою без встановленої причини; зміна тільки токенів/температури не обходить блок. Звичайні технічні/протокольні помилки такого блоку не створюють. Цей блок не вимикає письменника/редактора або чинний Evaluator та не підміняє їхні окремі політики.

