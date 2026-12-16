## English

### New in 1.0.2

**Check the glossary before sending text to a model.** If the library shows **3 → 2** under Remaining, three lines still need work and the glossary has a suggestion for one. The second number is an estimate after glossary reuse. Translation memory and game strings can reduce the outbound count further. A suggestion does not change your project or prove that a translation is active in the game.

#### From the library

1. Select the mods you want. With no selection, the batch covers enabled originals in the current list. Choose a playset to limit sources to enabled mods. A linked translation contributes to coverage when it loads after the original.
2. Click **Use glossary** beside search (the book icon on smaller screens) to preview local matches without a translation request. For a combined run, open the normal translation plan and choose a provider. Glossary reuse is on by default. You can turn it off for this plan.
3. Compare the glossary, memory and game counts with the number going to the provider. Hover over the glossary count for a mod to see its sources. Click **Show lines and files** to compare the original, current translation, suggestion and source.
4. Review the plan before starting. Local matches go to drafts. Only the remaining lines go to the provider. For external files, **Export + Drafts** exports the remainder and saves local suggestions as drafts. Review the drafts, apply selected lines to the project, then write game files separately.

Mod-specific and global glossary entries use exact source text. Automatic matches from other mods require both the same key and the same original. Conflicting translations, placeholders and broken game tokens are excluded. LexLoom checks the plan again before starting. If a change affects the plan, refresh the preview.

#### From an MCP client such as Codex

1. Use `collection_report` to compare `remaining`, `glossary` and `after_glossary`. For a playset, pass `playset_id` and `playset_revision` together using the values from `collection_members`.
2. Run `translation_preview` with the selected `ids`, `group="remaining"` and `provider="external_llm"`. Use `provider="glossary"` for local suggestions only. Set `use_glossary=false` to skip glossary reuse or `use_memory=false` to disable translation memory independently.
3. Inspect `donors` per project and the overall `outbound` count. `reused` already includes `glossary`. Large plans return counts and a `plan_id` for paging. Use `plan_rows` with `include_reused=true` to review all suggestions.
4. For an external model, read ordinary `plan_rows` pages and return only those rows via `agent_submit` in batches of up to 100. Preserve IDs, keys and tokens. Use offsets from the outbound pages, never from the full preview. If all selected lines are local, submit `rows=[]` at `offset=0`.
5. Check the combined result with `agent_review` or open the MCP inbox in LexLoom. Create drafts, review and apply the chosen lines, then write separately. Automated assignments with glossary matches pause at draft review. Recreate older previews after updating.

#### Workshop

In **Search results**, the **Workshop** button next to a mod opens the original, even when the group is collapsed or empty. Each translation keeps its own link. Click **Mod**, **Total** or **Remaining** in the translation search table to sort. Click again to reverse the order. The selected mod stays selected. Rows with equal values keep their relative order.

After an interrupted Steam subscription request, LexLoom briefly rechecks whether the worker is still running. If the result is unknown, check your subscriptions before retrying. The status check never resends the request.

### Install or update

Extract the entire archive into a new folder. Open the file listed below. No Python installation is needed. Projects, translations, settings and history remain in your existing user data folder (`%LOCALAPPDATA%\ck3loc` on Windows or `~/ck3loc` on Linux and macOS, unless you set `CK3LOC_DATA`). No project conversion is required.

| Platform | Archive | Open |
|---|---|---|
| Windows x64 | `LexLoom-1.0.2-windows-x86_64.zip` | `CK3LocalizationManager.exe` |
| Linux x64 | `LexLoom-1.0.2-linux-x86_64.tar.gz` | `CK3LocalizationManager` |
| macOS 14+ Apple Silicon | `LexLoom-1.0.2-darwin-arm64.zip` | `CK3LocalizationManager.app` |

Each archive has a separate `.sha256` checksum. Linux (Ubuntu 22.04+ with a graphical desktop) and macOS support is preliminary. No commercial code signature. The macOS app is ad-hoc signed and has not been notarized.

The interface supports English, Russian, Spanish, French, German, Simplified Chinese and Korean. Download updates manually from GitHub. LexLoom does not install them automatically.

