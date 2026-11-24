# Метаданные нормативных документов

Рабочая схема для последующей реализации в SQL или JSON.

## Общие соглашения

- Имена полей: `snake_case`.
- Неизвестные значения: `null`.
- Даты: `YYYY-MM-DD`.
- Время: ISO 8601 с часовым поясом.
- Одна запись документа описывает конкретную редакцию. Связанные PDF хранятся отдельно.
- В SQL списки и связи рекомендуется выносить в отдельные таблицы; в JSON использовать массивы.
- Значения enum ниже — начальный словарь, который можно расширять.

## Документ и редакция — `documents`

| Техническое имя | Тип | Описание |
|---|---|---|
| `document_id` | UUID | Уникальный идентификатор конкретной редакции. |
| `document_family_id` | UUID | Объединяет редакции одного документа, например BauNVO. |
| `title` | string | Полное название на языке оригинала. |
| `short_title` | string, nullable | Краткое название или официальное сокращение: HOAI, BauNVO. |
| `document_type` | enum | Тип: `act`, `ordinance`, `municipal_bylaw`, `administrative_provision`, `model_provision`, `certification_manual`, `technical_guidance`, `other`. |
| `official_identifier` | string, nullable | Официальный номер или обозначение акта, если есть. |
| `publication_reference` | string, nullable | Ссылка на официальное издание в текстовом виде, например `BGBl. I S. 132`. |
| `edition_label` | string, nullable | Обозначение версии или выпуска: `2025/1`, `1.3`. Хранится строкой. |
| `text_as_of_date` | date, nullable | Дата, по состоянию на которую приведён текст редакции. |
| `adopted_on` | date, nullable | Дата принятия или подписания документа. |
| `published_on` | date, nullable | Дата официальной публикации. |
| `effective_from` | date, nullable | Дата вступления в силу данной редакции, если установлена. |
| `effective_to` | date, nullable | Последний день действия включительно, если установлен. |
| `validity_status` | enum | `unknown`, `not_yet_effective`, `in_force`, `partially_in_force`, `no_longer_in_force`, `not_applicable`. |
| `validity_checked_at` | datetime, nullable | Когда проверялся статус действия. |
| `validity_notes` | string, nullable | Частичное вступление в силу, переходные положения и другие ограничения. |
| `languages` | string[] | Коды языков BCP 47, например `["de"]` или `["en"]`. |
| `summary` | string, nullable | Краткое описание содержания. |
| `audience_tags` | string[] | Аудитория: `architect`, `engineer`, `developer`, `employer`, `certification_body` и т. п. |
| `subject_tags` | string[] | Темы: `fire_safety`, `structural_safety`, `planning`, `fees`, `lca` и т. п. |
| `scope_notes` | string, nullable | Описательная область применения: виды зданий, работ, исключения. |
| `created_at` | datetime | Время создания записи. |
| `updated_at` | datetime | Время последнего изменения записи. |

`validity_status` не следует автоматически вычислять только из дат: отсутствие `effective_to` не подтверждает, что документ действует.

## Территории — `territories` и `document_territories`

### Справочник `territories`

| Техническое имя | Тип | Описание |
|---|---|---|
| `territory_id` | UUID | Внутренний идентификатор территории. |
| `name` | string | Название территории. |
| `level` | enum | `country`, `state`, `district`, `municipality`, `other`. |
| `parent_territory_id` | UUID, nullable | Родительская территория для построения иерархии. |
| `code_system` | string, nullable | Система кодирования, например `ISO_3166_2` или `DE_AGS`. |
| `code` | string, nullable | Код территории в указанной системе. |

### Связь `document_territories`

| Техническое имя | Тип | Описание |
|---|---|---|
| `document_id` | UUID | Документ, связанный с территорией. |
| `territory_id` | UUID | Территория из справочника. |
| `territory_role` | enum | Роль связи: `jurisdiction`, `intended_coverage`, `referenced`. |
| `coverage_notes` | string, nullable | Исключения и уточнения территориального охвата. |

`jurisdiction` обозначает заявленную территорию действия, `intended_coverage` — территорию, для которой подготовлен, например, типовой документ. Такая связь сама по себе не устанавливает юридическую применимость.

## Организации — `organizations` и `document_organizations`

### Справочник `organizations`

| Техническое имя | Тип | Описание |
|---|---|---|
| `organization_id` | UUID | Идентификатор организации. |
| `name` | string | Полное название органа или организации. |
| `short_name` | string, nullable | Сокращение, например DIBt. |
| `website_url` | string, nullable | Официальный сайт. |

### Связь `document_organizations`

| Техническое имя | Тип | Описание |
|---|---|---|
| `document_id` | UUID | Связанный документ. |
| `organization_id` | UUID | Организация из справочника. |
| `organization_role` | enum | `adopting_authority`, `author`, `publisher`. |

Организацию, на сайте которой скачан PDF, лучше указывать в источнике загрузки: она может не совпадать с издателем или органом, принявшим документ.

## Связи документов — `document_relations`

