## English

### New in 1.0.0

**Updated packages.** If the previous 1.0.0 build reported a missing LexLoom launcher, download the archive again and extract it to a new folder. On Windows, open `LexLoom.exe`. The app now starts without looking for Python source files. Your translations stay in the existing data folder.

### Redesigned interface and mod library

- **A new workspace.** Open your library, translation search, glossary, API settings and MCP connection from the sidebar. Each mod has a dedicated view for source text, translations, checks and writing files.
- **Seven game profiles.** Choose Crusader Kings III, Hearts of Iron IV, Stellaris, Victoria 3, Imperator: Rome, Europa Universalis IV or Europa Universalis V. LexLoom keeps paths, projects and jobs separate for each game. Compatibility with individual game versions varies by profile.
- **Find unfinished translations.** See how many lines are translated, how many remain and when the mod and translation were last updated. Filter the library and work on several mods together.

### Faster translation and large libraries

- **Fewer requests to web translators.** Short lines used to go out one at a time. Automatic batching now groups up to eight lines per request. Set a custom batch size of up to 30 lines. LexLoom uses smaller groups for longer text to stay within service limits.
- **Parallel batches.** Compatible web translators can process two batches at once. The time saved depends on text length and service limits.
- **Line-by-line checks.** LexLoom checks line boundaries and game variables. If a response is incomplete, it retries in smaller batches.
- **Shared rate limits.** When a web service asks LexLoom to wait, other jobs using that service respect the same pause.
- **Faster library reloads.** LexLoom indexes files and reuses previously parsed data. Refresh one mod after editing it, or rebuild a damaged index without rebuilding your translation database.

### Find collections and existing translations

- **Find a collection without a link.** If the collection is already a playset in your launcher, use MCP to find it by name or select the active playset. Choose between matches when more than one fits.
- **Search an entire playset.** Match installed mods with translations on Steam Workshop. Keep suitable translations and install only the ones you need.
- **Compare before installing.** Open a match to see shared keys, missing entries and lines found only in the translation. LexLoom shows the size of the translation separately from how much of the original it covers.
- **Recheck after downloading.** Recalculate missing lines using installed translations and load order. Translate whole mods where needed and fill only the gaps in the rest.

### Translation via MCP and AI assistants

- **Local MCP server.** Connect a compatible AI client to work with your library from chat. Setup requires the LexLoom source code and Python 3.12. Once connected, you can close the desktop window.
- **One request for a collection.** Ask your assistant to find a playset, locate translations, identify gaps and draft missing lines. In manual mode, you approve installation, application and file writes separately.
- **Translation inbox.** Open the assistant’s replies in LexLoom, compare them with the original and turn them into drafts. Choose which lines to apply.
- **Long-running tasks.** Limit the scope and duration of preauthorized actions, track progress, stop a task and resume after reconnecting.

### Quick translation, web chats and APIs

- **Quick and advanced modes.** Preview the number of selected lines, reusable matches and lines going to the provider. Open the list of keys and files for details.
- **Two ways to save.** In quick mode, **Translate** applies results to the selected project lines. **Save as draft** keeps them for review. Writing to the game is a separate step.
- **Provider settings.** Manage built-in web services, API connections and your own compatible servers in one place. Where supported, choose a model, adjust batch size and check the connection.
- **Translate in your browser.** Preview line counts, text size and the number of archives before exporting. Choose how to split the job, send the files and instructions to an AI web chat, then import the replies.

### For mod authors and translators

- **Compare lines.** View the original and patch side by side to spot missing variables, untranslated text and extra keys.
- **Glossary and translation memory.** Transfer shared and mod-specific terms via CSV. Look up previous translations of repeated phrases and see where they came from.
- **Localization checks.** Jump from an error to the affected line, inspect the markup and run the check again after editing.
- **Steam Workshop publishing.** Prepare a standalone patch, specify dependencies and add a cover and gallery images. Uploading files requires Steam and a configured SteamCMD installation.

### Upgrading to LexLoom

The app and archives are now named **LexLoom**. Extract the entire archive into a new folder. Your translations, settings and history stay in your existing user profile. The desktop app runs without Python.

