# Развёртывание ИИ-агента поддержки IqDialer

Стек: 
**Ollama** (qwen2.5:14b, bge-m3)
**Qdrant** 
**LangGraph/LangChain** 
**Streamlit** (админ-панель и чат)
**FastAPI** 

## 1. Архитектура проекта

```
support_bot/
├── app.py               # точка входа Streamlit, главная страница
├── core.py               # логика LangGraph (граф диалога, основной функционал)
├── kb_utils.py            # работа с базой знаний (Qdrant): загрузка, чанкинг, удаление документов
├── chat_store.py           # хранение истории диалогов, фоновая генерация ответов (SQLite)
├── ticketing.py            # создание заявок операторам (пока что локально)
├── ingest.py              # одноразовый скрипт для массовой загрузки документов в базу знаний
├── api_server.py           # FastAPI-сервер для внешних интеграций (сайт, Telegram и т.п.)
├── rules.txt              # системный промпт и список правил
├── settings.json           # параметры бота (k, confidence_threshold, temperature)
├── chat_history.db          # история сообщений LangGraph
├── chat_sessions.db          # метаданные диалогов: заголовки, время, статус генерации
├── tickets.db              # локальное хранилище заявок
└── pages/
    ├── chat.py             # страница чата для тестов ответов модели
    ├── knowledge_base.py       # страница базы знаний для просмотра загруженных материалов и загрузки новых
    ├── tickets.py            # страница заявок для отслеживания созданых заявок.  Если уверенность поиска низкая, то бот говорит, что не знает, и предлагает создать заявку.
    └── settings.py            # страница настроек для регулирования параметров: k/confidence/temperature и редактор rules.txt
```

## 3. Установка Ollama и загрузка моделей

устанавливаем Ollama с [ollama.com](https://ollama.com)

Устанавливаем модели:

```powershell
ollama pull qwen2.5:14b
ollama pull bge-m3
```

- `qwen2.5:14b` — основная LLM
- `bge-m3` — модель эмбеддингов 

проверяем, что Ollama слушает порт и работает с GPU:

```powershell
ollama run qwen2.5:14b "привет, как дела?"
```

Если ответ пришёл значит все нормально

## 4. Qdrant через Docker

запускаем докер:

```powershell
docker run -d -p 6333:6333 -v ${PWD}/qdrant_data:/qdrant/storage qdrant/qdrant
```

Проверка:

```powershell
Invoke-WebRequest -Uri "http://localhost:6333" -UseBasicParsing
```

Должен вернуться `StatusCode: 200` с JSON, содержащим версию Qdrant.

**После перезагрузки** контейнер нужно будет поднимать заново:

```powershell
docker start $(docker ps -a -q --filter ancestor=qdrant/qdrant)
```

## 5. Python-окружение

создаем папку проекта с окружением если ничего нет:

```powershell
mkdir support_bot
cd support_bot
python -m venv venv
.\venv\Scripts\Activate.ps1
```

Если при активации venv возникнет ошибка про политику выполнения скриптов, то:

```powershell
Set-ExecutionPolicy -Scope CurrentUser -ExecutionPolicy RemoteSigned
```

устанавливаем все нужные зависимости:

```powershell
pip install langchain langchain-community langchain-ollama langchain-qdrant langgraph qdrant-client fastapi uvicorn streamlit langgraph-checkpoint-sqlite requests
```


## 6. Загрузка документов в базу знаний

### Вариант А — через интерфейс (рекомендуется для разовой загрузки)

запускаем проект (см. раздел 8), открываем страницу **"База знаний"** далее нажимаем на кнопку **"Добавить документ"** и выбираем файлы с расширением `.md` или `.txt`.

Документы автоматически распределятся по категориям в зависимости от имени файла:
- содержит `faq` → распознаётся как вопрос-ответ пары
- содержит `chat`/`чат` → распознаётся как диалоги (разделены пустой строкой)
- содержит `pdf__`/`internal__` в начале имени → внутренний документ без ссылки на источник
- прочее → обычный текст, режется на куски по ~700 символов с сохранением блоков кода целиком

### Вариант Б — загрузка скриптом (например если документов много)

все `.md`-файлы собираем в одну папку, и меняем путь в `ingest.py`:

```python
folder = r"C:\путь\до\папки\с\документами"
```

Запусти:

```powershell
python ingest.py
```

**Внимание:** `ingest.py` полностью очищает базу знаний перед загрузкой (`clear_all()`) — используем его только для первичной загрузки или полной пересборки, но не для добавления нескольких новых файлов

## 7. Запуск приложения

```powershell
cd support_bot
.\venv\Scripts\Activate.ps1
streamlit run app.py
```

Откроется браузер на `http://localhost:8501` с четырьмя разделами: Главная, Чат, База знаний, Заявки, Настройки.

**Важно:** параметры (`k`, порог уверенности, температура), заданные в разделе "Настройки", подхватываются только при **перезапуске** процесса `streamlit run app.py`, поэтому сразу это не обновляется (используется кэш `@st.cache_resource`)

## 8. Запуск API-сервера

Это отдельный, постоянно работающий процесс, не связанный со Streamlit:

```powershell
cd support_bot
.\venv\Scripts\Activate.ps1
uvicorn api_server:app --host 0.0.0.0 --port 8000
```

Проверка (в новом окне PowerShell):

```powershell
$body = @{message = "как настроить кампанию?"} | ConvertTo-Json
$response = Invoke-WebRequest -Uri "http://localhost:8000/chat" -Method POST -ContentType "application/json; charset=utf-8" -Body ([System.Text.Encoding]::UTF8.GetBytes($body))
($response.Content | ConvertFrom-Json).answer
```

Эндпоинт `/chat` принимает `{"message": "...", "session_id": "опционально"}` и возвращает `{"session_id", "answer", "confidence", "needs_operator"}`. Любая внешняя система (сайт, бот, CRM) может стучаться сюда обычным HTTP-запросом, не зная ничего про внутреннее устройство агента.

## 9. Правила поведения бота (rules.txt)

Файл `rules.txt` — это системный промпт, который определяет тон и ограничения бота (не выдумывать факты, копировать код дословно, не путать request/response, не переключаться на другие языки и т.д.). Редактируется прямо в разделе **"Настройки"** интерфейса, изменения применяются сразу к новым сообщениям (без перезапуска).


## 10. Заявки

Когда уверенность поиска (`confidence`) ниже порога, бот предлагает клиенту создать заявку. Сейчас заявки сохраняются **локально** (`tickets.db`) и видны в разделе "Заявки" интерфейса.

Когда появится доступ к внешней системе (например Okdesk) — правки нужны только в одном файле, `ticketing.py`:
1. Заполнить `OKDESK_API_TOKEN` и `OKDESK_BASE_URL` в начале файла
2. Класс `OkdeskTicketingBackend` уже содержит рабочий каркас под REST API — при необходимости поправить структуру JSON под актуальную документацию `okdesk.ru/apidoc`

Остальной код (граф, интерфейс) трогать не нужно — переключение бэкенда происходит автоматически при заполнении токена.



## 11. чек-лист запуска

```powershell
# 1. Проверить Ollama
curl.exe http://localhost:11434

# 2. Поднять Qdrant, если не запущен
docker ps
docker start $(docker ps -a -q --filter ancestor=qdrant/qdrant)

# 3. Перейти в проект и активировать окружение
cd support_bot
.\venv\Scripts\Activate.ps1

# 4. Запустить админ-панель
streamlit run app.py

# 5. (в отдельном окне) запустить API для внешних интеграций
uvicorn api_server:app --host 0.0.0.0 --port 8000
```
