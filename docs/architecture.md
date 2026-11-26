# Архитектура базы строительных нормативов

Система сохраняет исходные PDF, извлекает текст по физическим страницам и помогает найти цитату со ссылкой на оригинал. Это локальное Python-приложение с серверным HTML, SQLite и отдельным MCP-процессом. Оба интерфейса чтения используют общие операции `Application.search` и `Application.get_passage`.

Описание отражает рабочее дерево на 26 ноября 2026 года, включая незакоммиченные изменения дат действия положений; базовый HEAD — `4ff71ad3d95373b6ba3011948af323abf3c5c82b`. Это производная документация реализации. Нормативные решения остаются в `specs/`; результаты ревью приведены в [code-review.md](code-review.md).

## Назначение и границы

Администратор импортирует PDF, исправляет метаданные, размечает связи между исходным положением и инструкцией о поправке, подтверждает даты действия выделенного фрагмента и удаляет документы. Читатель ищет буквальную фразу, получает извлечённую страницу и открывает соответствующую физическую страницу PDF. MCP-клиент имеет два инструмента чтения: `search(query)` и `get_passage(passage_id)`.

OCR, семантический поиск, автоматическая консолидация поправок и определение юридической применимости отсутствуют. Подтверждённые даты относятся к конкретному историческому фрагменту и сами по себе не устанавливают текущий статус документа.

Основания: `spec://mvp/SEARCH#scope`, `spec://mvp/SEARCH#runtime`, `spec://mvp/AMENDMENTS#link`, `spec://mvp/EFFECTIVE-DATES#scope`.

## Компоненты

На схеме HTTP и MCP — разные процессы. Они открывают одну SQLite-базу и используют один каталог оригиналов. HTTP отвечает за административные операции и выдачу PDF; MCP обращается к общему коду напрямую, без HTTP-запросов. Ссылки из его ответов открываются через HTTP-сервер.

```mermaid
flowchart TB
    browser["Браузер администратора и читателя"]
    agent["MCP-клиент"]

    subgraph http_process["Процесс regulations-http"]
        http["http.py — маршруты и проверка запросов"]
        html["views.py и date_views.py — HTML"]
        app_http["Application"]
        http --> html
        http --> app_http
    end

    subgraph mcp_process["Процесс regulations-mcp"]
        mcp["mcp.py — stdio, два инструмента чтения"]
        app_mcp["Application"]
        mcp --> app_mcp
    end

    subgraph shared["Общие Python-модули в каждом процессе"]
        imports["imports.py и metadata.py — импорт и карточки"]
        search["search.py и passages.py — поиск и страницы"]
        amendments["amendments.py — связи и диапазоны"]
        dates["effective_dates.py — подтверждения дат"]
        deletion["deletion.py — удаление и восстановление очистки"]
        extraction["extraction.py и pypdf — извлечение текста"]
        suggestions["suggestions.py — подсказки до импорта"]
        storage["storage.py — схема и соединения SQLite"]
        imports --> extraction
        imports --> storage
        imports --> deletion
        search --> amendments
        search --> dates
        search --> storage
        amendments --> storage
        dates --> storage
        deletion --> storage
        suggestions --> extraction
    end

    db[("regulations.sqlite3")]
    originals["originals — байты PDF"]
    markers[".deletions — маркеры незавершённого удаления"]

    browser -->|"HTTP на 127.0.0.1"| http
    agent -->|"MCP через stdio"| mcp
    app_http --> imports
    app_http --> search
    app_http --> amendments
    app_http --> dates
    app_http --> deletion
    app_mcp --> search
    http --> suggestions
    storage --> db
    imports --> originals
    search -->|"Проверка доступности"| originals
    deletion --> originals
    deletion --> markers
```

Схема показывает основные зависимости сценариев. `passages.py` также используется разметкой поправок и подтверждениями дат для проверки страниц и формирования идентификаторов и ссылок.

