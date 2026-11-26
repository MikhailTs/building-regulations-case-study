# Ревью кода базы строительных нормативов

Дата проверки — 26 ноября 2026 года. База — `master`, HEAD `4ff71ad3d95373b6ba3011948af323abf3c5c82b` и существующие незакоммиченные изменения рабочего дерева, включая `effective_dates.py`, `date_views.py`, редактор дат и соответствующие тесты. Описание устройства системы и Mermaid-схемы находятся в [architecture.md](architecture.md).

Просмотрены модули `src/regulations/`, три JavaScript-модуля, тесты, конфигурация, README и относящиеся к реализации утверждённые спецификации. Приоритет замечаний: P2 — функциональная проблема обычного приоритета, P3 — неточность документации. Исходный код и прежние изменения сохранены. P3 исправлено в документации по поручению владельца; P2 остаётся открытым.

## Замечание P2 о блокировке открытия оригиналов

**Место:** [imports.py, строки 63–71](../src/regulations/imports.py), операция `import_pdf`; связанная операция `open_original` — строки 123–128 того же файла.

Импорт нового файла получает блокировку записи через `BEGIN IMMEDIATE` **до** синхронного вызова `extract_pdf(content)` и удерживает её до сохранения всего результата. Открытие любого уже импортированного PDF тоже требует `BEGIN IMMEDIATE`. Поэтому длительная обработка одного нового PDF задерживает ссылки на все прежние оригиналы, даже когда они доступны на диске и не удаляются. Изменение метаданных и другие записи также ждут эту транзакцию.

В изолированном воспроизведении обработка нового PDF была приостановлена событием внутри `extract_pdf`. Параллельный `open_original` для другого, ранее импортированного файла не завершился за контрольные 250 мс; после разрешения извлечения тот же запрос успешно прочитал PDF. Оба файла были синтетическими, рабочая коллекция не использовалась.

Если ожидание превысит таймаут соединения, заданный как 30 секунд в `storage.connect`, `open_original` получит `sqlite3.OperationalError`; HTTP-адаптер вернёт 503 с `Retry-After: 1` (`http.py`, строки 112–115). Само превышение 30 секунд в дополнительном воспроизведении не ожидалось; обработка занятой базы уже проверяется существующим `test_busy_database_returns_retryable_pdf_response_then_original`.

**Предлагаемая правка:** выполнять дорогое извлечение до захвата блокировки записи, а перед сохранением повторять проверку SHA-256 и метаданных в короткой транзакции. Краткую сериализацию открытия оригинала с удалением сохранить: простое снятие блокировки из `open_original` нарушило бы защиту от гонки с удалением. При исправлении нужна регрессия с остановленным извлечением и параллельным открытием другого PDF; существующие тесты конкурентных импортов и удаления должны продолжить проходить.

Связанные решения: `spec://mvp/SEARCH#runtime`, `spec://mvp/SEARCH#original`, `spec://mvp/SEARCH#passage`. Нормативная семантика импорта и идентичности источника не менялась.

<!-- REVIEW id=import-extraction-write-lock state=OPEN severity=ADVISORY owner=project-owner
At: spec://mvp/SEARCH#runtime
Issue: Дорогое извлечение нового PDF держит общую блокировку записи и задерживает открытие прежних оригиналов.
Evidence: src/regulations/imports.py:63-71,123-128; изолированный probe на двух PDF подтвердил блокировку до разрешения извлечения.
Decision needed: Определить приоритет отдельной правки границ транзакции с сохранением дедупликации и сериализации открытия с удалением.
-->

## Исправленное замечание P3 о неточном описании запуска

**Место:** [README.md, строка 38](../README.md); фактическое поведение — [storage.py, строки 125–130](../src/regulations/storage.py).

README утверждал, что запуск не выполняет миграций. Сейчас `storage.initialize` проверяет столбцы `document_relations` и выполняет `ALTER TABLE ... ADD COLUMN position_revision`, если столбца нет. Следовательно, запуск на старой коллекции изменяет её схему; прежний текст README скрывал это от пользователя, который планирует запуск и резервирование данных.

**Исправлено 26 ноября 2026 года:** README уточнён по поручению владельца: старт создаёт недостающие таблицы и индексы и при необходимости добавляет `position_revision`, сохраняя существующие строки и метаданные версии SQLite; отдельного механизма версионированных миграций нет. Формулировка сверена с `storage.initialize`. Реализация не менялась.

## Проверка воспроизведения блокировки

