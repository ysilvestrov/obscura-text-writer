### A1. Межі компонентів і виконання

```mermaid
flowchart LR
    UI[Браузер: Jinja2 + ES modules] --> API[FastAPI: localhost]
    API --> Authoring[Авторські операції]
    API --> Queue[RunCoordinator: один worker]
    Authoring --> Repo[Репозиторій]
    Queue --> Context[Конструктор контексту]
    Context --> Models[Шлюз генерації]
    Models --> Local[Локальний API]
    Models --> Cloud[OpenRouter / Venice]
    Queue --> Eval[Окремий оцінювач]
    Repo --> SQL[(SQLite WAL)]
    Repo --> Files[Версії / спроби / експорти]
    Queue --> Repo
    API --> SSE[SSE: збережені події]
    SSE --> UI
```

- Python >=3.10; пакет `storygen` 1.0.3; setuptools. Базові залежності: OpenAI SDK 2.x, Pydantic 2.x, python-dotenv 1.x, httpx 0.x (`>=0.28,<1`). Web extra додає FastAPI, Uvicorn, Jinja2, python-multipart. Pytest і Playwright належать до перевірок, а не робочого конвеєра.
- Команда `storygen` викликає `storygen.server:main`; `storygen-eval` — `storygen.evaluation.cli:main`. Сервер приймає `--data-dir`, `--env-file`, `--port`, `--open-browser`; типово це `./data`, `./.env`, порт 8760. Uvicorn працює на `127.0.0.1` з одним процесом. Порт робочої копії навмисно відрізняється від бажаного порту встановленого застосунку (8765, DESKTOP-001), щоб обидва працювали одночасно; раніше обидва брали 8765, і `storygen` не стартував поруч зі Store-версією (#233).
- `.env` завантажується під час запуску; зміна ключів потребує перезапуску. Браузер звертається тільки до локального API, не до API моделей. Фронтенд — HTML/CSS і звичайні JS-модулі, без обов’язкового frontend build service.
- FastAPI lifespan керує worker-потоком. ОС-блокування `worker.lock` (`msvcrt` Windows, `flock` Unix) береться до відновлення черги. Окремі каталоги даних можуть мати окремих виконавців.
- Шаблони, статичні файли, системні промпти, JSON-схеми й SQL-міграції входять до ресурсів пакета.