| Компонент | Ответственность |
| --- | --- |
| `config.py`, `runtime.py` | Настройки, явная инициализация хранилища, восстановление незавершённой очистки и создание `Application`. Импорт модулей сам по себе хранилище не создаёт. |
| `application.py` | Общий фасад операций. Валидация предметных данных и транзакции находятся в вызываемых модулях. |
| `http.py`, `uploads.py` | HTTP-маршруты, ограничения тела запроса, разбор multipart и форм, Host/Origin/CSRF-проверки, перевод ошибок в HTTP-ответы. |
| `views.py`, `date_views.py`, `templates/` | HTML с экранированием данных, CSS и JavaScript для подсказок и выделения текста. |
| `imports.py`, `metadata.py`, `extraction.py` | Проверка метаданных, дедупликация по SHA-256, сохранение байтов и результатов извлечения. |
| `suggestions.py` | Локальные эвристики для названия, языка и редакции с выдержками; предварительный просмотр ничего не сохраняет. |
| `search.py`, `passages.py` | Буквальный поиск, идентичность страницы, проверка доступности оригинала и обогащение ответа поправками и датами. |
| `amendments.py`, `effective_dates.py` | Разметка диапазонов, связь с инструкцией, подтверждения дат, состояния расхождений и повторной сверки. |
| `storage.py`, `deletion.py` | SQLite-схема, внешние ключи, постоянное удаление и повторяемая очистка файлов. |
| `mcp.py` | Два инструмента чтения, структурированные ответы и инструкции клиенту по сверке источников. |

## Физическая модель данных

В SQLite реализованы семь таблиц. `document_family_id` хранится как значение в `documents`; отдельной таблицы семейств нет. Текущий импорт создаёт одну карточку документа, один PDF и один запуск извлечения. `languages` хранится в JSON-строке. Словарь `spec://common/METADATA#summary` шире этого реализованного подмножества.

```mermaid
erDiagram
    documents ||--o{ document_files : contains
    document_files ||--o{ file_pages : contains
    document_files ||--|| extraction_runs : records
    documents ||--o{ document_relations : source_document
    documents ||--o{ document_relations : target_document
    file_pages ||--o{ document_relations : source_page
    file_pages ||--o{ document_relations : target_page
    document_relations ||--o{ effective_date_confirmations : has
    effective_date_confirmations ||--|{ effective_date_sources : supported_by
    file_pages ||--o{ effective_date_sources : supplies

    documents {
        TEXT document_id PK
        TEXT document_family_id
        TEXT title
        TEXT languages
        TEXT edition_label
    }
    document_files {
        TEXT file_id PK
        TEXT document_id FK
        TEXT storage_key UK
        TEXT sha256 UK
        INTEGER page_count
    }
    file_pages {
        TEXT file_id PK,FK
        INTEGER page_number PK
        TEXT text
        TEXT extraction_error
    }
    extraction_runs {
        TEXT extraction_run_id PK
        TEXT file_id FK,UK
        TEXT extraction_status
        TEXT extractor_version
    }
    document_relations {
        TEXT relation_id PK
        TEXT source_document_id FK
        TEXT target_document_id FK
        TEXT source_file_id FK
        INTEGER source_page_number FK
        TEXT target_file_id FK
        INTEGER target_page_number FK
        INTEGER target_start
        INTEGER target_end
        INTEGER affected_start
        INTEGER affected_end
        INTEGER instruction_start
        INTEGER instruction_end
        INTEGER position_revision
    }
    effective_date_confirmations {
        TEXT confirmation_id PK
        TEXT relation_id FK
        TEXT boundary
        TEXT source_date
        TEXT normalized_date
        TEXT basis
        INTEGER needs_review
    }
    effective_date_sources {
        TEXT confirmation_id PK,FK
        TEXT file_id PK,FK
        INTEGER page_number PK,FK
        INTEGER start_offset PK
        INTEGER end_offset PK
    }
```

В ER-схеме перечислены ключевые поля; связи со страницами используют составной ключ `(file_id, page_number)`. Требование иметь хотя бы одно основание подтверждения и единственный PDF карточки обеспечивается прикладными операциями, а не всей совокупностью ограничений SQL.

`passage_id` вычисляется как `<file_id>:<page_number>`. Выделения хранятся как полуоткрытые диапазоны `[start, end)` символов исходного Python-текста. JavaScript переводит индексы UTF-16 и нормализованные переводы строк textarea в эти смещения. Поэтому повторяющиеся фразы можно различать без поиска по содержимому выдержки.

## Импорт и хранение оригинала

