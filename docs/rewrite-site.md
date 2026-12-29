# Публікація rewrite.obscurawriter.com

Сторінка Ghost Rewrite ([REWRITE-SITE](spec-sections/REWRITE-SITE.md)) — статичні файли на Cloudflare Workers. Злиття PR її не оновлює: публікує власник командою нижче.

## Що потрібно

- Акаунт Cloudflare із зоною `obscurawriter.com` і вхід `npx wrangler login`.
- Node.js і Python 3.12 (`python` у PATH; додаткові пакети не потрібні).

## Публікація

З чистої гілки `main`, у теці `workers/rewrite`:

```powershell
npx wrangler deploy
```

Команда сама збирає `dist/` і викладає його. Під час першої публікації Cloudflare створює DNS-запис і сертифікат для `rewrite.obscurawriter.com`; це може тривати кілька хвилин. Якщо збірка скаржиться на сторонні файли в `dist/`, приберіть їх самі: вона нічого не видаляє.

## Перевірка наживо

1. `https://rewrite.obscurawriter.com/` і `/en/` відкриваються, а неіснуюча адреса показує сторінку 404.
2. Заголовок політики на місці, зокрема `connect-src 'none'`:

   ```powershell
   curl.exe -sI https://rewrite.obscurawriter.com/
   ```

3. На комп'ютері: вставити справжній допис, переписати його до кінця, скопіювати. У DevTools → Network під час письма немає жодного запиту, у Console немає помилок.
4. На телефоні: проблиск утриманням кнопки й «Скопіювати».
5. «Powered by Obscura» відкриває головну сторінку тією самою мовою.

## Відкат

`npx wrangler rollback` у `workers/rewrite` повертає попередню версію. Щоб прибрати сторінку зовсім, видаліть Worker `obscura-rewrite` на панелі Cloudflare.