The optional [Community Database](https://steamcommunity.com/sharedfiles/filedetails/?id=3799038632) is a separate Steam Workshop download. **Keep it disabled in your CK3 playset.**

## Русский

### Новое в 1.0.2

**Сначала проверьте глоссарий, затем отправляйте текст модели.** Если в библиотеке в столбце «Осталось» показано **3 → 2**, работы требуют три строки, для одной из них есть предложение из глоссария. Второе число показывает прогноз после подстановки. Память переводов и строки игры могут дополнительно сократить объём отправки. Само предложение не меняет проект и не гарантирует, что перевод уже действует в игре.

#### Как пользоваться в библиотеке

1. Отметьте нужные моды. Если ничего не отмечено, в массовый план попадут включённые оригиналы из текущего списка. Выберите плейсет, чтобы ограничить источники включёнными модами. Связанный русификатор учитывается в покрытии, когда загружается после оригинала.
2. Нажмите **«По глоссарию»** возле поиска (значок книги в узком окне), чтобы посмотреть только локальные совпадения без запроса к переводчику. Для совместного перевода откройте обычный план и выберите провайдера. Глоссарий включён по умолчанию. Его можно отключить для этого плана.
3. Сравните счётчики глоссария, памяти и строк игры с числом **«К отправке»**. Наведите указатель на число в столбце «Глоссарий», чтобы увидеть источники для мода. Нажмите **«Показать строки и файлы»**, чтобы сравнить оригинал, текущий перевод, предложение и источник.
4. Проверьте план перед запуском. Локальные совпадения попадут в черновики. Провайдер получит только остаток. Для внешней LLM кнопка **«Экспорт + Черновики»** выгружает остаток и сохраняет локальные предложения в черновиках. Проверьте их, примените выбранные строки к проекту и отдельно запишите файлы игры.

Для записей глоссария мода и общего глоссария нужен точный исходный текст. Для автоматического подбора из других модов должны совпасть и ключ, и оригинал. Противоречивые варианты, заглушки и переводы с повреждёнными игровыми кодами исключаются. Перед запуском LexLoom повторно проверяет план. Если данные изменились и это влияет на план, обновите предпросмотр.

#### Как пользоваться через MCP, например в Codex

1. Вызовите `collection_report`. Сравните текущий остаток `remaining`, число совпадений `glossary` и прогноз `after_glossary`. Для плейсета передайте вместе `playset_id` и `playset_revision` из `collection_members`.
2. Запустите `translation_preview` с выбранными `ids`, `group="remaining"` и `provider="external_llm"`. Для одних локальных предложений используйте `provider="glossary"`. Параметр `use_glossary=false` отключает глоссарий, а `use_memory=false` отдельно отключает память переводов.
3. Проверьте источники `donors` по проектам и общее число строк к отправке `outbound`. Счётчик `reused` уже включает `glossary`. Для больших планов возвращаются счётчики и `plan_id` для постраничного просмотра. Полный предпросмотр доступен через `plan_rows` с `include_reused=true`.
4. Для внешней модели читайте обычные страницы `plan_rows` и возвращайте только эти строки через `agent_submit` порциями до 100 строк. Сохраняйте ID, ключи и игровые коды. Значение `offset` берите из страниц для отправки. Нумерация полного предпросмотра отличается. Если все выбранные строки нашлись локально, передайте `rows=[]` при `offset=0`.
5. Проверьте общий результат через `agent_review` или откройте **«MCP → Входящие MCP»** в LexLoom. Создайте черновики, проверьте и примените выбранные строки, затем отдельно запишите файлы. Автоматические поручения с совпадениями из глоссария останавливаются на проверке черновика. После обновления создайте старые планы заново.

#### Русификаторы

В **«Результатах подбора»** кнопка **Workshop** напротив названия мода открывает оригинал, даже если группа свёрнута или переводов нет. У каждого русификатора остаётся своя ссылка. Нажмите **«Мод»**, **«Всего»** или **«Осталось»** в таблице поиска, чтобы отсортировать список. Повторный клик меняет направление. Выбранный мод сохраняется. Строки с одинаковыми значениями остаются в прежнем порядке.

После обрыва запроса на подписку в Steam LexLoom повторно проверяет, работает ли ещё процесс. Если результат неизвестен, проверьте подписки перед повторной попыткой. Проверка статуса не отправляет запрос на подписку повторно.

### Установка и обновление

Распакуйте архив целиком в новую папку. Откройте файл из таблицы. Устанавливать Python не нужно. Проекты, переводы, настройки и история остаются в прежней папке пользовательских данных (`%LOCALAPPDATA%\ck3loc` на Windows или `~/ck3loc` на Linux и macOS, если не задана переменная `CK3LOC_DATA`). Конвертация проектов не требуется.

| Платформа | Архив | Что открыть |
|---|---|---|
| Windows x64 | `LexLoom-1.0.2-windows-x86_64.zip` | `CK3LocalizationManager.exe` |
| Linux x64 | `LexLoom-1.0.2-linux-x86_64.tar.gz` | `CK3LocalizationManager` |
| macOS 14+ Apple Silicon | `LexLoom-1.0.2-darwin-arm64.zip` | `CK3LocalizationManager.app` |

Для каждого архива приложена контрольная сумма `.sha256`. Поддержка Linux (Ubuntu 22.04+ с графическим рабочим столом) и macOS предварительная. Коммерческой подписи нет. На macOS используется локальная подпись ad hoc, нотариализация не проводилась.

Интерфейс доступен на русском, английском, испанском, французском, немецком, упрощённом китайском и корейском. Обновления скачиваются вручную с GitHub. LexLoom не устанавливает их автоматически.

Необязательная [Community Database](https://steamcommunity.com/sharedfiles/filedetails/?id=3799038632) скачивается отдельно из Steam Workshop. **Не включайте её в плейсете CK3.**
