## English

### New in 1.0.1

**Workshop search was about 14× faster in our CK3 comparison.** The same seven mods took 73.2 seconds through Steam Community and 5.2 seconds through Steamworks. Before we added the fallback ID search, a separate 127-mod run took 85.7 seconds without a rate-limit response. Results depend on Steam, its cache and your connection.

- **Search without an API key.** On Windows x64, start Steam and open **Russian patches → Mods to search**. With a supported CK3 installation, LexLoom reads results and dependencies through Steamworks. If the client is unavailable, it uses Steam Community. The progress line shows the search method and any wait before a retry.
- **Resume after closing.** Completed checks and links stay available beyond 24 hours. An interrupted search resumes in the same game, language pair and playset. Pause keeps the queue paused. Stop clears the queue and keeps the results. Use **Update → Refresh dates** to check known items or **Search again** to repeat the search.
- **Find renamed translations.** If the title search finds nothing, LexLoom also searches for the original Workshop ID and verifies the dependency. Earlier empty title-only checks can be searched again.
- **See what will be installed.** Click **Select matches** to expand the selected groups. Blue marks your choices. Green shows a subscription or installation with a separate status for each. Check the compatibility and date warnings before subscribing. Increasing the allowed age gap keeps newer matches eligible.
- **See downloads and coverage.** The library and translation list detect new Workshop downloads without a manual reindex. When an installed translation has a different title, LexLoom can use a confirmed Steam dependency and matching keys. It counts only usable lines and respects manual links and exclusions.
- **Open the original mod.** Use **Workshop** in the original’s card. Each translation keeps its own link. **Refresh QR code** remains visible after a Steam sign-in code expires.

### Install or update

Extract the entire archive into a new folder. Open the file listed below. No Python installation is needed. The launcher filename has changed since 1.0.0. Projects, translations, settings and history remain in your existing user data folder. No project conversion is required.

| Platform | Archive | Open |
|---|---|---|
| Windows x64 | `LexLoom-1.0.1-windows-x86_64.zip` | `CK3LocalizationManager.exe` |
| Linux x64 | `LexLoom-1.0.1-linux-x86_64.tar.gz` | `CK3LocalizationManager` |
| macOS 14+ Apple Silicon | `LexLoom-1.0.1-darwin-arm64.zip` | `CK3LocalizationManager.app` |

Each archive has a separate `.sha256` checksum. Linux (Ubuntu 22.04+ with a graphical desktop) and macOS support is preliminary. No commercial code signature. The macOS app is ad-hoc signed and has not been notarized.

The interface supports English, Russian, Spanish, French, German, Simplified Chinese and Korean. Download updates manually from GitHub. LexLoom does not install them automatically.

The optional [Community Database](https://steamcommunity.com/sharedfiles/filedetails/?id=3799038632) is a separate Steam Workshop download. **Keep it disabled in your CK3 playset.**

## Русский

### Новое в 1.0.1

**Поиск русификаторов для CK3 в нашем тесте ускорился примерно в 14 раз.** На одних и тех же семи модах поиск через Steam Community занял 73,2 секунды, через Steamworks — 5,2 секунды. До добавления запасного поиска по ID в отдельном тесте 127 модов проверены за 85,7 секунды без срабатывания лимита. Скорость зависит от работы Steam, его кэша и соединения.

- **Поиск без API-ключа.** В Windows x64 запустите Steam и откройте **«Русификаторы → Искать для модов»**. При совместимой установке CK3 LexLoom получает результаты и зависимости через Steamworks. Если клиент недоступен, поиск продолжится через Steam Community. В строке прогресса видны способ поиска и время ожидания до повтора.
- **Продолжение после закрытия.** Проверенные моды и ссылки сохраняются дольше суток. Прерванный поиск продолжится для той же игры, языковой пары и плейсета. Ручная пауза сохраняется. Кнопка «Остановить» очищает очередь и оставляет результаты. В меню **«Обновить»** выберите **«Обновить даты»** для известных переводов или **«Искать заново»** для повторного поиска.
- **Поиск переводов с другим названием.** Если по названию ничего не найдено, LexLoom дополнительно ищет по ID оригинала и проверяет зависимость. Прежние пустые результаты поиска только по названию доступны для повторной проверки.
- **Проверка перед подпиской.** Кнопка **«Выбрать подходящие»** раскрывает выбранные группы. Синим отмечены выбранные переводы, зелёным — подписки и установленные переводы с разными подписями. Перед подпиской проверьте дату и предупреждения о совместимости. При увеличении допустимого отставания свежие переводы остаются в подборе.
- **Загрузки и подсчёт строк.** Библиотека и список русификаторов замечают новые загрузки Workshop без ручной переиндексации. Если название перевода отличается, LexLoom учитывает подтверждённую зависимость Steam и совпадение ключей. В зачёт идут только пригодные строки. Ручные связи и исключения сохраняются.
- **Ссылка на оригинал.** Кнопка **Workshop** в карточке оригинала открывает страницу самого мода. У каждого перевода остаётся своя ссылка. После истечения кода входа в Steam доступна кнопка **«Обновить QR-код»**.

### Установка и обновление

Распакуйте архив целиком в новую папку. Откройте файл из таблицы. Устанавливать Python не нужно. Имя запускаемого файла изменилось по сравнению с 1.0.0. Проекты, переводы, настройки и история остаются в прежней папке пользовательских данных. Конвертация проектов не требуется.

| Платформа | Архив | Что открыть |
|---|---|---|
| Windows x64 | `LexLoom-1.0.1-windows-x86_64.zip` | `CK3LocalizationManager.exe` |
| Linux x64 | `LexLoom-1.0.1-linux-x86_64.tar.gz` | `CK3LocalizationManager` |
| macOS 14+ Apple Silicon | `LexLoom-1.0.1-darwin-arm64.zip` | `CK3LocalizationManager.app` |

Для каждого архива приложена контрольная сумма `.sha256`. Поддержка Linux (Ubuntu 22.04+ с графическим рабочим столом) и macOS предварительная. Коммерческой подписи нет. На macOS используется локальная подпись ad hoc, нотариализация не проводилась.

Интерфейс доступен на русском, английском, испанском, французском, немецком, упрощённом китайском и корейском. Обновления скачиваются вручную с GitHub. LexLoom не устанавливает их автоматически.

Необязательная [Community Database](https://steamcommunity.com/sharedfiles/filedetails/?id=3799038632) скачивается отдельно из Steam Workshop. **Не включайте её в плейсете CK3.**