Из корня репозитория выполнить `uv run --no-sync python -` и передать следующий код в stdin. Он использует существующие тестовые помощники и временный каталог с автоматической очисткой.

```python
import json
import sys
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

sys.path.insert(0, "tests")
from test_imports import ImportFixture, pdf_bytes
import regulations.imports as imports


class Fixture(ImportFixture, unittest.TestCase):
    pass


fixture = Fixture()
fixture.setUp()
try:
    file_id = fixture.app.import_pdf(
        "old.pdf", pdf_bytes(("Old document",)), fixture.fields
    ).record["file_id"]
    entered, release = threading.Event(), threading.Event()
    real_extract = imports.extract_pdf

    def delayed(content):
        entered.set()
        if not release.wait(10):
            raise TimeoutError("probe timeout")
        return real_extract(content)

    with ThreadPoolExecutor(max_workers=2) as pool, patch.object(
        imports, "extract_pdf", delayed
    ):
        importing = pool.submit(
            fixture.app.import_pdf, "new.pdf", pdf_bytes(("New document",)),
            fixture.fields | {"title": "New"},
        )
        assert entered.wait(5)
        reading = pool.submit(fixture.app.open_original, file_id)
        try:
            time.sleep(0.25)
            blocked = not reading.done()
        finally:
            release.set()
        importing.result(timeout=10)
        with reading.result(timeout=10) as original:
            readable = bool(original.read(4))
        print(json.dumps({
            "original_read_blocked_during_extraction": blocked,
            "readable_after_extraction": readable,
        }))
finally:
    fixture.doCleanups()
```

На проверенной версии оба поля результата равны `true`. Это проверка связи между транзакцией и блокировкой, а не замер времени извлечения реального большого документа. Контрольный интервал сам по себе не исключает задержку планировщика; причина ожидания дополнительно устанавливается двумя `BEGIN IMMEDIATE` в исходном коде.

## Проверка Python

`uv run --no-sync python -m unittest discover -s tests -v` — **79 тестов прошли за 61.616 секунды**, exit 0. Выполнено с разрешёнными локальными соединениями и дочерними процессами. Включены проверки HTTP, MCP через stdio, реальных образцов PDF, идентификаторов, удаления, поправок, дат и сбоев хранения. Сообщения об искусственно введённых ошибках в диагностике ожидаются тестами.

Начальный `uv run --no-sync python -m unittest discover -s tests -q` был прерван после отсутствия результата; повтор с `-v` обнаружил ошибки HTTP и тоже был прерван. Узкий запуск `uv run --no-sync python -m unittest discover -s tests -p test_amendments.py -k test_admin_http_crud_conflict_csrf_and_stale_page -v` установил причину: ограничение песочницы на соединение, `WinError 10013`, exit 1. Указанный выше полный прогон с необходимым доступом прошёл. Ошибка окружения не включена в дефекты приложения.

## Проверка JavaScript

`node --test tests/test_import_preview.mjs tests/test_amendment_editor.mjs` — **5 тестов прошли**, exit 0. Проверяются запоздалые ответы и смена PDF, сохранение пользовательских решений и перевод выделения браузера в смещения исходного текста.

`node --check src/regulations/templates/effective-date-editor.js` — синтаксическая проверка прошла, exit 0. Она не проверяет взаимодействие элементов редактора дат в браузере.

## Проверка документации и сохранности

Валидатор через `uv run --no-sync python -` проверил 25 ссылок `spec://`, 5 локальных ссылок, структуру трёх Mermaid-блоков и SHA-256 всех 66 прежних файлов вне WAL — exit 0. Воспроизведение из Python-блока выше выполнено тем же валидатором: оба поля равны `true`. `git diff --check` и `git diff --cached --check` — exit 0, только предупреждения LF/CRLF. Автоматический рендер Mermaid в этой среде не выполнялся.

## Остаточные ограничения и дальнейшая работа

Полный набор тестов подтверждает измеренные сценарии. Отдельный прогон браузерного взаимодействия и ручная сверка всех цитат с PDF в это ревью не входили. Время поиска на большой коллекции, предел памяти при обработке PDF и аварийное завершение между записью оригинала и фиксацией базы не оценивались нагрузочными испытаниями.

Следующее содержательное действие — рассмотреть замечание P2 и при согласовании исправления проверить доступ к прежним оригиналам во время нового импорта. Замечание P3 исправлено в README. Коммиты, публикация и изменения утверждённых спецификаций не выполнялись.