Форма принимает один PDF с обязательными названием, типом и языками. HTTP ограничивает весь multipart-запрос 64 MiB; отдельное поле метаданных — 4096 UTF-8 байт. Фактическое извлечение выполняется синхронно через `pypdf`; OCR отсутствует.

`imports.import_pdf` нормализует метаданные, вычисляет SHA-256 и открывает `BEGIN IMMEDIATE`. Совпадение байтов и текущих метаданных возвращает существующую карточку; несовпадение метаданных даёт конфликт. Для нового файла извлекается текст, оригинал записывается с `fsync`, затем сохраняются документ, файл, страницы и запуск обработки.

Обычная ошибка откатывает SQL и удаляет созданный оригинал. Аварийное завершение между записью файла и фиксацией SQLite может оставить бесхозный PDF: общей транзакции между файловой системой и SQLite нет. Извлечение внутри блокировки записи также задерживает открытие других PDF; сценарий разобран в ревью.

Результат извлечения — `succeeded`, `partial` либо `failed`. Пустые страницы сохраняются с физическими номерами; наличие или отсутствие OCR по этому признаку не определяется. У читаемого PDF без извлекаемого текста сохраняются оригинал и карточка с ошибкой.

## Поиск и получение страницы

```mermaid
sequenceDiagram
    actor Client as Браузер или MCP-клиент
    participant Adapter as HTTP или MCP
    participant App as Application
    participant Search as search.py
    participant DB as SQLite
    participant Files as originals

    Client->>Adapter: search(query)
    Adapter->>App: search(query)
    App->>Search: search(settings, query)
    Search->>DB: BEGIN и чтение карточек
    Search->>Files: Проверка доступности PDF
    Search->>DB: Чтение извлечённых страниц
    Note over Search: casefold, нормализация пробелов и поиск подстроки
    Search->>DB: Связи поправок и основания дат
    Search-->>Adapter: results и issues
    Adapter-->>Client: HTML или структурированный MCP-ответ
    Client->>Adapter: Открыть original_url через HTTP
    Adapter->>Files: Открыть зарегистрированный PDF
    Files-->>Client: Исходные байты, физическая страница в URL
```

Поиск перебирает страницы в Python, без FTS, векторного индекса и пагинации. Регистр сворачивается через `casefold`, пробельные последовательности нормализуются; сохраняется отображение нормализованных символов в исходные смещения. Возвращается один результат на страницу, выдержка строится вокруг первого вхождения. Для выбора связей учитываются все вхождения, включая перекрывающиеся.

В одном SQLite-снимке читаются карточки, страницы и разметка. Физическая доступность файлов проверяется отдельно. Документы с отсутствующим оригиналом исключаются из совпадений и попадают в `issues`; частичное или неудачное извлечение тоже отражается в ограничениях покрытия, в том числе при пустой выдаче.

`get_passage` возвращает полный сохранённый текст страницы, метаданные, поправки и области дат. Отсутствующая страница и недоступный оригинал дают разные ошибки. `original_url` имеет вид `http://127.0.0.1:<port>/files/<file_id>#page=N`: HTTP отдаёт PDF целиком, а переход к странице выполняет PDF-просмотрщик.

## Поправки и даты действия

Связь поправки хранит исходное положение, изменяемую часть внутри него и инструкцию на странице другого документа. Текст исходника сохраняется; выдача добавляет отдельную инструкцию с собственной ссылкой. Пустой массив `amendments` означает отсутствие зарегистрированных связей для результата.

Подтверждение даты принадлежит `relation_id` и содержит границу начала или последнего дня, дату из источника, нормализованную дату, способ вычисления и одно или несколько выделений-оснований. Последний день включителен; для явно указанного дня прекращения действия используется предыдущий календарный день.

Даты объединяются только для точно одинакового изменяемого диапазона. Каждая граница получает состояние `unknown`, `confirmed`, `source_unavailable` или `conflicting`. При перевёрнутом подтверждённом интервале обе границы становятся конфликтующими. Для других вхождений запроса на той же странице используется `applies_to_displayed_match`.

Смена страницы или границ разметки увеличивает `position_revision`, а прежние подтверждения помечаются `needs_review`. Токен формы зависит от идентификатора связи и этой версии, поэтому возврат разметки A → B → A не делает старую форму пригодной для сохранения. Исправление пояснения или названия карточки не меняет позиционную версию.

