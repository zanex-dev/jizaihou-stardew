# Jizaihou for Stardew Valley 0.5.0 · Windows setup

[简体中文](先看这里.md) · [Player guide](PLAYER_GUIDE.md) · [Host shortcuts](PLAYER_GUIDE.md#host-shortcuts)

You play as the host (P1). You can use the crab pot shortcuts on your own or invite one to three AI farmhands to join you on the same PC.

## Choose what to install

| What you want to do | What you need |
| --- | --- |
| Place pots, collect catches, add bait and choose a bait chest | Stardew Valley for Windows, SMAPI and the included StardewBridge mod |
| View tasks and confirm menu actions outside the game | Add Python 3.15 with `tkinter` and [Jizaihou](https://github.com/zanex-dev/jizaihou) |
| Give farmhands one-off commands | Add [StardewMCP](https://github.com/duckxy166/stardew-ai-agent) and enable local split-screen. These commands work without a model. |
| Ask AI farmhands to come over or tend pots | Give each farmhand access to a signed-in CLI or a service that supports Chat Completions |
| Show just the host's view | Install the optional Host View 1.1.0 mod alongside StardewMCP |

The ZIP includes StardewBridge, Host View, the controller, the task panel and both guides in English and Chinese. Supply the game, SMAPI, StardewMCP, Python, Jizaihou and model access as needed. The panel and mod messages use Chinese. The [player guide](PLAYER_GUIDE.md#task-panel) translates the labels you'll see.

## Install StardewBridge

1. Back up your save and try a copy first. If a listener is running, press **Ctrl+C** in its window and wait for it to exit. Save and quit the game.
2. Make sure SMAPI is installed. Extract the entire `星露谷协作-0.5.0-Windows.zip` archive. Open PowerShell in the folder containing `install.ps1` and `farm_help.py`.
3. For the default Steam location, run `.\install.ps1`. For another location, run `.\install.ps1 -Game (Read-Host "Game directory")` and enter the directory containing `Stardew Valley.dll`. If you plan to add P4 or rename a farmhand, you can [configure the roster](PLAYER_GUIDE.md#farmhands-and-models) first and add `-SyncNames` to the install command.

The script installs **StardewBridge only**. To try the host shortcuts, launch the game through SMAPI and load your farm. **Select the bait chest before assigning any work. Changing the selection clears current requests.** Stand beside a regular wooden or stone chest, point at it and press **F9**. You should see **已指定鱼饵箱，给房主留 2 份** (bait chest selected, two reserved for the host).

## Set up the controller and farmhands

1. Run the game and scripts under the same Windows account. In the **Jizaihou source directory**, run `python -m pip install -e . --no-deps`. Check that `python -c "import jizaihou, tkinter"` succeeds. Return to the extracted plugin folder. For the task panel alone, skip to [first launch](PLAYER_GUIDE.md#first-launch).
2. Install StardewMCP with `SplitScreen = true`. Keep P1 for the host. Enable a seat for each farmhand, use external control for those seats and give each farmhand a cabin. Check the names in your save.
3. The defaults are `Codex` on P2 using Codex CLI and `Gemini` on P3 using `agy`. Sign in to the CLIs you use. To have P2 and P4 share a Codex login, copy [the three-farmhand example](可选/双Codex与Gemini.json) to `farm_seats.json` beside `install.ps1`. For a local or remote model service, start with [farm_seats.example.json](farm_seats.example.json). Keep only the seats you use, edit the character and model names and store any API key in an environment variable.
4. If you added P4 or changed a character name, run `.\install.ps1 -SyncNames` with the game closed. Include `-Game` for a custom location. This updates the bridge's roster. Enable the corresponding players separately in StardewMCP.
5. Launch through SMAPI, load the farm and unpause. Follow [first launch](PLAYER_GUIDE.md#first-launch) to set the save folder and host name, then run `python -X utf8 farm_help.py assist`. Wait for **求助模式已启动** (listener started) and at least one farmhand to join.

**F6 clears existing requests, including daily crab pot rounds.** To call someone over, stand on an open tile, press **F6** and step aside. Press **F7** to cancel all requests.

## Optional Host View

With the game closed, move any older `HostView` folder outside `Mods`. Extract the `HostView` folder from `可选\HostView-1.1.0.zip` into the game's `Mods` directory. Check that the DLL is at `Mods\HostView\HostView.dll`.

Host View defaults to showing just the host. After the farmhands join, close menus and chat. When the host can move, press **Ctrl+F2** or click **显示分屏** (show split-screen) or **只看房主** (host only). The mod remembers your choice. It changes the view and audio perspective while farmhands stay connected. Other human players or independent cameras keep split-screen active. Restore split-screen when someone needs to answer a personal prompt.

## Try a minigame

After setting the host name and save folder, run `python -X utf8 farm_panel.py`. Enter a venue or interact with a machine in the game. Select a player and the **节庆** (Festivals) or **游戏** (Games) tab. Confirm one action and switch back to the game within seven seconds. **停止本席输入** stops one player's input. **F7** stops minigame input for all players and cancels their existing requests. The game can still resolve actions already underway.

By default, farmhands cannot pay gold entry fees through the panel. Qi Coin and Star Token bets are disabled for all players. See [Festivals and minigames](PLAYER_GUIDE.md#festivals-and-minigames) for controls and limits.

## Tested setup and limits

- Windows, Stardew Valley 1.6.15, SMAPI 4.5.2, StardewMCP 0.8.0, Python 3.15 and Jizaihou 0.10.0. Tests used copies of a save with two or three farmhands in local split-screen. Some tests started in prepared venues or menus. We checked four-player ice fishing, egg counts, darts scores and crane prizes. We did not test online multiplayer or complete the arcade campaigns.
- P2 and P4 shared a Codex login while P3 used Gemini. One Gemini call failed on the first run. All three concurrent inventory queries succeeded on the next run. Response times depend on the service and account limits. P4 also answered a direct request as the only configured farmhand and was tested placing and removing an item at the Forge.
- The Chat Completions connection was tested only with a local mock service. Try one farmhand first. The selected model may receive game state, chat and task details.
