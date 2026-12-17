## English

### New in 1.1.0

**Translate a collection and apply it in LexLoom.** Reconnect your MCP client and ask it to translate all mods for the selected game. Check the game, languages, mod list, local matches, model, batch limits and finish mode in the preview. With `finish=apply`, approving the plan also authorizes applying the completed queue to the library. You no longer have to open each draft. To get game files in the same run, explicitly select `finish=write` when approving the initial estimate. The worker writes active project translations to the previewed destinations and skips completed projects on retry.

- LexLoom rechecks the plan and glossary, protects manual and reviewed work and records an undo action for each affected project. Check **MCP → Translation queue** for the applied count. Use project history to undo. If the plan changed, application stops and the returned text stays in the queue.
- To inspect the suggestions first, ask for **drafts only**. New MCP queues use automatic application by default. For review before application, set `finish=review`. Existing queues keep their original mode. No earlier inbox items are automatically applied. The update adds local queue and application records without resetting project IDs or history.
- The glossary, translation memory, matching drafts and repeated descriptions can reduce the text sent to the model. LLM results from MCP retain their origin. Adjust batch size, parallel requests and token limits in the MCP queue settings. The portable app includes the `--translation-worker` command for clients that can run local commands. Codex subscription use requires a signed-in Codex CLI.
- The worker starts requests faster when Windows has sufficient available commit memory. It isolates rejected lines, retries storage contention without rerunning the model and can reconstruct game markers on small retries. CK3 numbered icons, dynamic localization references and supported split scope expressions are protected.

**Performance test on Windows.** With GPT-6 Luna via Codex, 4,000 short synthetic English-to-Russian lines and a limit of 40 processes, the same 50-line batches took 92.03 seconds instead of 132.30 seconds (**1.44× throughput**). With 100-line batches the run took 83.09 seconds (**1.59×** compared with the original 50-line run). Reported input fell from 1,063,812 to 583,734 tokens (45% less). All 4,000 lines passed technical checks in each run. These are individual runs of the translation worker. Longer events, provider limits and available memory affect real collections.

**Coming from 1.0.1?** In the library, select your mods and click **Use glossary** to compare local suggestions with the original text before spending tokens. Automatic matches from other mods require both the key and the original text to match. Conflicting translations are excluded. In MCP, compare `remaining`, `glossary` and `after_glossary` in `collection_report`, then check the final outbound count in the preview. In Workshop search, click column headings to sort or use **Workshop** in a result group to open the original mod.

**Library status during indexing.** While LexLoom checks installed translations, mods with unresolved coverage show **Checking…**. The remaining count and colored bar appear once the check finishes. An installed translation can already cover the missing lines.

### Install or update

Extract the entire archive into a new folder. Open the file listed below. No Python installation is needed. Projects, translations, settings and history remain in your existing user data folder (`%LOCALAPPDATA%\ck3loc` on Windows or `~/ck3loc` on Linux and macOS, unless you set `CK3LOC_DATA`). No project conversion is required.

| Platform | Archive | Open |
|---|---|---|
| Windows x64 | `LexLoom-1.1.0-windows-x86_64.zip` | `CK3LocalizationManager.exe` |
| Linux x64 | `LexLoom-1.1.0-linux-x86_64.tar.gz` | `CK3LocalizationManager` |
| macOS 14+ Apple Silicon | `LexLoom-1.1.0-darwin-arm64.zip` | `CK3LocalizationManager.app` |

Each archive has a separate `.sha256` checksum. Linux (Ubuntu 22.04+ with a graphical desktop) and macOS support is preliminary. No commercial code signature. The macOS app is ad-hoc signed and has not been notarized.

The interface supports English, Russian, Spanish, French, German, Simplified Chinese and Korean. Download updates manually from GitHub. LexLoom does not install them automatically.