[Source code for these binaries](https://github.com/rqkeqq-ui/LexLoom/tree/686661d71061a9a5ee2b401d45189c790c71e34e)

| Platform | Archive | Open |
|---|---|---|
| Windows x64 | `LexLoom-1.0.0-windows-x86_64.zip` | `LexLoom.exe` |
| Linux x64 | `LexLoom-1.0.0-linux-x86_64.tar.gz` | `LexLoom` |
| macOS 14+ Apple Silicon | `LexLoom-1.0.0-darwin-arm64.zip` | `LexLoom.app` |

Each archive comes with a `.sha256` file. Linux targets Ubuntu 22.04+ with a graphical desktop. Linux and macOS support is preliminary. No commercial code signature. The macOS app is ad-hoc signed and has not been notarized.

Interface languages include English, Russian, Spanish, French, German, Simplified Chinese and Korean.

Download updates manually from GitHub. LexLoom does not install them automatically. The optional [Community Database](https://steamcommunity.com/sharedfiles/filedetails/?id=3799038632) is available separately on Steam Workshop. **Leave it disabled in your CK3 playset.**

## Русский

### Новое в 1.0.0

**Обновлённые сборки.** Если при запуске 1.0.0 появлялась ошибка «Не найден запускатель LexLoom», скачайте архив заново и распакуйте в новую папку. В Windows откройте `LexLoom.exe`. Приложение больше не ищет исходные файлы Python при запуске. Переводы сохраняются в прежней папке данных.

### Новый интерфейс и библиотека модов

- **Полностью переработали интерфейс.** Библиотека, поиск переводов, глоссарий, настройки API и подключение MCP теперь доступны из бокового меню. В карточке мода собраны оригинал, перевод, проверка строк и запись в игру.
- **Добавили семь игровых профилей.** Crusader Kings III, Hearts of Iron IV, Stellaris, Victoria 3, Imperator: Rome, Europa Universalis IV и V. Для каждой игры LexLoom отдельно хранит пути, проекты и задания. Совместимость с конкретной версией игры зависит от профиля.
- **В библиотеке стало проще найти незавершённый перевод.** Видно, сколько строк уже переведено, сколько осталось и когда обновлялись мод и перевод. Можно отобрать нужные моды и работать с ними вместе.

### Скорость перевода и работа с большими библиотеками

- **Меньше запросов к веб-переводчикам.** Раньше короткие строки приходилось отправлять по одной. Теперь в автоматическом режиме LexLoom объединяет до восьми строк в запрос. Размер пакета можно настроить вручную, максимум — 30 строк. Длинные тексты делятся на меньшие группы с учётом ограничений сервиса.
- **Параллельная обработка пакетов.** Для совместимых веб-переводчиков можно отправлять два пакета одновременно. Выигрыш во времени зависит от длины текста и ограничений сервиса.
- **Проверка ответов по строкам.** LexLoom проверяет границы строк и игровые переменные. Если сервис вернул неполный ответ, программа повторяет запрос меньшими частями.
- **Общая пауза при ограничении запросов.** Если веб-сервис просит подождать, другие задания для этого сервиса тоже учитывают паузу.
- **Повторное открытие библиотеки.** LexLoom сохраняет индекс файлов и использует уже разобранные данные. После правки одного мода можно обновить его отдельно. При повреждении индекс можно перестроить отдельно от базы переводов.

### Поиск коллекций и готовых переводов

- **Поиск коллекции без ссылки.** Если коллекция уже собрана в игровом наборе лаунчера, через MCP можно найти её по названию или выбрать активный набор. При нескольких совпадениях можно уточнить, с каким работать.
- **Поиск русификаторов для всего набора.** LexLoom сопоставляет установленные моды с переводами в Мастерской Steam. Можно оставить подходящие переводы и установить только недостающие.
- **Сравнение до установки.** Откройте найденный перевод, чтобы увидеть общие ключи, пропуски и строки, которых нет в оригинале. Размер файла русификатора и реальное покрытие показываются отдельно.
- **Проверка после загрузки.** Пересчитайте оставшиеся строки с учётом установленных переводов и порядка загрузки. Для мода без перевода можно подготовить полный перевод, для остальных — только пропуски.

### Перевод через MCP и нейросети

- **Локальный сервер MCP.** Подключите совместимый ИИ-клиент, чтобы работать с библиотекой из чата. Для подключения нужны исходники LexLoom и Python 3.12. После настройки окно программы можно закрыть.
- **Задание на всю коллекцию.** Попросите нейросеть найти игровой набор, подобрать переводы, проверить пропуски и подготовить черновики. В ручном режиме установка, применение и запись согласуются отдельно.
- **Входящие переводы.** Ответы агента можно открыть в LexLoom, сравнить с оригиналом и превратить в черновики. Вы сами выбираете, какие строки применить.
- **Длительные поручения.** Для заранее разрешённых действий можно ограничить область задания и срок доступа, посмотреть ход работы, остановить выполнение и продолжить после переподключения.

### Быстрый перевод, веб-чаты и API

- **Быстрый и расширенный режимы.** Перед запуском видно, сколько строк выбрано, сколько найдено готовых совпадений и сколько уйдёт переводчику. Можно открыть список ключей и файлов.
- **Два варианта сохранения.** В быстром режиме «Перевести» применяет результат к выбранным строкам проекта. «В черновик» оставляет его на проверку. Запись в игру выполняется отдельно.
- **Настройки переводчиков.** В одном разделе собраны встроенные веб-сервисы, подключения по API и собственные совместимые серверы. Для доступных сервисов можно выбрать модель, настроить размер пакета и проверить подключение.
- **Перевод в браузере.** При экспорте задания LexLoom показывает число строк, объём текста и количество архивов. Выберите способ разделения, отправьте файлы с инструкцией в веб-чат нейросети и импортируйте ответы обратно.

### Для авторов модов и локализаторов

- **Сопоставление строк.** Откройте оригинал и патч рядом, найдите пропущенные переменные, совпадения с исходным текстом и лишние ключи.
- **Глоссарий и память переводов.** Общие термины и термины отдельного мода можно переносить через CSV. Для повторяющихся фраз можно посмотреть варианты перевода и источник.
- **Проверка локализации.** Из списка ошибок можно перейти к проблемной строке, проверить разметку и повторно выполнить проверку после правки.
- **Публикация в Мастерской Steam.** Подготовьте отдельный патч, укажите зависимости, добавьте обложку и изображения галереи. Для отправки файлов нужны Steam и настроенный SteamCMD.

### Переход на LexLoom

Приложение и архивы теперь называются **LexLoom**. Распакуйте архив целиком в новую папку. Переводы, настройки и история остаются в прежнем профиле пользователя. Для обычной работы с приложением Python не нужен.

[Точные исходники сборки](https://github.com/rqkeqq-ui/LexLoom/tree/686661d71061a9a5ee2b401d45189c790c71e34e)

| Платформа | Архив | Что открыть |
|---|---|---|
| Windows x64 | `LexLoom-1.0.0-windows-x86_64.zip` | `LexLoom.exe` |
| Linux x64 | `LexLoom-1.0.0-linux-x86_64.tar.gz` | `LexLoom` |
| macOS 14+ Apple Silicon | `LexLoom-1.0.0-darwin-arm64.zip` | `LexLoom.app` |

К каждому архиву приложен файл `.sha256`. Для Linux нужна графическая среда, ориентир — Ubuntu 22.04 и новее. Поддержка Linux и macOS предварительная. Коммерческой подписи нет. У приложения для macOS локальная подпись ad-hoc, нотарификацию Apple оно не проходило.

Языки интерфейса — русский, английский, испанский, французский, немецкий, упрощённый китайский и корейский.

Обновления скачиваются с GitHub вручную. LexLoom не устанавливает их автоматически. Дополнительная [Community Database](https://steamcommunity.com/sharedfiles/filedetails/?id=3799038632) доступна отдельно в Мастерской Steam. **Не включайте её в игровой набор CK3.**
