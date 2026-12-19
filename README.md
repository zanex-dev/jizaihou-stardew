# Jizaihou for Stardew Valley

[![Latest release](https://img.shields.io/github/v/release/zanex-dev/jizaihou-stardew?label=release&color=1f7a58)](https://github.com/zanex-dev/jizaihou-stardew/releases/latest)
[![Asset downloads](https://img.shields.io/github/downloads/zanex-dev/jizaihou-stardew/total?label=asset%20downloads&color=28689a)](https://github.com/zanex-dev/jizaihou-stardew/releases)
[![Windows CI](https://github.com/zanex-dev/jizaihou-stardew/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/zanex-dev/jizaihou-stardew/actions/workflows/ci.yml)
[![Windows · SMAPI 4.5.2](https://img.shields.io/badge/Windows-SMAPI%204.5.2-386294)](INSTALL.md)
[![PolyForm Noncommercial 1.0.0](https://img.shields.io/badge/license-PolyForm%20Noncommercial-79499b)](LICENSE)

**[简体中文](README_ZH.md)** · [Windows setup](INSTALL.md) · [Player guide](PLAYER_GUIDE.md) · [0.7.0 notes](docs/releases/0.7.0.md#english) · [Changelog](CHANGELOG.md)

Run a Stardew Valley farm with one to three computer-controlled farmhands on one Windows PC. You play as the host. While you fish, one helper can tend crops, another can take a gift into town and a third can catch the bus to Skull Cavern. **Daily schedules run locally without a model account.**

**[Download 0.7.0 for Windows](https://github.com/zanex-dev/jizaihou-stardew/releases/download/v0.7.0/jizaihou-stardew-0.7.0-Windows.zip)** · [SHA256.txt](https://github.com/zanex-dev/jizaihou-stardew/releases/download/v0.7.0/SHA256.txt) · [Release v0.7.0](https://github.com/zanex-dev/jizaihou-stardew/releases/tag/v0.7.0)

Download `jizaihou-stardew-0.7.0-Windows.zip` and extract the whole ZIP to a new folder. Back up your farm and try a copy first. GitHub’s source archives omit the compiled mods.

![One four-player session. The host is indoors, the miner is at the bus stop, a visitor is at Pierre’s and a grower is back at the cabin.](docs/screenshots/farm-day.png)

*0.7.0 local split-screen. Clockwise from top left, the host, miner, grower and visitor.*

## Three helpers, three days, one seed budget

Choose **社区中心** (Community Center) under [农活 → 自主生活](PLAYER_GUIDE.md#autonomous-schedules-and-shared-goals). Enable **在空锄地播种** (plant on empty tilled soil) and choose **补种收集包** (plant for bundles). Assign plots, leave seed purchases at zero and review the plan before confirming.

- **Plant for a specific need.** Helpers check readable bundles, selected inventories and live crops. In a three-day test two helpers carried two cauliflower seeds each. The bundle needed one cauliflower, so they used one seed between them. A lost crop can trigger replanting.
- **Keep bundle ingredients.** Scheduled shipping and gifts skip ordinary items still needed for open bundles. You handle quality requirements and donations.
- **Share a spending limit.** Give three helpers 120g for seeds over three days. If they spend 80g on day one, they share the remaining 40g for both days. Individual purchase caps still apply. Seed and bus allowances start at zero.
- **Review each day.** Choose growers, ranchers, miners, visitors or flexible helpers. See assignments in the morning and results in the evening. Helpers can gather supplies for a copper tool, a coop or the first house upgrade. You decide when to smelt, donate or build.

## Which setup fits your farm?

| You want to… | Where to start |
| --- | --- |
| Direct a farmhand, check an inventory or use a chest | [StardewMCP 0.8.0](https://github.com/duckxy166/stardew-ai-agent/blob/v0.8.0/docs/features.md) supplies these actions and local split-screen. This plugin uses it for farmhands. |
| Chat about tomorrow’s chores, mark a plot and set a daily spending limit | See [Game Sidekick’s Stardew companion guide](https://github.com/dy0000/game-sidekick/blob/main/docs/stardew-coop-guide.md). |
| Play as host while several helpers prepare the same set of materials | Jizaihou for Stardew Valley combines the team schedule, bundle reserves and run-wide spending limits in one panel. Preview the plan and allow purchases, gifts and trips separately. |

## More ways to play together

| Tab | What you can confirm |
| --- | --- |
| [农活 · Farm work](PLAYER_GUIDE.md#daily-farm-work) | Schedule up to three helpers for 1–28 days. They harvest and water first. You can allow refills, sowing, shared work, outdoor animal care and optional model suggestions. Allow tilling, shipping, visits, gifts and a short mining trip separately. The seed budget is 0–9,999g for the whole team and run. At 0g, helpers only plant seeds they carry. |
| [出行 · Trips](PLAYER_GUIDE.md#skull-cavern-round-trip) | Send one farmhand by bus to Skull Cavern for a short or extended run or first-floor defense, then try to return home. [Depot access, food and staircases](MINING.md) are opt-in. Check the fare and equipment first. The ticket allowance starts at 0g. You decide when the farm sleeps. |
| [游戏 · Games](PLAYER_GUIDE.md#arcade-challenges) | Choose a short action or let one player attempt a game of Journey of the Prairie King or Junimo Kart for up to 30 minutes or 108,000 frames, whichever comes first. Winning is never guaranteed. |

The [节庆 · Festivals tab](PLAYER_GUIDE.md#festivals-and-minigames) offers local role suggestions, festival activities and separate [cavern controls](PLAYER_GUIDE.md#skull-cavern). **F7 stops bridge input for everyone. Monsters keep attacking in split-screen.** Take over immediately if a miner gets stuck. Actions already sent to the game can finish. Qi Coin and Star Token bets are disabled by default.

| 0.7.0 · Planting for a bundle | 0.6.0 · Two arcade games and a farm |
| --- | --- |
| ![The lower-left helper holds a cauliflower seed.](docs/screenshots/one-seed.png) | ![The top-right player farms while the other helpers play Prairie King and Junimo Kart.](docs/screenshots/arcade.png) |

## Two crab pots and three pieces of bait

You have three pieces of regular bait and want to keep two for fishing. Use **F9** to designate a bait chest on the same map as the pots. Then assign one pot to each of two farmhands.

We tried this with two farmhands carrying no bait. Each collected a crayfish. The first took one piece of bait from the chest to refill a pot. The second left the other pot empty. The task panel showed a separate result for each pot. The second read **箱余 2，保留 2** (two left in the chest, two reserved).

| What you want to do | How it works |
| --- | --- |
| Finish watering after a farmhand runs out of energy | Start a watering relay. The next farmhand gets only the tiles known to be dry. Check any uncertain results in the game first. |
| Keep five gold-quality parsnips for a bundle | Set the quality, quantity and reserve when shipping. With six in the bag, you can ship one. Repeat the same request with five left and the controller stops it. |
| Upgrade one of two identical coops | Open Robin's construction menu. Pick the coop by location, review the cost, materials and build time, then confirm. The default limit for a farmhand's building upgrades and house renovations through the plugin is 0g per transaction. |
| Hand the host a crayfish | Stand on adjacent tiles and select the item and recipient in the task panel. The item changes hands only when the recipient accepts in the game. |

## What you need

The community mod [StardewMCP](https://github.com/duckxy166/stardew-ai-agent) provides local split-screen and tools for movement, inventory and farm work. **StardewBridge** handles host shortcuts and game menus. The Python controller uses [Jizaihou](https://github.com/zanex-dev/jizaihou) to read game state, route requests and pass replies between farmhands.

| How you want to play | What to set up |
| --- | --- |
| Place and tend your own pots or designate a bait chest | Stardew Valley for Windows, SMAPI and the bundled StardewBridge mod |
| Review requests and confirm building or workshop actions | Add Python 3.15 with `tkinter` and Jizaihou for the task panel |
| Schedule farm work or a Skull Cavern trip in 0.7.0 | Add StardewMCP with local split-screen to the task panel setup. Both modes work without a model. |
| Give one-off commands to water, harvest, move items or gather | Add StardewMCP with local split-screen to the controller setup. These commands work without a model. |
| Call AI farmhands over or ask them to tend pots | Give each farmhand access to a signed-in CLI or a service that supports Chat Completions |
| Hide the farmhands' views | StardewMCP and the optional Host View 1.1.0 mod in the ZIP |

The Windows ZIP includes an [installation guide](INSTALL.md) and a [player guide](PLAYER_GUIDE.md) in English, alongside the [Chinese installation guide](先看这里.md) and [Chinese manual](星露谷求助.md). The task panel and in-game messages use Chinese. The English guide pairs the on-screen labels with their meanings.

## Windows setup

### Try the host shortcuts

1. Back up your save and try a copy first. If you're upgrading, press **Ctrl+C** to stop the previous listener. Save and exit the game. Make sure SMAPI is installed.
2. Extract the entire ZIP. Open PowerShell in the folder containing `install.ps1` and run `.\install.ps1` for the default Steam location. For another location, run `.\install.ps1 -Game (Read-Host "Game directory")`. This installs StardewBridge only. If you plan to add P4 or rename a farmhand, you can set up the roster below first and add `-SyncNames` when installing.
3. Launch through SMAPI and load your farm. **Choose a chest before assigning work. Selecting, changing or clearing the bait chest clears existing requests.** Stand next to a regular wooden or stone chest, point at it and press **F9**. Look for **已指定鱼饵箱，给房主留 2 份** (bait chest selected, two reserved for the host). Press **F9** on the same chest again to clear the selection.

Select a crab pot on your toolbar, point at an adjacent water tile and press **Alt+F5** to place it. Use **Shift+F7** to collect the catch and rebait your own pot.

### Set up farmhands

1. Run the game and scripts under the same Windows account. In StardewMCP, set `SplitScreen = true`, enable the seats you plan to use, and use external control for the farmhands. Give each farmhand a cabin. To install Jizaihou from source, run `python -m pip install -e . --no-deps` in the **Jizaihou** source directory. Check the environment with `python -c "import jizaihou, tkinter"`.
2. By default, P2 is named `Codex` and uses Codex CLI. P3 is named `Gemini` and uses `agy`. Sign in to the CLIs you use. To change the lineup or models, copy the [seat configuration](farm_seats.example.json) or the [two Codex farmhands plus Gemini example](可选/双Codex与Gemini.json) to `farm_seats.json` beside `install.ps1`. Keep only the seats you use. Match each unique character name exactly and choose models your account can access.
3. If you add P4 or change a name, close the game and run `.\install.ps1 -SyncNames` in the extracted folder. Include `-Game` for a custom location. This syncs the roster to StardewBridge. You still need to set up the characters and split-screen in the game and StardewMCP.
4. Load your farm through SMAPI. In the extracted folder, run the two queries below. Copy `save` and `pots.player` from the `host` output into the prompts. Keep the digits at the end of the save folder name. Check `farm` for the players who have joined.

```powershell
python -X utf8 farm_help.py host
python -X utf8 farm_help.py farm
$env:STARDEW_TRIO_SAVE = Read-Host "Save folder name"
$env:STARDEW_TRIO_HOST = Read-Host "Host character name"
```

Run `python -X utf8 farm_help.py assist` in the same window. For replies only, replace `assist` with `listen`. Wait until at least one farmhand is ready, the game is unpaused and the terminal shows **求助模式已启动** (listener started). Requests made before startup are skipped.

### Host controls

| Shortcut | What happens |
| --- | --- |
| **F6** | **Clears all existing requests, including daily crab pot rounds.** In `assist` mode, a farmhand who accepts tries to reach the tile where you called. Step aside to make room. |
| **F5** | Point at a nearby crab pot from the shore. A farmhand can tend their own pot or an unowned one. |
| **Shift**, **Ctrl** or **Shift+Alt** with **F5** or **F6** | Choose P2, P3 or P4, respectively. Without a modifier, the first available farmhand can accept, decline or pass the request on. |
| **Ctrl+Shift+F5** | Toggle daily rounds for an assigned pot until you return to the title screen. |
| **Ctrl+F7** or **F7** | Ctrl+F7 cancels the selected pot's assignment. F7 cancels all requests, daily work and trips and stops bridge input for everyone. Actions already sent to the game may finish. |

Stop the listener with **Ctrl+C** and wait for it to exit before running one-off commands. For the task panel alone, run the `host` query, set both environment variables and run `python -X utf8 farm_panel.py`. Set the variables again in each new PowerShell window.

Stop the listener before starting a schedule or trip. Preview the plan, confirm and return to the game within seven seconds. Closing the panel, taking over or losing focus interrupts assistance. Trips run for one day. A schedule checks the date before resuming each morning.

### Host View

With the game closed, extract the `HostView` folder from `可选\HostView-1.1.0.zip` into the game's `Mods` directory. Host View starts in host-only mode. Once the farmhands arrive, close menus and chat. Click **显示分屏** (show split-screen) or **只看房主** (host only), or press **Ctrl+F2**. Farmhands stay connected. Restore split-screen for decisions that players need to make in their own views.

## Tested setup and limits

- We tested local split-screen on Windows with Stardew Valley 1.6.15, SMAPI 4.5.2, StardewMCP 0.8.0, Python 3.15 and Jizaihou 0.10.0. On a farm copy, we tested Skull Cavern with one, three and four players, including stopping P4 while P2 and P3 kept playing. Some tests used prepared scenes. Online multiplayer remains untested.
- **0.7.0 shared goals** ran for 3 accelerated game days on a four-player farm copy. The team planted one tile, watered three and harvested five. In a separate test a 79g allowance bought nothing. At 80g one helper bought and planted a cauliflower seed. We did not test this crop through harvest and donation.
- **0.6.0 basic scheduling** ran for 28 game days on a four-player farm copy. The experiment accelerated the clock, simulated host bedtime and acknowledged a system notice on Summer 3. Work stopped on Summer 5. In a separate basic scheduling test, four local players completed three farm days on a copy with prepared crops, a controlled clock and simulated host bedtime. We checked a water handoff, rainy days, a blocked tile, two chickens with different owners and a P4 takeover. Model priority tests used simulated responses.
- In a four-player test on a farm copy, P2 left the cabin, paid 500g for the bus, turned back on floor 3 when the bag filled up and returned to the cabin. At 10 pm P2 went to bed and waited for the others. The test used prepared gear and an accelerated clock.
- P2 and P4 shared a Codex login while P3 used Gemini. Gemini failed on the first inventory query. On the next run, all three farmhands read their own inventories. We tested the Chat Completions connection only with a local mock service.
- Model requests can include farm state, chat and tasks. For API access, put the key in an environment variable and set `api_key_env` to the variable's name.
- After a timeout or an unclear result, check the game before repeating the action. When reporting a problem, include versions, enabled seats and steps to reproduce it. Remove save and character names and API keys.

## Build and test

[StardewBridge](StardewBridge/) and [Host View](HostView/) are SMAPI mods. [stardew_plugin.py](stardew_plugin.py) registers the game commands with Jizaihou. [farm_help.py](farm_help.py) routes requests and handoffs, [farm_tasks.py](farm_tasks.py) handles one-off jobs and [farm_panel.py](farm_panel.py) opens the task panel. [farm_daily.py](farm_daily.py) runs the schedule created by [farm_schedule.py](farm_schedule.py). [farm_growing.py](farm_growing.py) plans refills, purchases and planting. [farm_autonomy.py](farm_autonomy.py) checks goals and roles. [farm_story.py](farm_story.py) summarizes the run. [farm_expedition.py](farm_expedition.py) coordinates one farmhand's trip from the farm to Skull Cavern and back.

For offline tests, use Windows, PowerShell 7 (`pwsh`) and Python 3.15 with `tkinter` and `jizaihou` available. Run the following from the repository root. The distribution tests simulate installation in a temporary directory.

```powershell
python -B -X utf8 -m unittest discover -s . -p "test_*.py"
```

For a Windows build, you also need the installed game and SMAPI assemblies. Host View reads `Mods\StardewMCP\StardewMCP.dll` from the game directory. Build both mods before running the [packaging script](package_release.py).

```powershell
$game = Read-Host "Game directory with SMAPI and StardewMCP"
pwsh -NoProfile -File .\StardewBridge\build.ps1 -Game $game
pwsh -NoProfile -File .\HostView\build.ps1 -Game $game
python -B -X utf8 package_release.py
```

For the default Steam location, the first build command can be shortened to `pwsh -NoProfile -File .\StardewBridge\build.ps1`. The packaging script writes `jizaihou-stardew-0.7.0-Windows.zip` and `SHA256.txt` to `dist\0.7.0`. Extract that ZIP and run `install.ps1` from the extracted folder so the installer can find the nested mod archive.

<!-- license-std:start block="readme-license-en" -->
## License

- **License**: [`PolyForm-Noncommercial-1.0.0`](LICENSE) (Noncommercial Source-Available; [official text](https://polyformproject.org/licenses/noncommercial/1.0.0)). Uses outside its Permitted Purpose require prior written authorization from [`zanex-dev`](https://github.com/zanex-dev).

**External Contributions**: Feedback and bug reports via Issues are welcome. Without a prior written contributor license agreement granting `zanex-dev` commercial dual-licensing rights, external code pull requests are not merged and external copyrightable patches or contributions submitted via Issues, Discussions, or other channels are not incorporated (factual feedback may be independently re-implemented).
<!-- license-std:end -->
