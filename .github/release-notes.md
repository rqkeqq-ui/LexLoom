## English

### New in 1.1.1

**Check what CK3 can load.** Open **Library → Details → Compare files** in the CK3 log banner. LexLoom checks the launch configuration against the localization files and the last error log. The summary shows affected keys with hash collisions and keys without a usable translation. **Empty source** is a subset of missing translations. Filter by issue or search for a key to see the conflicting key or the mod and file where available. An older log is marked. **100% indexed** describes the library, and in-game results still depend on the load order and engine.

**Fix all** opens a preview for the matching launcher playset. Check the mods, output destinations, keys, local matches, model and batch count. **Apply and write** uses a signed-in Codex CLI (ChatGPT subscription, GPT-6 Luna) for the remaining text and writes active project translations to the listed destinations. This may use subscription quota. Back up your work before writing directly into Workshop mods. Steam updates can replace local files. Hash collisions and missing source text still need manual investigation.

- For English → Russian in CK3, the regular translation queue now detects likely English sentences even if the Russian file differs from the original. It checks reused text too. Names, mixed-language strings and short labels can still require review.
- In MCP, use `group=remaining` and explicitly request `finish=write` for game files. LexLoom can write previously applied translations without sending them to the model again. Use `ck3_game_coverage` after writing. The default `finish=apply` updates the library only.
- Fixed discovery of Workshop translations containing author build manifests, output paths masked by other Workshop mods, and malformed CK3 escapes in generated text. Project IDs, history and existing queues are preserved.

### Install or update

Extract the entire archive into a new folder. Open the file listed below. No Python installation is needed. Projects, translations, settings and history remain in your existing user data folder (`%LOCALAPPDATA%\ck3loc` on Windows or `~/ck3loc` on Linux and macOS, unless you set `CK3LOC_DATA`). No project conversion is required.

| Platform | Archive | Open |
|---|---|---|
| Windows x64 | `LexLoom-1.1.1-windows-x86_64.zip` | `CK3LocalizationManager.exe` |
| Linux x64 | `LexLoom-1.1.1-linux-x86_64.tar.gz` | `CK3LocalizationManager` |
| macOS 14+ Apple Silicon | `LexLoom-1.1.1-darwin-arm64.zip` | `CK3LocalizationManager.app` |

Each archive has a separate `.sha256` checksum. Linux (Ubuntu 22.04+ with a graphical desktop) and macOS support is preliminary. No commercial code signature. The macOS app is ad-hoc signed and has not been notarized.

The interface supports English, Russian, Spanish, French, German, Simplified Chinese and Korean. Download updates manually from GitHub. LexLoom does not install them automatically.

The optional [Community Database](https://steamcommunity.com/sharedfiles/filedetails/?id=3799038632) is a separate Steam Workshop download. **Keep it disabled in your CK3 playset.**

## Русский

### Новое в 1.1.1

**Проверка запуска CK3.** В библиотеке на панели журнала CK3 нажмите **Подробнее → Сверить файлы**. LexLoom сопоставит конфигурацию запуска, файлы локализации и последний журнал ошибок. Сводка показывает ключи с конфликтами хешей и ключи без доступного перевода. **Пустой оригинал** входит в число отсутствующих переводов. Выберите тип проблемы или найдите ключ, чтобы увидеть вторую сторону конфликта либо мод и путь к файлу, если они известны. Старый журнал помечается отдельно. **100% в индексе** относится к библиотеке. На результат в игре влияют порядок загрузки и движок.

**Исправить всё** открывает предпросмотр для соответствующего набора лаунчера. Проверьте моды, места записи, ключи, локальные совпадения, модель и количество пакетов. **Применить и записать** переводит остаток через Codex CLI с авторизацией ChatGPT и моделью GPT-6 Luna, затем записывает активные переводы проектов по указанным назначениям. Расходуется лимит подписки. Перед прямой записью в моды Workshop сохраните резервную копию. Steam может заменить локальные файлы при обновлении. Конфликты хешей и отсутствие исходного текста требуют ручной проверки.

- При переводе CK3 с английского на русский обычная очередь распознаёт вероятные английские предложения, даже если текст в русском файле отличается от оригинала. Проверяются и повторно используемые переводы. Имена, смешанный текст и короткие подписи могут требовать проверки.
- В MCP используйте `group=remaining` и явно запросите `finish=write` для записи в игру. Ранее применённые переводы можно записать без повторной отправки модели. После записи выполните `ck3_game_coverage`. По умолчанию `finish=apply` обновляет только библиотеку.
- Исправлены обнаружение русификаторов Workshop с манифестом авторской сборки, перекрытие путей выходных файлов другими модами Workshop и некорректное экранирование в создаваемом тексте CK3. Идентификаторы проектов, история и существующие очереди сохраняются.

### Установка и обновление

Распакуйте архив целиком в новую папку. Откройте файл из таблицы. Устанавливать Python не нужно. Проекты, переводы, настройки и история остаются в прежней папке пользовательских данных (`%LOCALAPPDATA%\ck3loc` на Windows или `~/ck3loc` на Linux и macOS, если не задана переменная `CK3LOC_DATA`). Конвертация проектов не требуется.

| Платформа | Архив | Что открыть |
|---|---|---|
| Windows x64 | `LexLoom-1.1.1-windows-x86_64.zip` | `CK3LocalizationManager.exe` |
| Linux x64 | `LexLoom-1.1.1-linux-x86_64.tar.gz` | `CK3LocalizationManager` |
| macOS 14+ Apple Silicon | `LexLoom-1.1.1-darwin-arm64.zip` | `CK3LocalizationManager.app` |

Для каждого архива приложена контрольная сумма `.sha256`. Поддержка Linux (Ubuntu 22.04+ с графическим рабочим столом) и macOS предварительная. Коммерческой подписи нет. На macOS используется локальная подпись ad hoc, нотариализация не проводилась.

Интерфейс доступен на русском, английском, испанском, французском, немецком, упрощённом китайском и корейском. Обновления скачиваются вручную с GitHub. LexLoom не устанавливает их автоматически.

Необязательная [Community Database](https://steamcommunity.com/sharedfiles/filedetails/?id=3799038632) скачивается отдельно из Steam Workshop. **Не включайте её в плейсете CK3.**