The optional [Community Database](https://steamcommunity.com/sharedfiles/filedetails/?id=3799038632) is a separate Steam Workshop download. **Keep it disabled in your CK3 playset.**

## Русский

### Новое в 1.1.0

**Перевод всей коллекции с применением в LexLoom.** Переподключите MCP-клиент и попросите его перевести все моды выбранной игры. Проверьте в предпросмотре игру, языки, список модов, локальные совпадения, модель, ограничения пакетов и способ завершения. В режиме `finish=apply` вы вместе с запуском разрешаете применить готовую очередь в библиотеке. Открывать каждый черновик больше не нужно. Чтобы сразу получить игровые файлы, явно выберите `finish=write` при подтверждении начального расчёта. Исполнитель запишет активные переводы проектов по указанным в плане назначениям и при повторе пропустит уже записанные проекты.

- LexLoom повторно сверяет план и глоссарий, защищает ручные и проверенные переводы и сохраняет действие для отмены в каждом затронутом проекте. Счётчик «Применено» виден в разделе **MCP → Очередь переводов**. Для отмены откройте историю проекта. Если план изменился, применение остановится, а полученные тексты останутся в очереди.
- Чтобы сначала проверить предложения, попросите **только черновики**. Новые очереди MCP по умолчанию применяют переводы автоматически. Для проверки до применения задайте `finish=review`. У старых очередей сохраняется исходный режим. Старые входящие автоматически не применяются. Обновление добавляет локальные записи очереди и применения с сохранением идентификаторов проектов и истории.
- Глоссарий, память переводов, подходящие черновики и повторяющиеся описания помогают уменьшить объём текста для модели. Результаты LLM через MCP сохраняют своё происхождение. Размер пакетов, число параллельных запросов и лимиты токенов настраиваются в очереди MCP. В сборку включена команда `--translation-worker` для клиентов, которые могут выполнять локальные команды. Для работы по подписке Codex нужен вход в Codex CLI.
- При достаточном запасе памяти Windows исполнитель быстрее запускает запросы. Он отдельно обрабатывает отклонённые строки, при занятой базе повторяет сохранение без нового вызова модели и умеет восстанавливать игровые маркеры в небольших повторных пакетах. Защищены нумерованные иконки CK3, динамические ссылки локализации и поддерживаемые фрагменты выражений игрового скрипта.

**Замер в Windows.** На 4 000 коротких синтетических строк с английского на русский через GPT-6 Luna в Codex при лимите 40 процессов одинаковые пакеты по 50 строк заняли 92,03 секунды вместо 132,30 (**в 1,44 раза быстрее**). С пакетами по 100 строк перевод занял 83,09 секунды (**в 1,59 раза быстрее** исходного прогона по 50 строк). По отчёту Codex расход входных токенов снизился с 1 063 812 до 583 734 (на 45%). Во всех прогонах техническую проверку прошли все 4 000 строк. Это отдельные замеры исполнителя. На реальных коллекциях результат зависит от длины событий, ограничений сервиса и доступной памяти.

**Если вы обновляетесь с 1.0.1.** В библиотеке выделите моды и нажмите **По глоссарию**, чтобы сравнить локальные предложения с оригиналом до расхода токенов. Для автоматического заимствования из другого мода должны совпасть и ключ, и исходный текст. Противоречивые варианты исключаются. В MCP сравните `remaining`, `glossary` и `after_glossary` в отчёте `collection_report`, затем проверьте итоговое число строк для модели в предпросмотре. В русификаторах нажмите на заголовок столбца для сортировки или на **Workshop** в группе результатов, чтобы открыть оригинальный мод.

**Статус при индексации.** Пока LexLoom сопоставляет установленные русификаторы, у модов с ещё неясным покрытием отображается **Проверка…**. Остаток и цветная полоска появятся после проверки. Недостающие строки могут уже быть переведены в другом моде.

### Установка и обновление

Распакуйте архив целиком в новую папку. Откройте файл из таблицы. Устанавливать Python не нужно. Проекты, переводы, настройки и история остаются в прежней папке пользовательских данных (`%LOCALAPPDATA%\ck3loc` на Windows или `~/ck3loc` на Linux и macOS, если не задана переменная `CK3LOC_DATA`). Конвертация проектов не требуется.

| Платформа | Архив | Что открыть |
|---|---|---|
| Windows x64 | `LexLoom-1.1.0-windows-x86_64.zip` | `CK3LocalizationManager.exe` |
| Linux x64 | `LexLoom-1.1.0-linux-x86_64.tar.gz` | `CK3LocalizationManager` |
| macOS 14+ Apple Silicon | `LexLoom-1.1.0-darwin-arm64.zip` | `CK3LocalizationManager.app` |

Для каждого архива приложена контрольная сумма `.sha256`. Поддержка Linux (Ubuntu 22.04+ с графическим рабочим столом) и macOS предварительная. Коммерческой подписи нет. На macOS используется локальная подпись ad hoc, нотариализация не проводилась.

Интерфейс доступен на русском, английском, испанском, французском, немецком, упрощённом китайском и корейском. Обновления скачиваются вручную с GitHub. LexLoom не устанавливает их автоматически.

Необязательная [Community Database](https://steamcommunity.com/sharedfiles/filedetails/?id=3799038632) скачивается отдельно из Steam Workshop. **Не включайте её в плейсете CK3.**