## Удаление и восстановление очистки

Удаление создаёт на диске маркер `.deletions/<file_id>`, затем в транзакции удаляет данные карточки. Связи со страницами и подтверждениями используют каскады; подтверждения, ссылающиеся на удаляемую отдельную карточку-основание, удаляются явно. После фиксации удаляются PDF и маркер.

Если очистка файлов не закончилась, повтор операции или `recover_deletions` при запуске завершает её. Если SQL откатился и карточка осталась, восстановление убирает маркер и сохраняет PDF. Новый импорт тех же байтов создаёт новые идентификаторы; старые ссылки не переназначаются. Открытие оригинала кратко резервирует запись SQLite для согласования с удалением.

## Запуск и эксплуатационные ограничения

Проект использует Python 3.14+, `uv`, `uv.lock` и `.venv`. В проверенном lockfile закреплены `mcp 2.3.0` и `pypdf 7.1.1`. HTTP реализован через `ThreadingHTTPServer` и слушает только `127.0.0.1`. Пользовательской аутентификации и разделения прав по учётным записям в коде нет; роль администратора обозначает локальные маршруты изменения данных.

```powershell
uv sync --locked
uv run --no-sync regulations-http --port 8000
# В отдельном процессе, обычно запускаемом MCP-клиентом
uv run --no-sync regulations-mcp
```

`REGULATIONS_DATA_DIR` задаёт общий каталог данных; по умолчанию это `.data` относительно рабочего каталога процесса. `REGULATIONS_HTTP_BASE_URL` задаёт локальный origin ссылок. Для MCP он должен соответствовать адресу HTTP-сервера; при нестандартном порте его нужно настроить и в MCP-процессе. HTTP CLI автоматически учитывает свой `--port`, если origin не задан явно.

При запуске `storage.initialize` создаёт отсутствующие таблицы и индексы и добавляет `position_revision` в старую таблицу связей при отсутствии столбца. Это локальное изменение схемы при старте; отдельного механизма версионированных миграций нет.

Host/Origin-проверки и CSRF-токен защищают административные запросы. Оригиналы адресуются зарегистрированными UUID, а не переданными клиентом путями. MCP-текст PDF рассматривается как недоверенные данные; инструкции о раздельном цитировании источников передаются клиенту, исполнение которых зависит от поведения самого клиента.

SQLite допускает одну запись одновременно; соединения используют таймаут ожидания 30 секунд. Полный перебор страниц, синхронное извлечение и отсутствие общей транзакции для SQLite и файлов задают ограничения роста коллекции и восстановления после аварий.

## Проверки и нормативные источники

Python-тесты покрывают импорт, сохранность оригиналов, удаление и его сбои, метаданные, буквальный поиск, разметку, даты, HTTP и реальный MCP через stdio. Node-тесты проверяют гонки подсказок и преобразование выделений текста; отдельного автоматизированного набора взаимодействий всего редактора дат нет. Автоматические проверки не заменяют визуальную сверку цитаты с PDF и человеческую приёмку.

| Область | Канонический адрес |
| --- | --- |
| Локальная реализация | `spec://mvp/SEARCH#runtime` |
| Импорт, оригинал, извлечение | `spec://mvp/SEARCH#import`, `spec://mvp/SEARCH#original`, `spec://mvp/SEARCH#extraction` |
| Поиск, страницы, покрытие, MCP | `spec://mvp/SEARCH#search`, `spec://mvp/SEARCH#passage`, `spec://mvp/SEARCH#coverage`, `spec://mvp/SEARCH#agent` |
| Метаданные | `spec://common/METADATA#summary` |
| Связи и область поправок | `spec://mvp/AMENDMENTS#link`, `spec://mvp/AMENDMENTS#matching`, `spec://mvp/AMENDMENTS#lifecycle` |
| Подтверждённые даты | `spec://mvp/EFFECTIVE-DATES#scope`, `spec://mvp/EFFECTIVE-DATES#evidence`, `spec://mvp/EFFECTIVE-DATES#resolution`, `spec://mvp/EFFECTIVE-DATES#lifecycle` |
