# How to translate Paradox mods with LexLoom

Find a translation on Steam Workshop or translate a mod with AI. Start with one Crusader Kings III mod in the desktop app. You can translate the entire mod or just the events added in an update.

[Download LexLoom](https://github.com/rqkeqq-ui/LexLoom/releases/latest) · [Steam guide with screenshots](https://steamcommunity.com/sharedfiles/filedetails/?id=3856067885) · [Website](https://rqke.ru/lexloom/en/) · [Русский](USER_GUIDE.ru.md)

## How to translate a CK3 mod

1. Extract the entire archive, launch LexLoom and select **Crusader Kings III**. Set your target language and open a mod in the library.
2. Select **Find translation → Search Steam**. If you find a match, subscribe, wait for Steam to finish downloading and refresh the library.
3. Select **Quick translation → Missing only**. Check the languages, provider, line count and estimated requests. Choose **Save as draft**.
4. Compare the draft with the original, apply the lines you want and select **Write to game**. If you created a separate patch, load it after the original in your playset. Open the event in game.

For example, the Spanish translation of `Go to $CITY$` is `Ir a $CITY$`. LexLoom checks that the variable stays intact so the game can insert the city name.

[CK3 walkthrough](https://rqke.ru/lexloom/en/ck3/) · [Translate with ChatGPT](#chat) · [After a mod update](#update)

## Other Paradox game profiles

[Hearts of Iron IV (HOI4)](https://rqke.ru/lexloom/en/guide/#hoi4) · [Stellaris](https://rqke.ru/lexloom/en/guide/#stellaris) · [Victoria 3 (Vic3)](https://rqke.ru/lexloom/en/guide/#vic3) · [Imperator: Rome](https://rqke.ru/lexloom/en/guide/#imperator) · [Europa Universalis IV (EU4)](https://rqke.ru/lexloom/en/guide/#eu4) · [Europa Universalis V (EU5)](https://rqke.ru/lexloom/en/guide/#eu5)

Follow your game's link for localization folders and examples. Each profile keeps its projects separate. Features vary by game and version.

## Install and start

[Download LexLoom](https://github.com/rqkeqq-ui/LexLoom/releases/latest) for your system and extract the **entire archive into a new folder**. No Python installation is needed. Check the release page for the exact file to open in your version.

| Platform | Archive ending | Open |
|---|---|---|
| Windows x64 | `-windows-x86_64.zip` | `CK3LocalizationManager.exe` |
| Linux x64 | `-linux-x86_64.tar.gz` | `CK3LocalizationManager` |
| macOS 14+ Apple Silicon | `-darwin-arm64.zip` | `CK3LocalizationManager.app` |

On macOS you can move the app to Applications. Linux requires a graphical desktop and the system graphics libraries. Check the release notes for platform requirements. Current builds have no commercial publisher signature; macOS is not notarized. Intel Macs do not have a native build in this release.

On first launch, choose the interface language and the language you want to translate mods into. You can change them independently in Settings. The interface supports English, Russian, German, French, Spanish, Simplified Chinese and Korean.

## Find your mods

Click **Scan library**. If nothing appears, set the Steam installation folder in Settings and scan again. Steam must have finished downloading your subscriptions.

The library shows translation coverage and filters for missing or incomplete translations. Double-click a mod to open its overview, strings, changes and diagnostics. Separate translation mods can supply text when they are installed and detected.

## Quick translation in CK3

Open a mod and choose **Quick translation**. Check the selection, matches and outgoing rows. The translation method shows the service and its category. For an LLM, select the model to edit it for this job. Use **Back** to return to the plan.

**Translate** starts the job and applies the complete result to this project. Choose **Save as draft** to review results before applying them. If the job stops early, check the saved work in history. Writing to the game is a separate action. Stopping cannot recover quota or charges for requests already sent.

<a id="chat"></a>

## How to translate mods with ChatGPT without an API key

Choose JSONL for an AI chat. LexLoom prepares the translation instructions to send with your files. You can use ChatGPT or another chat that accepts files.

1. Open a mod and click **Export job…**. Choose JSONL, XLIFF or CK3 YML, then select which rows to include.
2. Split by key count, number of archives or source characters. Press Enter to update the preview after typing a number. Check each part and review the instructions.
3. Choose **Create ZIP** and select a folder. Send the archives and the accompanying `…_PROMPT.txt` to your chat service. When splitting by key count, you can also export individual files with their instructions.
4. Import returned ZIPs or individual files into the mod. Check the preview and create a draft. Apply selected rows, then write to the game when ready.

This workflow needs no API key. A chat provider may impose usage limits or charge for access.

## Translate using an API

**Free translators.** Desktop requests group up to eight short rows by default. Turn grouping off for single rows. If a service changes their order or boundaries, LexLoom retries in smaller groups and the request count can increase. In advanced settings, grouping allows two concurrent requests for Bing Translator, Google Translate Web, Yandex Translate and Alibaba Translate. Direct Google Translate processes one request at a time. Service limits still apply. Wait before resuming a paused job.

Minimize a translation to continue using the library. Open the translations menu in the bottom right to see progress, stop a task or reopen its results. Keep LexLoom running.

**With an API key:** select a provider in Settings and save its key. Supported integrations include Google Cloud Translation, DeepL, Yandex and OpenAI-compatible services. Keys use the operating system's keyring; translation providers have their own pricing and limits. The fields in **Extra settings for LLMs and Yandex** (OpenAI-compatible URL and model, Yandex folder ID) apply to every translation.

**DeepSeek, Mistral, OpenRouter, your own or a local AI:** in **Settings → Extra settings for LLMs and Yandex** choose an **OpenAI-compatible API service**: OpenAI, DeepSeek, Mistral, OpenRouter, LM Studio, Ollama, llama.cpp or "Custom address". The choice fills in the URL and a default model. **Load models** asks the service for its model list; the chosen model is put into the field. Save a cloud service key under "LLM (OpenAI-compatible API)", then choose that translator in the translation window. One key is shared by all services of this translator, so replace it when you switch services. A local server (for example `http://127.0.0.1:8888/v1`) needs no key. Requests to `127.0.0.1` and `localhost` always go directly, never through a proxy. Error messages name the address the request went to. If a model returns an empty answer or refuses dark scenes (violence, intimate scenes), those are the model's safety filters: choose a model with milder filters.

**Speed and rate limits:** in the translation window, **Maximum rows per request** sets the batch size, **Parallel requests** (1–8) how many batches are sent at once, and **Pause between requests** the wait between groups of requests. For free plans keep one request and a pause of a few seconds; for a local server or a paid API you can raise the number of requests. **Stop** starts no new requests and keeps finished answers.

**ChatGPT subscription (preview):** choose "ChatGPT · subscription" and click **Sign in with ChatGPT** in the translation window or in Settings. Sign-in opens in your browser; the app never asks for your password. Pick a model from the list OpenAI returns for your account. Translation requires a paid ChatGPT plan: without one, sign-in still works but OpenAI does not allow plan usage. Sign in again in your browser if prompted.

Hover over a setting or its question mark for help. The selected translator receives source text and context when you start the job. The quick translation progress bar counts processed rows. Choose the draft option to review replacements before applying them.

## Review and write

In **Strings**, select a row to compare the source and translation. Edit the target, check the game-token indicator and save. The glossary helps keep terms consistent across mods.

Choose where to write:

- **Inside the mod:** the app adds its own localization files to the original mod's folder. Original author files are preserved.
- **Separate patch mod:** the app creates a local translation mod. Add that patch to your playset and load it after its source mod.

The separate translation patch is different from the Community Database: the patch is used in game; the database stays out of the playset. Always review machine translations and test the result in game.

<a id="update"></a>

## After a mod update

Scan again and open **Changes** to see new or changed source text. Translate the affected strings. If Steam removed files previously created by this app, choose **Check and restore** on the mod's overview. Recovery depends on the app's saved translation data; it cannot recover work that was never stored there.

## Update the application

Download and extract the new release into a new folder. Close the old app before starting the new one. Your translations, history and settings live separately from the program files:

- Windows: `%LOCALAPPDATA%/ck3loc`
- Linux/macOS: `~/ck3loc`

Keep a backup of this data folder. API keys remain in the system keyring. Do not share your data folder or logs publicly without reviewing their contents.

## Add the optional Community Database

1. Open [the official project database on Steam Workshop](https://steamcommunity.com/sharedfiles/filedetails/?id=3799038632).
2. Click **Subscribe** in Steam and wait for the files to download.
3. In the startup reminder, click **Check download**, or check Community Database in Settings.

**Keep the database disabled in your CK3 playset.** LexLoom reads the glossary directly from the Workshop folder. Check Settings to see the terms available for your language pair.

You can choose **Continue without the database**. To hide the reminder, select **Do not show this at startup again**; it can be re-enabled in Settings.

## Running LexLoom from source

On Windows open `run.bat`. Select a game and folders during setup. Use the top bar to switch games. The folders page saves a directory containing individual mod folders. A dash means the count is pending. **F5** rechecks files. **Ctrl+Shift+F** searches keys, source text and translations in mods already read.

Double-click a mod, open the rows tab and select a line. **Ctrl+Enter** saves an edit in the database. Writing game files is a separate action. **Esc** takes you back. To undo, open the translation history from the bottom bar, select an operation, inspect changes and review the selection before confirming. Database undo leaves game files unchanged. Job results remain available after uninstalling a mod.

The CK3 profile reads v4 and the recognized v5 schema in place. Other games have separate storage and currently support browsing and manual editing. Compatibility with specific game versions is still under review.

Run `python -m ck3loc library --game ck3` for the library. The **MCP** page includes the local server configuration and a connection check. A connected client can read game texts, history, glossary entries and translation memory. Use a trusted client. The `--folder` option limits mod discovery only. Game history remains accessible.

For a draft you can review first, request `finish=review`. The MCP queue defaults to `finish=apply`, which applies translations to the project after you approve the plan. Use `finish=write` only when you also want to write game files.

## Steam Workshop from the Windows source build

Open Settings and use the Steam sign-in button at the top right. Install SteamCMD from this dialog or select a signed copy. Enter the password and Steam Guard code only in LexLoom when prompted. Steam may remember the device.

For CK3, apply your own translations to the project and open publication preparation on the mod card. The editor and preview both offer local package creation and direct Steam publication. New items default to private. Updates reuse the last locally saved visibility when available. Check the account, permissions, ID, cover, title, language and visibility before confirming.

Open the translations hub and select your publications to view locally linked items and request Steam statistics. Updating visibility in LexLoom resends the package. Open the Steam page to change visibility alone or add required items. The original dependency checkbox controls the mod descriptor. The linked glossary is optional for players and must stay out of playsets.

For MCP, inspect `publication_preview`, then use `workshop_request` with the original mod ID and, for updates, the existing `item`. Review the request under **MCP → Steam Workshop** in LexLoom. A pending request expires in 30 minutes. Use `workshop_status` with the returned `request_id` for the receipt or `workshop_cancel` to withdraw a pending request. Check Steam before retrying an unconfirmed upload. Never pass Steam credentials through MCP.

## Local mods and custom folders

Open Settings → **CK3 local mods folder**. Choose the `mod` directory containing your mods and launcher `.mod` files, then click **Rescan library**. **Automatic** restores the detected location. Windows uses your actual Documents location, including redirected folders. Steam is optional for local mods.

The library combines Workshop and local mods, marked `[Workshop]` or `[Local]`. Launcher `.mod` links can point to mods outside this directory. Generated translation patches and the Community Database are not treated as source mods. Separate copies keep separate translation histories. Moving a local mod creates a new library identity; the old history remains saved. This does not add automatic playset management.

## Updates and terminology

The app checks GitHub for stable releases in the background. **Update** opens the release page for manual download; extract the complete archive into a new folder. **Next time** reminds you on the next launch. **Skip this version** hides only that version. Settings → **Check for updates** can show skipped releases too. Your translation data is stored separately from the executable.

Shared terminology is supplied by the optional Community Database subscription on Steam Workshop, not bundled with the application. Select your translation language in Settings to view that pair. Terms are suggestions that need context and grammatical adaptation. Only relevant terms are included in translation prompts, with a size limit. Your edits take priority over community updates. Workshop is optional; its downloaded data is refreshed when you scan.

## Drafts, undo and translation history

**Draft workflow.** Select lines, check the plan and choose **Save as draft**. Review the results, apply the selected lines and select **Write to game**.

**Translate selected lines.** On the **Strings** tab select lines with Ctrl/Shift and choose **Export selected…** or **Translate selected…**. Export scopes include missing only, missing and outdated, outdated only, selected rows and all rows; formats are JSONL, XLIFF and CK3 YML. The export is a ZIP archive plus one prompt file; **Split into parts** divides a large job into a chosen number of ZIPs or by lines per archive and shows their sizes before saving. **Import translation from file…** accepts several ZIPs or files at once or drag-and-drop; order and names do not matter, and missing archives can be imported later. The preview shows source, current and new text: additions are checked, replacements only when you check them.

**Translating in the app.** The dialog shows lines, provider, account/model and request count before anything is sent. "Reuse CK3 vanilla" and "Reuse translation memory" show what will be reused; **Translate again** sends the selected lines to the provider. **Translate 10 sample rows** gives a quick trial. Choose **Save as draft** to review results. **Stop** sends no new requests and keeps finished answers. Quota or charges for requests already sent are not refunded. For a ChatGPT plan choose "ChatGPT · subscription" as the translator and click **Sign in with ChatGPT** right in the window (or in Settings). Sign-in opens in your browser; the app never asks for your password. After signing in, pick a model from the list your account offers. This integration is a preview.

**Action history** on the mod card: continue a stopped job without re-requesting finished lines, **Discard task** to drop unapplied drafts, or **Undo application**. Undo restores text, status and origin; lines you edited later are kept and shown as conflicts. Write to the game again to update game files. Closing a running job offers Continue in background, Stop and save draft, or Go back; after a restart the app reminds you of unfinished jobs.

**Translation origin** is stored separately from review status: LLM, service (Google/DeepL/Yandex), manual, CK3 vanilla, mod author, other mod or unknown. See the column and filter on **Strings**, the breakdown on the mod overview and the library tooltip. "Fully filled" means every line has text, not that it is correct; reviewed lines and unreviewed service translations are counted next to it.

**Machine translation is always visible and replaceable.** Translations by Google, Bing, Yandex, DeepL and Alibaba (including the free ones) are marked "Machine translation": in the **Translation origin** column and filter on **Strings**, in the translation breakdown on the mod card and in the library tooltip. Replace it with an AI translation in three ways:

- **by file:** **Export a job for an AI…** → "Unreviewed machine translation". The export holds the current translation next to the source, in the same code markers, so the AI can translate again or correct it. Import the result and check the replacements in the preview (**All filtered results** checks them all);
- **directly:** **Translate: Google, Bing, AI…** → "Unreviewed machine translation" with an AI translator (ChatGPT, OpenAI-compatible). **Translate again** is turned on automatically so memory does not return the same machine translation;
- **for many mods:** in the "Translate all mods with no translation…" wizard enable **Also replace unreviewed machine translation** — mods fully translated by machine are listed too.

Lines you have reviewed are not included. To keep a machine translation, mark the line as reviewed.

**Remove service translations…** removes only the unreviewed Google, DeepL and Yandex results you select. LLM, manual, reviewed, author and unknown translations are kept. Nothing is selected initially; "Also remove from manager-owned game files" rebuilds only the app's own files, with backups. The removed variant is not reused from memory in that project. Undo it in **Action history**.

**Bulk translation.** "Translate all mods with no translation…" opens immediately and reads your library in the background with a progress bar; it sends and writes nothing by itself. Choose mods (Local/Workshop) and lines, export for an LLM as ZIP archives (one folder per mod, one prompt for the whole job), translate all selected mods in one window with a common **Stop**, import many files or a whole results folder, and **Write selected translations to the game…** with the file list and the option to exclude mods. Mods whose translation is applied but not yet written stay in the list.

**Restore.** If Steam deleted files created by the app, the mod card shows "… saved in the database; translation files are missing" and **Restore translation**. Files are not recreated automatically.

**Community Database.** Settings and Glossary show its state, version, term count and terms for the current language pair. "Refresh from installed database" re-reads data Steam has already downloaded; it does not download anything. Archive-only mods are reported with a notice and do not block scanning.

**Glossary** opens immediately and loads terms in the background. **CK3 mod folders** on the library screen opens a menu with the local mods folder and every Steam Workshop folder found.

## Need help?

Report problems in [GitHub Issues](https://github.com/rqkeqq-ui/LexLoom/issues). Include your operating system, app version, what you tried and the error message. Never include API keys. If a folder cannot be detected, check the configured Steam path first.
