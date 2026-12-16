![LexLoom — Paradox Localization Manager](docs/images/lexloom.png)

<p align="center">Interface · English · Русский · Deutsch · Español · Français · 简体中文 · 한국어</p>

<p align="center">Games · Crusader Kings III · Hearts of Iron IV · Stellaris · Victoria 3<br>Imperator: Rome · Europa Universalis IV · Europa Universalis V</p>

<p align="center"><a href="https://github.com/rqkeqq-ui/LexLoom/releases/latest"><img src="docs/images/en/download.png" alt="Download" width="144"></a> <a href="docs/USER_GUIDE.en.md"><img src="docs/images/en/guide.png" alt="User guide" width="140"></a> <a href="docs/README.ru.md"><img src="docs/images/en/lang.png" alt="Русский" width="102"></a></p>

### Downloaded a mod or a whole collection that’s missing a translation?

I’d planned to spend the evening playing Crusader Kings III. Instead, I kept opening Steam Workshop tabs, looking for a translation for each mod.

That’s why I built LexLoom. It searches for translations across your collection and shows you which lines still need work. If nobody’s translated a mod yet, you can translate the whole thing in LexLoom.

<details>
<summary>Contents</summary>

- [Installation](#install)
- [Collections](#library)
- [MCP](#mcp)
- [Quick translation](#quick)
- [Web chat](#web)
- [API](#api)
- [Localization](#review)
- [Steam Workshop](#workshop)
- [Support](#support)

</details>

Double-click a mod in the library and select **Quick translation**. Before you send any text, you’ll see how many lines are left and the estimated number of requests.

![Find VIET Events in the library, open the mod overview and preview Quick translation](docs/images/en/tour.gif)

<a id="library"></a>

## Find collections and existing translations

![Installed mods, search and sorting by remaining lines](docs/images/en/library.png)

- **Find a collection without a link.** If the collection is already a playset in your launcher, use MCP to find it by name or select the active playset. Choose between matches when more than one fits.
- **Search an entire playset.** Match installed mods with translations on Steam Workshop. Keep suitable translations and install only the ones you need.
- **Compare before installing.** Open a match to see shared keys, missing entries and lines found only in the translation. LexLoom shows the size of the translation separately from how much of the original it covers.
- **Recheck after downloading.** Recalculate missing lines using installed translations and load order. Translate whole mods where needed and fill only the gaps in the rest.

![Find collections and existing translations](docs/images/en/hub.png)

<a id="mcp"></a>

## Translate a collection via MCP

Connect a compatible AI client to find a playset, look for translations and draft missing lines for the whole collection from chat.

1. Download and extract the [LexLoom source code](https://github.com/rqkeqq-ui/LexLoom/archive/refs/heads/main.zip). On Windows with Python 3.12 installed, run `install.bat`, then `run.bat`.
2. Select Crusader Kings III, choose your mods folder and open the library. Make sure your downloads appear there.
3. Open **MCP**, copy the setup prompt and paste it into your chat. Keep Steam passwords and translation API keys out of the chat.
4. Ask your assistant to list your mods without making any changes. If the list matches your library, send the prompt below.

![MCP](docs/images/en/mcp.png)

<details>
<summary>Example request</summary>

```text
I just downloaded a CK3 mod collection from Steam Workshop. Find it in LexLoom. If several collections match, list their names and ask me which one to use.

Check every installed mod in that collection for an up-to-date Workshop translation in my language. Keep any suitable translations I already have. Show me what you found and wait for my approval before installing missing translations. Ask me if you’re unsure which one fits.

Wait for the downloads to finish, then check what’s still in English. Translate any mods that have no translation. For partially translated mods, fill in only the gaps. Preserve existing translations, variables and game markup.

Show me the drafts for review. Once I approve them, apply the translations and ask separately before writing files. Check that the collection is ready to play. Summarize what you installed, what you translated yourself and what still needs my attention.
```

</details>

If your client loses access after you move the folder, open LexLoom from its new location and copy the setup prompt again.

<details>
<summary><b>Inbox and long-running tasks</b></summary>

- **Translation inbox.** Open the assistant’s replies in LexLoom, compare them with the original and turn them into drafts. Choose which lines to apply.
- **Long-running tasks.** Limit the scope and duration of preauthorized actions, track progress, stop a task and resume after reconnecting.

</details>

<a id="quick"></a>

## Quick translation

1. Open a mod in your library and select **Find translation**. If you find a suitable match, install it, wait for the download to finish, then check how many lines are still missing.
2. Select **Quick translation** and choose the source and target languages. If a mod is only available in Korean, you can translate it directly into your language without an English version.

![Quick translation](docs/images/en/mod.png)

3. Choose **Missing only** to keep existing translations. If the author rewrote some lines, review those separately with **Outdated only**.
4. Choose a translation provider. Check the language, model, line count and number of requests. ChatGPT subscriptions and API access have separate billing and usage limits.

![Quick translation](docs/images/en/quick.png)

Choose a built-in web translator that works without a key. Select **Save as draft** to review the result or **Translate** to apply it to the project. Writing to the game is a separate step.

<details>
<summary><b>Faster translation and large libraries</b></summary>

- **Fewer requests to web translators.** Short lines used to go out one at a time. Automatic batching now groups up to eight lines per request. Set a custom batch size of up to 30 lines. LexLoom uses smaller groups for longer text to stay within service limits.
- **Parallel batches.** Compatible web translators can process two batches at once. The time saved depends on text length and service limits.
- **Line-by-line checks.** LexLoom checks line boundaries and game variables. If a response is incomplete, it retries in smaller batches.
- **Shared rate limits.** When a web service asks LexLoom to wait, other jobs using that service respect the same pause.
- **Faster library reloads.** LexLoom indexes files and reuses previously parsed data. Refresh one mod after editing it, or rebuild a damaged index without rebuilding your translation database.

</details>

<a id="web"></a>

## AI chat in your browser

Select **Export job…**, choose JSONL and set the size of each part. Send the files and instructions to your web chat. Save the replies and bring them back with **Import results…**. File exchange requires no API key.

![AI chat in your browser](docs/images/en/export.png)

<a id="api"></a>

## APIs and custom models

In **API settings**, select Google Cloud Translation, DeepL or Yandex Translate and add your key. For your own OpenAI-compatible server, enter its URL and model. ChatGPT subscriptions and API usage are billed separately.

![APIs and custom models](docs/images/en/api.png)

<a id="review"></a>

## Check a translation before publishing

![Translation comparison](docs/images/en/comparison-dark.png)

In the first row, `Go to $CITY$` became “В город” (“To the city”). The translation dropped `$CITY$`, so the city’s name won’t appear. The second row still contains the original English. Both entries exist in the file, but both need a closer look.

![Strings](docs/images/en/editor-dark.png)

- **In the editor**, compare each translation with the source. Restore missing variables, check game markup and leave intentionally blank lines empty.
- **In the glossary**, record your preferred names for titles and territories. Use translation memory to find phrases you’ve translated before.
- **To work outside LexLoom**, export XLIFF for a translation editor or JSONL with a prompt for a chat. You can split a large job into parts and import the replies together.
- **After a mod update**, review new lines separately from changed ones. Create a patch to distribute your translation separately. Check your backups before writing files again. You can undo applied translations in the action history.

![Glossary](docs/images/en/glossary-dark.png)

**Localization checks.** Jump from an error to the affected line, inspect the markup and run the check again after editing.

![Diagnostics](docs/images/en/checks-dark.png)

<a id="workshop"></a>

## Publish a translation on Steam Workshop

![Workshop](docs/images/en/publish.png)

Once your translation is ready, open the mod and select **Prepare publication…**. Add a cover, write descriptions in multiple languages, set the original mod as a dependency and choose game versions.

![Steam Workshop](docs/images/en/publication.png)

For your first upload, configure SteamCMD and sign in to Steam. Open **Preview**, check the page and select **Publish on Steam…**. Choose visibility, confirm you have the rights to the material and approve the upload.

**Updating an existing translation?** Enter your Workshop item ID. The action changes to **Update on Steam…**, so you can keep the same link and subscribers.

<a id="install"></a>

## Installation and updates

<details>
<summary><b>Redesigned interface and mod library</b></summary>

- **A new workspace.** Open your library, translation search, glossary, API settings and MCP connection from the sidebar. Each mod has a dedicated view for source text, translations, checks and writing files.
- **Seven game profiles.** Choose Crusader Kings III, Hearts of Iron IV, Stellaris, Victoria 3, Imperator: Rome, Europa Universalis IV or Europa Universalis V. LexLoom keeps paths, projects and jobs separate for each game. Compatibility with individual game versions varies by profile.
- **Find unfinished translations.** See how many lines are translated, how many remain and when the mod and translation were last updated. Filter the library and work on several mods together.

</details>

Extract the entire archive into a new folder. No Python installation is needed. Your translations, settings and history stay in `%LOCALAPPDATA%\ck3loc` on Windows or `~/ck3loc` on Linux and macOS. Keep your existing data folder when upgrading.

| Platform | Archive | Open |
|---|---|---|
| Windows x64 | `LexLoom-1.0.2-windows-x86_64.zip` | `CK3LocalizationManager.exe` |
| Linux x64 | `LexLoom-1.0.2-linux-x86_64.tar.gz` | `CK3LocalizationManager` |
| macOS 14+ Apple Silicon | `LexLoom-1.0.2-darwin-arm64.zip` | `CK3LocalizationManager.app` |

Each archive comes with a `.sha256` file. Linux targets Ubuntu 22.04+ with a graphical desktop. Linux and macOS support is preliminary. No commercial code signature. The macOS app is ad-hoc signed and has not been notarized.

Download updates manually from GitHub. LexLoom does not install them automatically. The optional [Community Database](https://steamcommunity.com/sharedfiles/filedetails/?id=3799038632) is available separately on Steam Workshop. **Leave it disabled in your CK3 playset.**


[Report an issue](https://github.com/rqkeqq-ui/LexLoom/issues)

## Free and open source

The app is free and open source under the [GNU GPL v3](LICENSE) (since 0.3.0; earlier versions were MIT). You may use, study, change and share it; modified versions you distribute must stay under the GPL with source code. Translation services may charge separately. This project is not affiliated with Paradox Interactive or Valve. Dependencies retain their [own licenses](docs/THIRD_PARTY_NOTICES.md).


<a id="support"></a>

## Support the project

[Support development](docs/SUPPORT.md) · [User guide](docs/USER_GUIDE.en.md) · [Описание на русском](docs/README.ru.md)

<details>
<summary>New in 1.0.0</summary>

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

[All releases](https://github.com/rqkeqq-ui/LexLoom/releases)

</details>
