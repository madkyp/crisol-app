<p align="center"><img src="data/dev.madky.Crisol.svg" width="112" alt="Crisol icon"></p>

# 錬 Crisol

[![tests](https://github.com/madkyp/crisol-app/actions/workflows/tests.yml/badge.svg)](https://github.com/madkyp/crisol-app/actions/workflows/tests.yml)
![Version 0.5.0](https://img.shields.io/badge/version-0.5.0-informational)
![Status: alpha](https://img.shields.io/badge/status-alpha-orange)
![License: MIT](https://img.shields.io/badge/license-MIT-blue)
![Arch / CachyOS](https://img.shields.io/badge/Arch%20%2F%20CachyOS-Hyprland-1793d1)
![GTK4 + libadwaita](https://img.shields.io/badge/GTK4-libadwaita-4a86cf)
![Nexus Mods](https://img.shields.io/badge/source-Nexus%20Mods-e0703a)
[![Works with Umbral](https://img.shields.io/badge/works%20with-Umbral-8fb0ff)](https://github.com/madkyp/umbral-project)

**Crisol manages mods for Steam and [Umbral](https://github.com/madkyp/umbral-project) games on Arch Linux and CachyOS.** Search Nexus Mods or import an archive, choose which mods load together, and preview the files that will change before you play.

Built with GTK 4 and libadwaita. The interface supports English and Spanish, with light, dark and system themes.

> **Alpha software.** Keep a separate backup of important saves before testing a new mod setup. Read the [disclaimer](#-disclaimer) before playing online.

![Crisol 0.5.0 in compact view with four example mods, two file conflicts and one pending change](screenshots/workspace-0.5.png)

*Version 0.5.0 with sample data. Northern Skies wins two file conflicts. Detailed Maps is disabled in the profile, and the change is waiting to be applied.*

## Install on Arch Linux or CachyOS

**This README describes the 0.5.0 source tree.** Check the tag on the [latest GitHub release](https://github.com/madkyp/crisol-app/releases/latest) before downloading. If the release is older, build from source for the features shown here.

### Build the package from source

Install Git and the Arch build tools if needed. Run `makepkg` as your regular user.

```sh
sudo pacman -S --needed base-devel git
git clone https://github.com/madkyp/crisol-app.git
cd crisol-app
makepkg -si
pacman -Q crisol
```

### Install a published package

Download the release asset ending in `.pkg.tar.zst`. From the download directory, substitute the exact filename in the command below.

```sh
sudo pacman -U ./crisol-VERSION-RELEASE-any.pkg.tar.zst
```

Both methods use pacman. Run `crisol` or open **Crisol** from your application menu. Install the optional `protontricks` package if you want to configure Steam prefixes from Crisol.

## Install your first mod

1. **Open a game.** Use **Show all** if it is missing. Check the Nexus domain and game type in **Game settings**.
2. **Choose a source.** To import a local archive, open **Installed** and press **Ctrl+I**. For Nexus downloads, add your [personal API key](https://www.nexusmods.com/users/myaccount?tab=api%20access) in **Preferences → Nexus Mods** and register Crisol for `nxm://` links. Preferences shows where the key is stored.
3. **Check the requirements.** Open **Technical details and launch options** for loader instructions. Under **Tools → Mods**, review dependencies before installing them.
4. **Apply the profile.** Close the game, choose **View changes** to inspect the plan, then **Apply changes** and confirm. For Mod Engine 3, Crisol writes a launch profile. Use **Play with mods** to launch it.

To play without the applied mods, choose **Return to original game** or **Disable ME3 mods**. Your installed mods remain available in Crisol.

> **Elden Ring on Linux:** If ME3 cannot find Proton, choose an installed version in Steam → Properties → Compatibility.

## Working with profiles

The sidebar opens favorites, recent games, downloads, updates and activity. In the library, switch between three cover sizes or use the list view. Choose a folder for future downloads in Preferences. Existing archives stay where they are.

In **Installed**, use Ctrl or Shift to select multiple mods. Right-click a mod to assign a category, add a divider or lock its position. Grouping by category changes the display only. Turn grouping off before dragging mods into a new load order.

| Shortcut | Action |
|---|---|
| Ctrl+K | Search the library by game or installed mod name |
| Ctrl+F / Ctrl+I | Filter installed mods / import an archive |
| Ctrl+A | Select visible mods in the installed list |
| Ctrl+Z / Ctrl+Y | Undo / redo profile edits in this session |
| Ctrl+Enter | Preview changes and confirm before applying |
| Ctrl+D | Open downloads |
| F5 / Esc | Refresh the current view / cancel selection or go back |

### Which recovery option should I use?

| Situation | What to do |
|---|---|
| I changed the order or toggled the wrong mod | Use **Undo** before applying or switching profiles. Either action resets the edit history. |
| An update broke a mod, or I removed one | Open **Tools → Versions**, compare a saved version with your current setup, restore it and apply the changes. Mark known working snapshots **Stable**. |
| I want the mods used with a save | Open **Tools → Saves** and compare the linked profile. If its snapshot still exists, you can restore the mods separately from the save. |
| The game crashes | Use **Tools → Diagnostics** to inspect log matches or test groups of mods in a temporary profile. Use a test save. The isolation tool assumes a single reproducible fault. |
| Crisol closed while changing game files | Close the game and reopen Crisol. Keep the hidden `.crisol-*` directories until recovery finishes. |

**Proton settings:** Tools → Proton can inspect the prefix and launch options. Only install components required by a mod. Close processes using the prefix first. Crisol copies the entire prefix before making changes. Restoring a prefix also replaces the saves and settings inside it.

<details>
<summary>More screenshots from earlier versions (Spanish interface)</summary>

| Library | Game page: mods and Mod Engine 3 |
|---|---|
| ![Library](screenshots/library.png) | ![Elden Ring, installed mods](screenshots/installed.png) |
| **Search Nexus Mods** | **Mod details and files** |
| ![Elden Ring, mod search](screenshots/search.png) | ![The Convergence](screenshots/mod.png) |
| **Nexus collections** | **A collection's mods, installed in order** |
| ![Elden Ring collections](screenshots/collections.png) | ![Elden Essentials](screenshots/collection.png) |
| **Mod loader check** (Tainted Grail: BepInEx suggested from Nexus) | **FOMOD installer wizard** |
| ![Mod loader check](screenshots/loader.png) | ![FOMOD wizard](screenshots/fomod.png) |

</details>

---

## ✨ Features

### 📚 Library
- Detects installed **Steam** games (every library in `libraryfolders.vdf`) and **Umbral** games (`~/.config/umbral/config.json`), with the covers Steam and Umbral already have on disk (when Steam has no portrait cover cached, the official one is fetched once from Steam's CDN; landscape images are shown whole over a blurred backdrop instead of being cropped).
- Links each game to its Nexus Mods page automatically (and lets you fix it when the name differs, e.g. *Lords of the Fallen (2023)*). Use **Show all** to include games without a Nexus match.

### 🔎 Search and download
- Nexus Mods search per game: relevance, most downloaded, top endorsed, recently updated, newest — with images, author, version, downloads and the mod's requirements and files.
- **Premium accounts** download directly. **Free accounts** start the download on the website (*Slow download*) and the browser hands the `nxm://` link to Crisol, which downloads it, checks available size and MD5 metadata, extracts it (zip, 7z, rar…) and installs it. Archives downloaded by hand can be imported too.
- Open **Downloads** to pause, resume, prioritize or cancel transfers and inspect recent results. Interrupted transfers resume when the server supports range requests.
- **FOMOD installers** (the options wizard many Nexus mods ship): steps, groups, required / recommended / unavailable options, conditional steps and files. Your choices are kept for reinstalls and updates, and *Change installer options…* runs it again.
- **Collections**: each game's Nexus collections with their mods; install the ones you tick (Premium: one after another by itself; free: Crisol opens each mod's download page in turn and moves on as soon as its link arrives). With your API key Crisol reads the **full collection manifest**: the author's install order and rules, the **author's FOMOD choices** (no wizard), files **bundled** in the collection (e.g. preset `.ini` settings — on ME3 games they are placed next to the mod that reads them) and off-site mods with their link and instructions. A mod that fails is noted and the queue goes on.
- **Endorse** mods on Nexus from the mod's ⋮ menu; endorsed mods show a ★.

### 🔄 Updates
- Crisol checks for new versions of your installed mods when it starts (at most every 12 h per game). The library marks games with updates.
- **Update to vX** finds the new file of that same mod on Nexus and installs it **in place**, keeping its position and state in every profile; **Update all** does the whole game. Only a newer *file* counts as an update (the version on the mod page is just a hint).
- **Game updated**: when Steam updates a game after you applied mods, its card and page warn you to check that the mods still work.
- **Desktop notifications** (optional): mod or collection installed, mods with a new version, game updated. A **background check** every 12 h (a systemd user timer) can notify you even with Crisol closed.

### 🧩 Load order
- Drag and drop, enable / disable without uninstalling, **profiles** per game.
- **Conflicts**: which files two mods both ship and which one wins with the current order (also duplicates inside KCD2 `.pak` files). For loose files you can **pick the winner per file**, regardless of the order; the choice is kept per profile.
- **Search, filter and notes** in the installed list: filter by enabled, disabled, with update, with conflicts, missing something or with a note; add a note to any mod.
- The dependency tree flags missing requirements. **Resolve** proposes unambiguous Nexus downloads and lists requirements that need manual review. You can also mark incompatible pairs.
- **Disk space** per mod and per game; delete the downloaded archives (one or all) or choose not to keep them at all.

### 🛡️ Reversible
- **Preview** lists planned file changes and estimates free space before applying. The game menu includes **Diagnostics** and **History** (last 50 operations per game).
- File deployments use a recovery journal. If Crisol exits mid-operation, reopen it with the game closed to recover the previous files. Keep the hidden `.crisol-*` folders until recovery completes.
- New deployments record SHA-256 checksums for installed files and original backups. Legacy deployments use metadata until reapplied.
- Crisol uses reflinks on supported filesystems and independent copies elsewhere. It backs up original files before replacing them.
- Restoration checks the expected backups and leaves externally changed files in place. If a backup is missing or damaged, review the reported path before trying again.
- Crisol attempts to back up detected saves before applying mods or launching a modded game. It keeps the five most recent backups per game. Check **Game settings → Saves** to confirm your saves were found.

### 💾 Mod lists and backups
- **Export / import a mod list** (game ⋯ menu): mods with their exact Nexus file, order, enabled state, FOMOD choices, ME3 variant, conflict winners and notes, in a small `.json`. Importing it on another PC downloads what is missing with the same installer options and creates a new profile with that order — your profiles are left alone.
- **Backup** (*Preferences → Backup*): settings, every game's state and mod list, and what Crisol needs to restore the game folders, optionally with save backups. It does not include the mods (they are downloaded again) or your API key. Restoring brings back the games whose mods are on this PC; for the rest the game page offers to **import** the list.

### 🔧 Mod loader check
Every game page says whether the game needs a mod loader — **required**, **depends on the mod** or **not needed** — whether it is installed, links the loaders published for that game on Nexus and can **install the official loader in one click** (BepInEx, MelonLoader, UE4SS or ME3 from their GitHub releases; a loader made for that game on Nexus is suggested first). Under Proton it tells you the `WINEDLLOVERRIDES` the loader needs (in Gaming Deck's game profile if you use it — and stays quiet once it is there). Before downloading, a mod's page warns when its requirements ask for a loader you don't have.

| Game type | Games | How mods are applied and ordered | Loader |
|---|---|---|---|
| **FromSoftware (ME3)** | Elden Ring, Nightreign, Dark Souls III, Sekiro, Armored Core VI | Nothing is copied into the game: Crisol writes a [Mod Engine 3](https://github.com/garyttierney/me3) profile with the enabled mods in order (packages, native DLLs, the mod's own savefile) and launches the game with `me3 launch` — or gives you the line for Steam's launch options | **ME3**, required. Taken from `PATH` or from a mod that bundles it (The Convergence does) |
| **Kingdom Come: Deliverance II** | KCD2 | One folder per mod in `mods/`; order written to `mods/mod_order.txt` (also a whitelist — mods you installed by hand are kept) | Not needed |
| **Unreal Engine** | Lies of P, Khazan, Lords of the Fallen… | `.pak/.ucas/.utoc` go to `<Project>/Content/Paks/~mods` renamed `001_`, `002_`… by order; other files relative to the game root | **UE4SS** only for script / LogicMods mods |
| **Loose files** | Unity games and the rest | Files on top of the game folder; the lower mod in the list wins a conflict | **BepInEx / MelonLoader** for plugin mods (Unity) |

The type is detected automatically and can be changed in *⋯ → Game settings* (installed mods are remapped without downloading them again). For ME3 games the same dialog has launch options (skip intro logos, boot cache) and, when a mod ships several ME3 profiles whose files are present (e.g. The Convergence normal / Seamless Co-op), which one to use.

---

## ⌨️ Command line

| Command | |
|---|---|
| `crisol --list` | Detected games and their mods, as JSON (see [Integration](#-integration)) |
| `crisol --play <key>` | Play with mods: ME3 for FromSoftware games, Umbral for its games, Steam for the rest |
| `crisol --game <key>` | Open a game's page directly |
| `crisol --restore <key>` | Remove a game's mods without opening the window |
| `crisol --apply <key> [--profile <name>]` | Apply a game's mods (optionally switching profile first); JSON result, exit code 3 if the game is running |
| `crisol --enable <key> <mod>` / `--disable <key> <mod>` | Enable / disable a mod (uid from `--export` or exact name) in the active profile, without applying |
| `crisol --check-updates [<key>] [--notify]` | Look for mod updates on Nexus (one game or all), as JSON; `--notify` sends a desktop notification |
| `crisol --export <key>` | A game's mod list as JSON (the same file *Export mod list* saves) |
| `crisol --backup <file> [--with-saves]` / `--restore-backup <file>` | Back up / restore Crisol's data |
| `crisol --launch-command <key>` | For launchers: the ME3 command as JSON if the game has an applied ME3 profile (exit 1 to start it normally); either way, a game with mods applied gets its saves backed up first |
| `crisol --backup-saves <key>` | For launchers: back up the game's saves if it has mods applied (at most once every 10 minutes), as JSON |
| `crisol --mark-checked <key>` | The mods were checked after the game's last update: clears the *game updated* warning |
| `crisol --debug` | Detailed log in the terminal (always written to `~/.local/state/crisol/logs/crisol.log`) |

## 📁 Files

| Path | |
|---|---|
| `~/.config/crisol/config.json` | Settings, manual game ↔ Nexus links |
| `~/.local/share/crisol/games/` | Installed mods, profiles and load order per game |
| `~/.local/share/crisol/staging/` | Extracted mods |
| `~/.local/share/crisol/downloads/` | Default folder for downloaded archives |
| `~/.local/share/crisol/versions/` | Local snapshots and deduplicated mod files |
| `~/.local/share/crisol/history/`, `assistant/` | Deployment history, favorites, rules and organization |
| `~/.local/state/crisol/downloads.json` | Recent download results |
| `~/.local/share/crisol/deploy/`, `backups/` | What is applied to each game and the originals it replaced |
| `~/.local/share/crisol/me3/` | Generated Mod Engine 3 profiles |
| `~/.local/share/crisol/saves/` | Save backups (last 5 per game) |
| `~/.local/share/crisol/tools/me3/` | Mod Engine 3, when installed from the loader card |
| `~/.local/share/crisol/restored/`, `restore-backups/` | Mod lists from a restored backup waiting to be imported; the data that was there before each restore |
| `~/.cache/crisol/collections/` | Collection manifests |

## 🌐 Mod sources

| Source | Status | Why |
|---|---|---|
| Nexus Mods | ✅ Integrated | Official API: GraphQL v2 (search, no key) + REST v1 (downloads with the user's key; non-Premium via `nxm://` links) |
| Thunderstore | ⏸ Not yet | Public API, but none of the author's games has a Thunderstore community |
| Steam Workshop | ⏸ Not yet | None of the author's games uses the Workshop |
| CurseForge | ⏸ Not yet | Requires an approved API key; mostly relevant for WoW addons |
| ModDB | ❌ No | No public API (only scraping) |

Crisol follows the [Nexus Mods API acceptable use policy](https://help.nexusmods.com/article/114-api-acceptable-use-policy): it identifies itself with `Application-Name` / `Application-Version`, each user uses **their own** key, nothing is stored on any server and no data is mirrored. Nexus asks public applications to be registered for SSO — that is pending, so for now Crisol uses each user's personal API key.

## 🔌 Integration

Crisol works with the author's other apps, and both use the same game keys (`steam:<appid>`, `umbral:<id>`):

- **[Umbral](https://github.com/madkyp/umbral-project)** (≥ 0.14.2): each game's ⋯ menu has **Mods (Crisol)**. Mods Crisol applies are in the game folder, so Umbral's **Play** already uses them. Crisol also reads Umbral's `running.json` so it never changes the files of a running game.
- **[Gaming Deck](https://github.com/madkyp/gaming-deck)** (formerly the GAMING tab of Control Deck): each game's page shows a **MODS** card (mods on, profile, pending changes, updates, game updated, missing loader) with a profile picker and **APPLY**, **LOOK FOR UPDATES**, **PLAY WITH MODS** and **OPEN IN CRISOL**. For ME3 games, `gaming-deck run %command%` in Steam's launch options starts the game through ME3 with the game profile's environment (`crisol --launch-command`).
  - *Controller with ME3:* ME3 starts the game in its own container; if a pad does not respond, turn Steam Input **on** for the game and add `SDL_GAMECONTROLLER_IGNORE_DEVICES_EXCEPT=0x28DE/0x0000` to the game's ENV in Gaming Deck.

Other apps can use the same: `crisol --list` prints, for each game, `key, name, source, id, dir, nexus, layout, mods, enabled, profile, profiles, applied, pending_changes, updates, updates_checked, game_updated, saves {copies, last}, loader {name, level, installed}` (it doesn't wait for the network); `crisol --game <key>` opens a game; `crisol --play <key>` plays it with mods.

## 🧪 Tests

```sh
python -m unittest discover -s tests -t . -v
```

They build fake games of every type (KCD2, Unreal, loose files, ME3), install mods (FOMOD included), reorder, check conflicts and verify that restoring leaves the folder exactly as it was; they also cover resumed downloads (local HTTP server with and without `Range`), running-game detection, save backups, and that every text has its English translation.

## 🤖 Disclaimer

This project was developed **with the help of AI**, including Claude Code and OpenAI Codex. The code was written together with the AI, then reviewed, tested (see [Tests](#-tests)) and used on a real CachyOS + Hyprland system, but:

- It is an **alpha** and is provided **as is**, without warranty of any kind (see the [license](LICENSE)).
- It writes files into your game folders when you apply mods. Restoring is designed to be exact, but keep backups of anything important (save games especially).
- Mods that disable anti-cheat (like Mod Engine 3 does) mean **no official online play**; use them at your own risk.

Crisol is an independent project, **not affiliated with or endorsed by Nexus Mods, Valve, FromSoftware or any game publisher**. Game names and artwork belong to their owners; Crisol ships no game artwork — covers are read from your own Steam / Umbral installation and mod images come from Nexus Mods at runtime (the screenshots use sample data or the author's installation).

Found a bug? [Open an issue](https://github.com/madkyp/crisol-app/issues) with your Crisol version, game, loader and steps to reproduce it. Remove personal data and API keys from logs before sharing.

---

## License

MIT
