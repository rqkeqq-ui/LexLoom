![LexLoom — Paradox Localization Manager](docs/images/lexloom.png)

### Downloaded a mod or a whole collection that’s missing a translation?

I’d planned to spend the evening playing Crusader Kings III. Instead, I kept opening Steam Workshop tabs, looking for a translation for each mod.

That’s why I built LexLoom. It searches for translations across your collection and shows you which lines still need work. If nobody’s translated a mod yet, you can translate the whole thing in LexLoom.

[Download LexLoom](https://github.com/rqkeqq-ui/LexLoom/releases/latest) · [User guide](https://github.com/rqkeqq-ui/LexLoom/blob/main/docs/USER_GUIDE.en.md) · [Русский](https://github.com/rqkeqq-ui/LexLoom/blob/main/docs/README.ru.md)

[Installation](#install) · [Codex and MCP](#mcp) · [Quick translation](#quick) · [For translators](#review) · [Support the project](#support)

**Translate a collection.** Select mods in the library and translate the missing lines. The portable app includes everything you need for this. To have Codex look for translations via MCP, you’ll also need the LexLoom source code and Python 3.12.

<a id="mcp"></a>

## Translate a collection with Codex

MCP lets Codex read your LexLoom library. You don’t need to look up the Workshop link. If several collections match, Codex will ask you to pick one.

1. Download and extract the [LexLoom source code](https://github.com/rqkeqq-ui/LexLoom/archive/refs/heads/main.zip). On Windows with Python 3.12 installed, run `install.bat`, then `run.bat`.
2. Select Crusader Kings III, choose your mods folder and open the library. Make sure your downloads appear there.
3. Open **MCP**, copy the setup prompt and paste it into Codex. Keep Steam passwords and translation API keys out of the chat.
4. Ask Codex to list your mods without making any changes. If the list matches your library, send the prompt below.

<details>
<summary>Example request</summary>

```text
I just downloaded a CK3 mod collection from Steam Workshop. Find it in LexLoom. If several collections match, list their names and ask me which one to use.

Check every installed mod in that collection for an up-to-date Workshop translation in my language. Keep any suitable translations I already have. Show me what you found and wait for my approval before installing missing translations. Ask me if you’re unsure which one fits.

Wait for the downloads to finish, then check what’s still in English. Translate any mods that have no translation. For partially translated mods, fill in only the gaps. Use Codex and preserve existing translations, variables and game markup.

Show me the drafts for review. Once I approve them, apply the translations and ask separately before writing files. Check that the collection is ready to play. Summarize what you installed, what you translated yourself and what still needs my attention.
```

</details>

If Codex loses access after you move the folder, open LexLoom from its new location and copy the setup prompt again.

<a id="quick"></a>

## Translate a mod without Codex

1. Open a mod in your library and select **Find translation**. If you find a suitable match, install it, wait for the download to finish, then check how many lines are still missing.
2. Select **Quick translation** and choose the source and target languages. If a mod is only available in Korean, you can translate it directly into your language without an English version.
3. Choose **Missing only** to keep existing translations. If the author rewrote some lines, review those separately with **Outdated only**.
4. Choose a translation provider. Check the language, model, line count and number of requests. ChatGPT subscriptions and API access have separate billing and usage limits.
5. Select **Start translation**. In the draft, select the lines you want to keep and click **Apply selection**. Click **Write to game** to make the translation available in the game.

<a id="review"></a>

## Check a translation before publishing

![Translation comparison](docs/images/comparison-en.png)

In the first row, `Go to $CITY$` became “В город” (“To the city”). The translation dropped `$CITY$`, so the city’s name won’t appear. The second row still contains the original English. Both entries exist in the file, but both need a closer look.

- **In the editor**, compare each translation with the source. Restore missing variables, check game markup and leave intentionally blank lines empty.
- **In the glossary**, record your preferred names for titles and territories. Use translation memory to find phrases you’ve translated before.
- **To work outside LexLoom**, export XLIFF for a translation editor or JSONL with a prompt for a chat. You can split a large job into parts and import the replies together.
- **After a mod update**, review new lines separately from changed ones. Create a patch to distribute your translation separately. Check your backups before writing files again. You can undo applied translations in the action history.

<a id="install"></a>

## Installation and updates

Extract the entire archive into a new folder. No Python installation is needed. Your translations, settings and history stay in `%LOCALAPPDATA%\ck3loc` on Windows or `~/ck3loc` on Linux and macOS. Keep your existing data folder when upgrading.

| Platform | Archive | Open |
|---|---|---|
| Windows x64 | `CK3LocalizationManager-1.0.0-windows-x86_64.zip` | `CK3LocalizationManager.exe` |
| Linux x64 | `CK3LocalizationManager-1.0.0-linux-x86_64.tar.gz` | `CK3LocalizationManager` |
| macOS 14+ Apple Silicon | `CK3LocalizationManager-1.0.0-darwin-arm64.zip` | `CK3LocalizationManager.app` |

Each archive comes with a `.sha256` file. Linux targets Ubuntu 22.04+ with a graphical desktop. Linux and macOS support is preliminary. No commercial code signature. The macOS app is ad-hoc signed and has not been notarized.

Download updates manually from GitHub. LexLoom does not install them automatically. The optional [Community Database](https://steamcommunity.com/sharedfiles/filedetails/?id=3799038632) is available separately on Steam Workshop. **Leave it disabled in your CK3 playset.**

Interface languages include English, Russian, Spanish, French, German, Simplified Chinese and Korean.

[Report an issue](https://github.com/rqkeqq-ui/LexLoom/issues)

## Free and open source

The app is free and open source under the [GNU GPL v3](LICENSE) (since 0.3.0; earlier versions were MIT). You may use, study, change and share it; modified versions you distribute must stay under the GPL with source code. Translation services may charge separately. This project is not affiliated with Paradox Interactive or Valve. Dependencies retain their [own licenses](docs/THIRD_PARTY_NOTICES.md).


<a id="support"></a>

## Support the project

[Support development](docs/SUPPORT.md) · [User guide](docs/USER_GUIDE.en.md) · [Описание на русском](docs/README.ru.md)

<details>
<summary>New in 1.0.0</summary>

- **CK3 Localization Manager is now LexLoom.** Open your mod library to look for Workshop translations and see which lines are still missing.
- **Translate a collection.** Select mods in the library and translate the missing lines. The portable app includes everything you need for this. To have Codex look for translations via MCP, you’ll also need the LexLoom source code and Python 3.12.
- **Review before writing.** Open the draft, select the translations you want and apply them. Writing to the game is a separate step.

[All releases](https://github.com/rqkeqq-ui/LexLoom/releases)

</details>
