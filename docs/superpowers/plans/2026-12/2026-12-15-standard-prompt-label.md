# План: стандартний промпт ролі не виглядає власним

Специфікація: [2026-12-15-standard-prompt-label-design.md](../../specs/2026-12/2026-12-15-standard-prompt-label-design.md).
Один PR, дві задачі. Обидві малі (повний код тут, ≤ 2 файли плюс тести, без нових рішень), тож виконуються
inline, кожна з повним гейтом і власним комітом.

## Задача 1 — функція стану і сценарій

`src/storygen/web/static/settings-state.js`:

```js
export function promptState(storedCustom,original,text){
  // PROMPT-CONTRACT-S06: blank text or the loaded built-in text stays standard (configure_prompts); a stored custom prompt is custom.
  const value=String(text??''),blank=value.trim()==='';
  if(storedCustom)return blank?'custom_cleared':'custom';
  return blank||value===String(original??'')?'standard':'standard_edited';
}
export function promptResetVisible(state){return state==='standard_edited'||state==='custom'}
```

`tests/web/js/prompt_state.mjs`: таблиця специфікації, по рядку на стан, плюс межі (пробіли, `null`, той самий текст
при власному промпті). Запуск з `tests/web/test_evidence_settings.py`, як `prompt_contract_label.mjs`.

`docs/spec-sections/PROMPT-CONTRACT.md`: сценарій `PROMPT-CONTRACT-S06 — Стан промпту в налаштуваннях`.

## Задача 2 — підпис і кнопка в налаштуваннях

`src/storygen/web/static/settings.js`: елемент `p.prompt-state` після поля промпту, перед рядком призначення;
`updateContract()` пише в нього `t('settings.prompt_state.'+state)` і ставить `reset.hidden=!promptResetVisible(state)`.

`src/storygen/web/static/i18n.json` (uk і en):

| Ключ | uk | en |
|---|---|---|
| `settings.prompt_state.standard` | Стандартний промпт | Default prompt |
| `settings.prompt_state.standard_edited` | Текст змінено: після збереження промпт стане власним | Text changed: after saving, the prompt becomes custom |
| `settings.prompt_state.custom` | Власний промпт | Custom prompt |
| `settings.prompt_state.custom_cleared` | Поле порожнє: після збереження повернеться стандартний промпт | Field is empty: after saving, the default prompt returns |

Перевірка в застосунку: роль Белетриста зі стандартним промптом — підпис «Стандартний промпт», кнопки немає; правка
тексту — підпис «Текст змінено…», кнопка є; кнопка — поле порожнє, підпис «Стандартний промпт», кнопки немає.
