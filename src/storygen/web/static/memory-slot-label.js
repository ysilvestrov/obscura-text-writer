// MEMORY-SELECT-S09: a record of the hero's constant field shows whose it is and which field: «Анна · одяг: Халат».
// The label is made at display time in the interface language; the stored text of the record stays as it is.
import {t} from './i18n.js';
export function slotLabel(row){
  if(!row.slot_name)return '';
  const field=t(`memory.slot.${row.slot_name}`);
  return row.slot_owner?`${row.slot_owner} · ${field}`:field;
}
export function entryText(row){
  const label=slotLabel(row);
  return label?`${label}: ${row.text}`:row.text;
}
