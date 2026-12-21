# Jizaihou for Stardew Valley · Windows setup

[简体中文](先看这里.md) · [Player guide](PLAYER_GUIDE.md) · [Host shortcuts](PLAYER_GUIDE.md#host-shortcuts)

**[Download the Windows ZIP · 0.8.1](https://github.com/zanex-dev/jizaihou-stardew/releases/download/v0.8.1/jizaihou-stardew-0.8.1-Windows.zip)** · [SHA256.txt](https://github.com/zanex-dev/jizaihou-stardew/releases/download/v0.8.1/SHA256.txt) · [Install](#install-stardewbridge) · [Join](#join-and-recover) · [First day](#try-farm-work-or-a-trip)

Start with a copy of your save, one helper, one day and a zero spending limit. The ZIP includes StardewBridge **0.8.1**, [host voice lines in three languages](HOST_VOICE.md#english), the controller and optional Host View **1.2.0**. Use PowerShell 7 (`pwsh`). If you’re upgrading, keep your old folder separate and update the mods and scripts together.

## Choose what to install

| What you want to do | What you need |
| --- | --- |
| Use host shortcuts | Stardew Valley for Windows, SMAPI and StardewBridge. The local trial used game 1.6.15 and SMAPI 4.5.2. |
| Use the panel, issue individual commands or schedule work and trips | Add Python 3.15 with `tkinter` and [Jizaihou](https://github.com/zanex-dev/jizaihou). Use the same Windows account for Python and the game. Daily scheduling runs locally. |
| Use model-backed help, free play or suggestions | Configure a signed-in CLI or a Chat Completions service for each participating helper. Daily work can handle F6 calls and optional F5 requests locally. The selected service may receive chat, tasks and farm state and may charge for requests. |
| Hide confirmed helper screens | Install [optional Host View](#optional-host-view) from the same bundle. |

The bridge uses the game's built-in local split-screen and exposes read-only JRP snapshots at `127.0.0.1:8771`. No separate split-screen mod or control server is needed. Give each helper a cabin of their own and complete character creation in the game first. The installer and the join command leave character creation to you.

## Download and verify

Save [`jizaihou-stardew-0.8.1-Windows.zip`](https://github.com/zanex-dev/jizaihou-stardew/releases/download/v0.8.1/jizaihou-stardew-0.8.1-Windows.zip) and [`SHA256.txt`](https://github.com/zanex-dev/jizaihou-stardew/releases/download/v0.8.1/SHA256.txt) in the same folder. GitHub’s **Source code** archives lack the compiled mods and finished WAVs. To compile them yourself, see [Build from source](#build-from-source).

Open PowerShell in the download folder. Compare the hash with the entry for this ZIP. Stop on a mismatch.

```powershell
(Get-FileHash -Algorithm SHA256 -LiteralPath .\jizaihou-stardew-0.8.1-Windows.zip).Hash
Get-Content -LiteralPath .\SHA256.txt
```

Extract the **whole ZIP** to a new folder. Open `星露谷协作-0.8.1` there. Check that `install.ps1`, `farm_gateway.py`, `farm_receipts.py`, `farm_panel.py`, `Host` and `StardewBridge\dist\StardewBridge-0.8.1.zip` are present. If files are missing, check the archive name and extract the complete Windows bundle again. Keep each mod's `LICENSE` with its files.

## Install StardewBridge

1. Back up your save. Stop old listeners with **Ctrl+C** and wait for them to exit. Close the panel, game and SMAPI. Keep the old folder separate. Disable any other controller driving the same players.
2. For helpers and the task panel, use Python 3.15 with tkinter. Install [Jizaihou 0.10.0](https://github.com/zanex-dev/jizaihou/tree/v0.10.0) in the environment you’ll use for this controller. Skip the first command if you already have this version.

   ```powershell
   python -m pip install --no-deps "https://github.com/zanex-dev/jizaihou/archive/refs/tags/v0.10.0.zip"
   python -c "import jizaihou, tkinter; print(jizaihou.__version__)"
   ```

3. The defaults are `Codex` on P2 and `Gemini` on P3. To change them, copy your existing `farm_seats.json` or [the example](farm_seats.example.json) beside `install.ps1`. [A three-helper example](可选/双Codex与Gemini.json) uses Codex for P2 and P4. Keep one to three entries from `p2`, `p3` and `p4`. Match names exactly. Avoid duplicate names, including the host, offline characters and names differing only in case. If `STARDEW_TRIO_CONFIG` is set, the installer and scripts read that file instead.
4. Check each optional `plot` in `[left, top, right, bottom]` order. Coordinates are integers from 0 to 300 inclusive. Plots cannot share a tile. Defaults are P2 `[3,7,38,37]`, P3 `[3,43,38,74]` and P4 `[42,43,76,74]`. Check those rectangles against your own farm layout.
5. Run the installer in the extracted folder. For the default Steam location, omit `-Game` and its value. For host shortcuts alone, you can omit `-SyncNames`.

```powershell
pwsh -NoProfile -File .\install.ps1 -Game (Read-Host "Game directory") -SyncNames
```

**Sync on first helper setup, on upgrade from a names-only configuration, and after changing seats, names or plots.** The installer copies `Names` and `Plots` together to `Mods\StardewBridge\config.json` and preserves other settings. Without sync it preserves the existing file. Missing or invalid plots disable field work. The installer backs up the previous bridge under `_versions\StardewBridge_vN` in the game directory. It installs only StardewBridge. To roll back, exit the game, keep the current mod outside `Mods`, restore the backup as `Mods\StardewBridge` and use the matching controller and display add-on.

**Host voices install with the bridge.** The script copies `Host` to `Mods/StardewBridge/Host`, keeping your preferences and existing packs and adding only missing languages. For manual installs, copy the missing language folders too. Load your farm and press **V + 5** to try a line or **V + M** to mute. See [custom voices and TTS recommendations](HOST_VOICE.md#english).

Model settings stay in the controller folder. Keep `backend` and `model` in the seat file even for local schedules. Sign in only for model-backed modes. For API access, use `api_key_env` for the name of an environment variable. Keep the key out of JSON.

## Join and recover

Start the game through SMAPI, load the copy as P1 and close menus. Enter `jz_join` in the **SMAPI console**. Match the seat, character name, full decimal ID and status. Keep any minus sign. A screen ID is a different number and may change on reconnect.

The IDs below are fictional. Substitute the exact values just printed. Choose the command for the current status. If typing in the console took focus from the game, switch back within **15 seconds** of submitting a join or bind command. The bridge rechecks your request when you return. A timeout, pause or subsequent loss of focus cancels pending joins.

| Status or goal | SMAPI console command |
| --- | --- |
| `可申请` (available) | `jz_join p2 -123456789` |
| Several available characters | `jz_join p2 -123456789 p3 234567890 p4 345678901` queues them one at a time. Check each result. |
| `屏 2，手动控制` (already playing on local screen 2) | `jz_join bind p2 -123456789 2` confirms this exact character and screen. Leave human players under manual control. |
| Stop joining and release all helpers | `jz_join cancel` leaves split-screen open for manual control. |

Wait for `已确认` (confirmed) for each selected helper. Avoid duplicate requests. If a join times out or loses focus, run `jz_join` again. Complete or exit an unfinished character screen before retrying. If necessary, join through the game's local co-op screen first, then bind that character. Close any open cabin inventory. Check for occupied characters, duplicate names, missing cabins even for idle farmhands, unfinished characters or a full set of local screens. Resolve the cause before trying again.

**F7** stops bridge input, cancels requests, work and supply chest access, and releases helper screens to manual control. Manual input on a helper screen releases that helper and interrupts their team schedule. After a disconnect, reload or release, check `jz_join` and bind the current character and screen again. On a normal day change, wait for the bridge to recheck the same local players. Old orders do not carry over.

## Verify the controller

In PowerShell beside `farm_help.py`, run `host` first. Copy `save` (including the trailing digits) and `pots.player` into the prompts. Set both variables again in any new window. Substitute your chosen seat for `p2`.

```powershell
python -X utf8 farm_help.py host
$env:STARDEW_TRIO_SAVE = Read-Host "Save folder name"
$env:STARDEW_TRIO_HOST = Read-Host "Host character name"
python -X utf8 farm_help.py farm
Start-Sleep -Seconds 5
python -X utf8 farm_permissions.py capabilities p2
```

Check `ready` and `players` in `farm`. The capabilities query reports the helper's map, phase and available actions. Watering and harvest require the helper on the farm with an authorized plot. Switching to PowerShell can take focus from the game. Run the last two lines together and switch back to the game during the five-second delay to see what is available while the game is in focus.

Open the panel with `python -X utf8 farm_panel.py`. For model-backed help instead, start `python -X utf8 farm_help.py assist` or use `listen` for replies only. Wait for **求助模式已启动** (listener started) and an available helper. Earlier requests are skipped. **F6 replaces the previous help call and keeps all pot orders, including daily rounds.** A helper who accepts in assist mode tries to reach the call site or a neighboring tile.

The daily schedule can handle F6 and optional F5 requests locally. See [help requests and idle time](PLAYER_GUIDE.md#help-requests-and-idle-time). Idle model requests default to zero and may incur charges when enabled.

For a host-only check, stand next to an ordinary wood or stone chest and point at it. Press **F9** to designate it for bait. Press again on the same chest to clear it. Changing the bait chest cancels pot orders and keeps your F6 call. **Ctrl+Shift+F6** separately authorizes or releases a farm supply chest.

## Try farm work or a trip

Stop the listener with **Ctrl+C** and wait for it to exit. Open the panel in the same PowerShell window. Run one schedule or trip at a time. Start with helpers idle on the farm or in their cabins.

- In **[农活 · Farm work](PLAYER_GUIDE.md#daily-farm-work)**, start with one day and check the selected helpers, plots and daily action limit. Refills and sowing are optional. Open **种植** (planting) and check **在空锄地播种** to set a seed budget of 0–9,999g for all selected farmhands and days combined. Leave it at 0g to use existing seeds only. Click **预览农活** (preview), review the plan and click **确认农活** (confirm).
- In **生活安排** on the Farm work tab, set limits for shipments, visits, gifts and bus fares. Each starts at zero. Tilling also needs permission. Click **查看当前席长期目标** for a read-only report on the current player.
- In **[出行 · Trips](PLAYER_GUIDE.md#skull-cavern-round-trip)**, choose one helper, a short run, extended run or first-floor defense and a fare cap of 0–500g. Check bus access, the cavern door and the helper's toolbar. Click **预览出行** (preview), check the quoted fare and click **确认出行** (confirm). The helper tries to return home after leaving the mine. Storage, meals and staircases require separate permission. Read the [trip guide](MINING.md) before turning them on. The **节庆** (Festivals) tab has separate options for players already at the cavern.

Each seed purchase or ticket must also fit the helper's [gold limit per transaction](PLAYER_GUIDE.md#spending-limits). To allow a 500g ticket for P2, for example, set `"P2": 500` in `Mods\StardewBridge\config.json` with the game closed. Keep the other settings. Restart the game and enter 500 in **票价上限（金）**. Raising P2's limit also affects other eligible gold purchases.

**Return to the game within seven seconds of confirming.** Stop with **停止农活** (farm work), **停止出行** (trip) or host **F7**. A pause, loss of focus or takeover can interrupt a run. Check the game before issuing another order if a receipt is missing or uncertain. A stop cannot undo a completed purchase or action. **Monsters keep attacking after a stop in split-screen.** Take over immediately if a miner gets stuck.

At 10 pm or when the host is waiting in bed, eligible helpers try to reach their own beds and wait. The host decides when to end the day. A trip lasts one day. A multi-day schedule checks identities and dates again each morning.

## Optional Host View

With the game closed, move an older `HostView` folder outside `Mods`. Extract `HostView` from this build's `可选\HostView-1.2.0.zip` into the game's `Mods` directory. Check for `Mods\HostView\HostView.dll` and its manifest and license. Retain your previous `HostOnly` preference if desired.

Host View defaults to showing and hearing the host's perspective once every local secondary screen belongs to a confirmed helper. With P1 free to move and menus and chat closed, use **Ctrl+F2** or click **Split screen** or **Host only**. It remembers the choice. Unconfirmed screens, human players or a missing bridge API keep the normal layout. Use `hostview status` in the SMAPI console to check the active mode. Restore split-screen for personal prompts.

Install both mods from the same bundle. In host-only view, click the **Crew** bar or press **Ctrl+F3** to open or close the farmhand panel for this session. You can also hover over the view switch. The panel uses Chinese in a Chinese game and English otherwise.

Start a schedule to load the current team's memories. In host-only view, enable the Crew bar or immersive mode and leave room for the full panel. Press **Ctrl+J** or click **Journal**. Repeat to return to live activity or press **Ctrl+F3** to close. Reopen the journal to see new entries.

In host-only view, press **Ctrl+F8** or click **Hide bars** in the crew panel to hide both the crew bar and the view switch. Alerts still appear briefly. **Ctrl+F3** and **Ctrl+J** remain available. Press **Ctrl+F8** again to restore the bars. Host View saves this choice as `Immersive` (off by default).

To hide only the crew bar, close the game and set `ShowCrewBar` to `false` in `Mods/HostView/config.json`. Hover and **Ctrl+F3** still work.

## Try a minigame

After setting the host name and save folder, run `python -X utf8 farm_panel.py`. Enter a venue or interact with a machine in the game. Select a player and the **节庆** (Festivals) or **游戏** (Games) tab. Confirm one action and switch back to the game within seven seconds. **停止本席输入** stops one player's input. **F7** stops minigame input for all players and cancels their existing requests. The game can still resolve actions already underway.

At a Saloon arcade machine, choose a mode first. **整局挑战** (play this game) in **游戏** covers one current game of Journey of the Prairie King or Junimo Kart. It stops at 30 minutes or 108,000 frames, whichever comes first. Prairie King can use power-ups and spend arcade coins on upgrades. There is no automatic retry or guarantee of winning. You can also use [short arcade controls](PLAYER_GUIDE.md#arcade-challenges).

By default, farmhands cannot pay gold entry fees through the panel. Night Market purchases and the 1,000g submarine fare use the selected player's gold limit. Calico Egg purchases require a positive `CalicoEggs` limit for that player. Qi Coin and Star Token bets are disabled for all players. See [Festivals and minigames](PLAYER_GUIDE.md#festivals-and-minigames) for controls and limits.

## Build from source

**From source** you need PowerShell 7 (`pwsh`), Python and the installed game with SMAPI. Open PowerShell at the source root. Point `$game` at the directory containing `Stardew Valley.dll` and `StardewModdingAPI.dll`. Both build scripts use the game's .NET 6 assemblies. Host View also uses Harmony from SMAPI. Packaging needs both DLLs, even if you skip installing Host View.

```powershell
$game = Read-Host "Game directory with SMAPI"
pwsh -NoProfile -File .\StardewBridge\build.ps1 -Game $game
if ($LASTEXITCODE -ne 0) { throw "StardewBridge build failed" }
pwsh -NoProfile -File .\HostView\build.ps1 -Game $game
if ($LASTEXITCODE -ne 0) { throw "Host View build failed" }
python -B -X utf8 package_release.py --no-voices
```

This local build omits the bundled voices. To include all 36 official lines, replace `--no-voices` with `--voices (Read-Host "Host directory from the extracted Windows ZIP")`. The packager checks each clip against the manifests in `voices/`. The output is in `dist\0.8.1`. [Verify and extract the ZIP](#download-and-verify) before installing.

## Tested setup and limits

**Local split-screen tests.** In an isolated copy, P1 and three helpers joined, the helpers left and re-entered their cabins, and all four reached the following day. The trial supplied P1 input programmatically. Extended human play and internet multiplayer remain unverified.

**Historical results through the public 0.7.0 release.** These records used the earlier split-screen setup.

- **0.7.0 shared goals** ran for 3 accelerated days on a Windows farm copy in four-player split-screen. Two helpers carried cauliflower seeds. The team planted one tile, watered three and harvested five, then stopped as scheduled. In a separate trial, 79g bought nothing. At 80g a helper bought and planted one seed. The trial ended before the crop matured or was donated.
- **0.6.0 basic scheduling** ran for 28 accelerated game days on a farm copy, from Spring 5 through Summer 4. It stopped on Summer 5. The season change used a light workload.
- Windows, Stardew Valley 1.6.15, SMAPI 4.5.2, StardewMCP 0.8.0, Python 3.15 and Jizaihou 0.10.0. Tests used a copy of a save with prepared dates, positions, equipment and venues. We checked separate redemptions and fishing stops in three-player split-screen. Single-player checks included the first SquidFest prize, submarine fishing, a race pick, a Luau contribution, the maze chest and a Winter Star gift. In four-player split-screen all three farmhands mined at once. Stopping P4 left P2 and P3 running. Host F7 stopped all input. P4 descended from floor 70 to 73 and returned to the entrance. We did not repeat the 0.5.0 four-player minigame tests or test online multiplayer.
- An earlier basic scheduling test ran for three days with four local players on a farm copy. We prepared crops, advanced the clock and simulated the host’s decision to sleep. Helpers shared watering work, skipped watering in rain and stopped at the end of the third night. We tested model priorities with simulated replies.
- In a separate four-player test with prepared equipment, P2 walked from the cabin to the bus, paid 500g and entered Skull Cavern. A full bag triggered an early return on floor 3. P2 took the bus home. We advanced the clock to 10 pm and verified that P2 waited in bed for the others.
- P2 and P4 shared a Codex login while P3 used Gemini. One Gemini call failed on the first run. All three concurrent inventory queries succeeded on the next run. Response times depend on the service and account limits. P4 also answered a direct request as the only configured farmhand and was tested placing and removing an item at the Forge.
- The Chat Completions connection was tested only with a local mock service. Try one farmhand first. The selected model may receive game state, chat and task details.
