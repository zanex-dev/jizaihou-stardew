# Jizaihou for Stardew Valley 0.7.0 · Windows setup

Extract the bundle to a new folder. Back up your save and try it on a copy. The **农活** (Farm work), **出行** (Trips) and **游戏** (Games) tabs have separate confirmations. Seed and bus ticket budgets start at 0g.

To try [autonomous schedules](PLAYER_GUIDE.md#autonomous-schedules-and-shared-goals), select **自由分工** for a flexible team. Use **补种收集包** for targeted planting. Upgrade the panel and bridge together. Keep your existing roster and configuration.

**Stay at the controls in [Skull Cavern](PLAYER_GUIDE.md#skull-cavern).** Keep the miner's view visible. Monsters keep attacking in split-screen after a stop. Take over immediately if the exit is blocked.

[简体中文](先看这里.md) · [Player guide](PLAYER_GUIDE.md) · [Host shortcuts](PLAYER_GUIDE.md#host-shortcuts)

You play as the host (P1). You can use the crab pot shortcuts on your own or invite one to three AI farmhands to join you on the same PC.

## Download and upgrade

Get `jizaihou-stardew-0.7.0-Windows.zip` and `SHA256.txt` from the release. In a PowerShell window in the download folder, compare the two hashes. If they differ, stop before extracting or installing.

```powershell
(Get-FileHash -Algorithm SHA256 -LiteralPath .\jizaihou-stardew-0.7.0-Windows.zip).Hash
Get-Content -LiteralPath .\SHA256.txt
```

Upgrading from 0.5.0 or 0.6.x? Exit the game and stop the old listener. Extract the ZIP into a new folder and copy your custom `farm_seats.json` beside the new `install.ps1`. The installer backs up the old mod and preserves the bridge’s `config.json`. Use `-SyncNames` if you change the roster or character names. Start `farm_panel.py` from the new folder.

## Choose what to install

| What you want to do | What you need |
| --- | --- |
| Place pots, collect catches, add bait and choose a bait chest | Stardew Valley for Windows, SMAPI and the included StardewBridge mod |
| View tasks and confirm menu actions outside the game | Add Python 3.15 with `tkinter` and [Jizaihou](https://github.com/zanex-dev/jizaihou) |
| Give farmhands one-off commands | Add [StardewMCP](https://github.com/duckxy166/stardew-ai-agent) and enable local split-screen. These commands work without a model. |
| Schedule work across several days or send a farmhand to Skull Cavern | Use the panel with both StardewBridge and StardewMCP in local split-screen. The panel plans locally by default. Asking models for farming priorities is optional and may incur charges. |
| Ask AI farmhands to come over or tend pots | Give each farmhand access to a signed-in CLI or a service that supports Chat Completions |
| Show just the host's view | Install the optional Host View 1.1.0 mod alongside StardewMCP |

The ZIP includes StardewBridge, Host View, the controller, the task panel and both guides in English and Chinese. Supply the game, SMAPI, StardewMCP, Python, Jizaihou and model access as needed. The panel and mod messages use Chinese. The [player guide](PLAYER_GUIDE.md#task-panel) translates the labels you'll see.

## Install StardewBridge

The StardewBridge and Host View archives each include the full `LICENSE`. Keep it with the mod files when installing manually or sharing either archive.

1. Back up your save and try a copy first. If a listener is running, press **Ctrl+C** in its window and wait for it to exit. Save and quit the game.
2. Make sure SMAPI is installed. Extract the entire `jizaihou-stardew-0.7.0-Windows.zip` archive. Open PowerShell in the folder containing `install.ps1` and `farm_help.py`.
3. For the default Steam location, run `.\install.ps1`. For another location, run `.\install.ps1 -Game (Read-Host "Game directory")` and enter the directory containing `Stardew Valley.dll`. If you plan to add P4 or rename a farmhand, you can [configure the roster](PLAYER_GUIDE.md#farmhands-and-models) first and add `-SyncNames` to the install command.

The script installs **StardewBridge only**. To try the host shortcuts, launch the game through SMAPI and load your farm. **Select the bait chest before assigning any work. Changing the selection clears current requests.** Stand beside a regular wooden or stone chest, point at it and press **F9**. You should see **已指定鱼饵箱，给房主留 2 份** (bait chest selected, two reserved for the host).

## Set up the controller and farmhands

1. Run the game and scripts under the same Windows account. In the **Jizaihou source directory**, run `python -m pip install -e . --no-deps`. Check that `python -c "import jizaihou, tkinter"` succeeds. Return to the extracted plugin folder. For the task panel alone, skip to [first launch](PLAYER_GUIDE.md#first-launch).
2. Install StardewMCP with `SplitScreen = true`. Keep P1 for the host. Enable a seat for each farmhand, use external control for those seats and give each farmhand a cabin. Check the names in your save.
3. The defaults are `Codex` on P2 using Codex CLI and `Gemini` on P3 using `agy`. Sign in to the CLIs you use. To have P2 and P4 share a Codex login, copy [the three-farmhand example](可选/双Codex与Gemini.json) to `farm_seats.json` beside `install.ps1`. For a local or remote model service, start with [farm_seats.example.json](farm_seats.example.json). Keep only the seats you use, edit the character and model names and store any API key in an environment variable.
4. If you added P4 or changed a character name, run `.\install.ps1 -SyncNames` with the game closed. Include `-Game` for a custom location. This updates the bridge's roster. Enable the corresponding players separately in StardewMCP.
5. Launch through SMAPI, load the farm and unpause. Follow [first launch](PLAYER_GUIDE.md#first-launch) to set the save folder and host name. For the task panel run `python -X utf8 farm_panel.py`. For help requests run `python -X utf8 farm_help.py assist` and wait for **求助模式已启动** (listener started) and at least one farmhand to join.

**F6 clears existing requests, including daily crab pot rounds.** To call someone over, stand on an open tile, press **F6** and step aside. Press **F7** to cancel all requests.

## Try farm work or a trip

Stop the listener with **Ctrl+C** and wait for it to exit. Open the panel in the same PowerShell window. Run one schedule or trip at a time. Start with helpers idle on the farm or in their cabins.

- In **[农活 · Farm work](PLAYER_GUIDE.md#daily-farm-work)**, start with one day and check the selected helpers, plots and daily action limit. Refills and sowing are optional. Check **在空锄地播种** to set a seed budget of 0–9,999g for all selected farmhands and days combined. Leave it at 0g to use existing seeds only. Click **预览农活** (preview), review the plan and click **确认农活** (confirm).
- In **生活安排** on the Farm work tab, set limits for shipments, visits, gifts and bus fares. Each starts at zero. Tilling also needs permission. Click **查看当前席长期目标** for a read-only report on the current player.
- In **[出行 · Trips](PLAYER_GUIDE.md#skull-cavern-round-trip)**, choose one helper, a short run, extended run or first-floor defense and a fare cap of 0–500g. Check bus access, the cavern door and the helper's toolbar. Click **预览出行** (preview), check the quoted fare and click **确认出行** (confirm). The helper tries to return home after leaving the mine. Storage, meals and staircases require separate permission. Read the [trip guide](MINING.md) before turning them on. The **节庆** (Festivals) tab has separate options for players already at the cavern.

Each seed purchase or ticket must also fit the helper's [gold limit per transaction](PLAYER_GUIDE.md#spending-limits). To allow a 500g ticket for P2, for example, set `"P2": 500` in `Mods\StardewBridge\config.json` with the game closed. Keep the other settings. Restart the game and enter 500 in **票价上限（金）**. Raising P2's limit also affects other eligible gold purchases.

**Switch back to the game within seven seconds of confirming.** The selected helpers try to write their journals and request sleep at 10 pm or when the host waits in bed. This can overwrite today's diary and plan. The host decides when to end the day. **停止农活** (stop farm work), **停止出行** (stop trip) or host **F7** cancels further commands. Manual takeover and losing game focus also stop assistance. Actions already sent may finish.

## Optional Host View

With the game closed, move any older `HostView` folder outside `Mods`. Extract the `HostView` folder from `可选\HostView-1.1.0.zip` into the game's `Mods` directory. Check that the DLL is at `Mods\HostView\HostView.dll`.

Host View defaults to showing just the host. After the farmhands join, close menus and chat. When the host can move, press **Ctrl+F2** or click **显示分屏** (show split-screen) or **只看房主** (host only). The mod remembers your choice. It changes the view and audio perspective while farmhands stay connected. Other human players or independent cameras keep split-screen active. Restore split-screen when someone needs to answer a personal prompt.

## Try a minigame

After setting the host name and save folder, run `python -X utf8 farm_panel.py`. Enter a venue or interact with a machine in the game. Select a player and the **节庆** (Festivals) or **游戏** (Games) tab. Confirm one action and switch back to the game within seven seconds. **停止本席输入** stops one player's input. **F7** stops minigame input for all players and cancels their existing requests. The game can still resolve actions already underway.

At a Saloon arcade machine, choose a mode first. **整局挑战** (play this game) in **游戏** covers one current game of Journey of the Prairie King or Junimo Kart. It stops at 30 minutes or 108,000 frames, whichever comes first. Prairie King can use power-ups and spend arcade coins on upgrades. There is no automatic retry or guarantee of winning. You can also use [short arcade controls](PLAYER_GUIDE.md#arcade-challenges).

By default, farmhands cannot pay gold entry fees through the panel. Night Market purchases and the 1,000g submarine fare use the selected player's gold limit. Calico Egg purchases require a positive `CalicoEggs` limit for that player. Qi Coin and Star Token bets are disabled for all players. See [Festivals and minigames](PLAYER_GUIDE.md#festivals-and-minigames) for controls and limits.

## Tested setup and limits

- **0.7.0 shared goals** ran for 3 accelerated days on a Windows farm copy in four-player split-screen. Two helpers carried cauliflower seeds. The team planted one tile, watered three and harvested five, then stopped as scheduled. In a separate trial, 79g bought nothing. At 80g a helper bought and planted one seed. The trial ended before the crop matured or was donated.
- **0.6.0 basic scheduling** ran for 28 accelerated game days on a farm copy, from Spring 5 through Summer 4. It stopped on Summer 5. The season change used a light workload.

- Windows, Stardew Valley 1.6.15, SMAPI 4.5.2, StardewMCP 0.8.0, Python 3.15 and Jizaihou 0.10.0. Tests used a copy of a save with prepared dates, positions, equipment and venues. We checked separate redemptions and fishing stops in three-player split-screen. Single-player checks included the first SquidFest prize, submarine fishing, a race pick, a Luau contribution, the maze chest and a Winter Star gift. In four-player split-screen all three farmhands mined at once. Stopping P4 left P2 and P3 running. Host F7 stopped all input. P4 descended from floor 70 to 73 and returned to the entrance. We did not repeat the 0.5.0 four-player minigame tests or test online multiplayer.
- An earlier basic scheduling test ran for three days with four local players on a farm copy. We prepared crops, advanced the clock and simulated the host’s decision to sleep. Helpers shared watering work, skipped watering in rain and stopped at the end of the third night. We tested model priorities with simulated replies.
- In a separate four-player test with prepared equipment, P2 walked from the cabin to the bus, paid 500g and entered Skull Cavern. A full bag triggered an early return on floor 3. P2 took the bus home. We advanced the clock to 10 pm and verified that P2 waited in bed for the others.
- P2 and P4 shared a Codex login while P3 used Gemini. One Gemini call failed on the first run. All three concurrent inventory queries succeeded on the next run. Response times depend on the service and account limits. P4 also answered a direct request as the only configured farmhand and was tested placing and removing an item at the Forge.
- The Chat Completions connection was tested only with a local mock service. Try one farmhand first. The selected model may receive game state, chat and task details.