| Техническое имя | Тип | Описание |
|---|---|---|
| `relation_id` | UUID | Идентификатор связи. |
| `source_document_id` | UUID | Документ, от которого направлена связь. |
| `relation_type` | enum | `amends`, `corrects`, `supersedes`, `annex_to`, `adopts`, `references`, `translation_of`. |
| `target_document_id` | UUID, nullable | Целевой документ, если он уже есть в базе. |
| `target_reference` | string, nullable | Название или официальное обозначение цели, если её нет в базе. |
| `target_locator` | string, nullable | Затронутая часть: статья, параграф, приложение. |
| `relation_effective_from` | date, nullable | Дата начала действия изменения или замены. |
| `notes` | string, nullable | Уточнение характера связи. |

Например, новая редакция `supersedes` предыдущую. Следующая редакция получается обратным запросом — отдельное поле для неё не требуется. Хотя бы одно из `target_document_id` и `target_reference` должно быть заполнено.

## PDF и происхождение файла — `document_files`

| Техническое имя | Тип | Описание |
|---|---|---|
| `file_id` | UUID | Идентификатор файла. |
| `document_id` | UUID | Редакция, представленная в файле. |
| `original_filename` | string | Исходное имя файла. |
| `storage_key` | string | Путь или ключ файла во внутреннем хранилище. |
| `mime_type` | string | Например, `application/pdf`. |
| `file_size_bytes` | integer | Размер файла в байтах. |
| `sha256` | string | Контрольная сумма содержимого для проверки целостности и поиска дубликатов. |
| `page_count` | integer | Количество страниц PDF. |
| `content_extent` | enum | `complete`, `excerpt`, `selected_pages`, `unknown`. |
| `original_page_labels` | string, nullable | Исходная пагинация, например `466, 479, 488`. |
| `content_extent_notes` | string, nullable | Какие части включены или отсутствуют. |
| `source_page_url` | string, nullable | URL страницы публикации. |
| `download_url` | string, nullable | Прямой URL, с которого получен файл. |
| `source_name` | string, nullable | Название сайта или репозитория. |
| `downloaded_at` | datetime, nullable | Фактическое время получения из источника. |
| `imported_at` | datetime | Время добавления файла в систему. |

Если один файл получен из нескольких источников, сведения `source_*`, `download_url` и `downloaded_at` можно вынести в отдельную таблицу `file_sources`.

## Страницы — `file_pages`

| Техническое имя | Тип | Описание |
|---|---|---|
| `file_id` | UUID | Файл, которому принадлежит страница. |
| `page_number` | integer | Номер страницы PDF, начиная с 1. |
| `page_label` | string, nullable | Напечатанный номер страницы, если отличается от номера PDF. |
| `text_representation` | enum | `native_text`, `scan_with_text`, `scan_only`, `mixed`, `blank`, `unknown`. |
| `ocr_required` | boolean, nullable | Нужен ли OCR для основного содержания страницы; `null` — не определено. |

Сводный формат PDF и количество страниц, требующих OCR, можно вычислять по `file_pages`. Это корректно обработает случай Landsberg: одна сканированная страница и две текстовые.

## Запуски обработки — `extraction_runs`

| Техническое имя | Тип | Описание |
|---|---|---|
| `extraction_run_id` | UUID | Идентификатор отдельного запуска извлечения. |
| `file_id` | UUID | Обрабатываемый файл. |
| `extraction_status` | enum | `pending`, `running`, `succeeded`, `partial`, `failed`. |
| `extractor_name` | string | Название инструмента извлечения. |
| `extractor_version` | string | Версия инструмента. |
| `ocr_engine` | string, nullable | Использованный OCR-движок и его версия. |
| `started_at` | datetime | Начало обработки. |
| `completed_at` | datetime, nullable | Завершение обработки. |
| `error_details` | string, nullable | Ошибки и причины частичной обработки. |

## Подтверждение метаданных — `metadata_evidence`

| Техническое имя | Тип | Описание |
|---|---|---|
| `evidence_id` | UUID | Идентификатор подтверждения. |
| `entity_type` | enum | `document`, `document_relation`, `document_territory`, `document_organization`, `file`. |
| `entity_id` | UUID | Запись, к которой относится подтверждение. |
| `field_name` | string | Подтверждаемое поле, например `effective_from`. |
| `source_type` | enum | `pdf`, `web_page`, `filename`, `manual`. |
| `source_file_id` | UUID, nullable | PDF, из которого взято значение. |
| `source_page_number` | integer, nullable | Номер страницы PDF. |
| `source_url` | string, nullable | Внешний источник значения. |
| `source_excerpt` | string, nullable | Короткий фрагмент, подтверждающий значение. |
| `verification_status` | enum | `unverified`, `verified`, `conflicting`. |
| `verified_at` | datetime, nullable | Время проверки. |
| `notes` | string, nullable | Неопределённость, расхождения и пояснения. |

Для SQL-связей с составными ключами `entity_id` потребует отдельного идентификатора записи связи либо адаптации модели подтверждений. Это решение нужно закрепить при реализации физической схемы.

## Минимально обязательные поля при импорте

Для документа:

- `document_id`;
- `document_family_id`;
- `title`;
- `document_type`;
- `languages`.

Для файла:

- `file_id`;
- `document_id`;
- `original_filename`;
- `storage_key`;
- `mime_type`;
- `file_size_bytes`;
- `sha256`;
- `imported_at`.

Остальные сведения заполняются по мере установления; неизвестный источник или дата не должны мешать импорту. Системные поля `created_at` и `updated_at` заполняются автоматически. Файл является рабочим описанием полей, а не готовой SQL-миграцией или формальной JSON Schema.
