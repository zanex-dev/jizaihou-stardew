# Jizaihou for Stardew Valley · 0.8.1 player guide

[简体中文](星露谷求助.md) · [Windows setup](INSTALL.md) · [First launch](#first-launch) · [Farmhands and models](#farmhands-and-models) · [Host shortcuts](#host-shortcuts) · [Task panel](#task-panel) · [Shared goals](#autonomous-schedules-and-shared-goals) · [Skull Cavern](MINING.md) · [PowerShell commands](#powershell-commands) · [Troubleshooting](#troubleshooting-and-shutdown)

[Download 0.8.1 for Windows](https://github.com/zanex-dev/jizaihou-stardew/releases/download/v0.8.1/jizaihou-stardew-0.8.1-Windows.zip). This release uses a different split-screen setup from the published 0.7.0 package. Keep the mods and scripts from the same build together. You are the host (**P1**). Choose one to three existing farmhands from **P2**, **P3** and **P4**. The defaults are Codex on P2 and Gemini on P3.

To try the mod without an AI account, start with a regular wooden or stone chest on a copy of your farm. Before assigning work, stand beside it and point at it. Press **F9** to designate it as the bait chest and **F9** again to clear it. Either action clears pot orders. Any F6 call stays active.

## Choose how to play

| Goal | Setup |
| --- | --- |
| Place your own crab pots, collect catches, add bait or choose a bait chest | Stardew Valley for Windows, SMAPI and StardewBridge. The mod can also issue requests. A listener is required for replies. |
| Check crab pot assignments and player menus, then confirm actions in the task panel | Add Python with `jizaihou` and `tkinter`. Run the scripts and the game under the same Windows account. |
| Try [festivals and minigames](#festivals-and-minigames) | Enter the venue or interact with the machine as the selected player. Check the available buttons in the task panel. |
| [Schedule farm work](#daily-farm-work) or [send a helper to Skull Cavern](#skull-cavern-round-trip) | Confirm the local helpers and preview the plan in the panel. Both modes work without a model. |
| Water, harvest, move or ship items, craft, tend animals or gather | Confirm the local helpers and use [one-off commands](#one-off-jobs). No model is needed. |
| Ask models to discuss, forward or answer requests | Configure model access for each farmhand using `codex.exe`, `agy.exe` or a Chat Completions service. Daily farm work can assign F6 and optional F5 requests locally. |

StardewBridge uses the game's local split-screen mode. It publishes read-only JRP snapshots at `127.0.0.1:8771`. The [Windows package](INSTALL.md) includes the installer, controller, task panel and optional Host View. If you use Host View, press **Ctrl+F2** to show the other screens for personal choices. Leave human players in manual control.

**Check on your farmhands.** In host-only view, click the **Crew** bar or press **Ctrl+F3** to see details. Repeat to close. You can still hover over the view switch. Menus and chat hide the bar. Smaller views may show just icons. The panel resets when you return to the title screen.

**A quieter farm**  Press **Ctrl+F8** in host-only view or click **Hide bars** in the crew panel. The crew bar and view switch disappear. Calls for help and waits at a door still appear briefly. **Ctrl+F3** and **Ctrl+J** keep working. Press **Ctrl+F8** again to restore both bars. The game remembers your choice.

**Farm journal**  Use the matching Host View and bridge from the same bundle. With enough room for the panel and either the Crew bar or immersive mode on, press **Ctrl+J** or click **Journal**. Click **Older** or **Newer** to turn pages. Press **Ctrl+J** again to return to activity or **Ctrl+F3** to close. Reopen the journal to refresh it.

Start a farm schedule after loading your save to bring back the current team's firsts. The latest 24 memories can include watering a row together, waving afterward, returning from a walk, covering a teammate's plot or clearing a route after a request. Shared trips count once per pair and destination after both return. Older ledgers contribute confirmed field greetings, walks with a known destination and trips with two completed returns.

The local ledger keeps these memories by save, host and farmhand identity. The game reads a short session copy, cleared at the next day or the title screen. Bedtime diary text stays in the current report. Reading the journal lets the game keep running and makes no model requests.

**Around the farm**  With cooperation on, a helper finishing a chore may turn and wave as you walk up. Nobody chases you, and the crew does this at most once a day. A fishing companion may share a smile after a catch in the rain. If you’re still up when all the selected helpers are in bed, the last one says good night. These moments use no model calls.

**How a memory continues**  Enable **一起浇水和 F4 同行** or `--together`. Local schedules can build on the preceding 28 game days without asking a model.

- **Shared harvest**  Walk near a ripe row you once watered together. After the reminder, pick a crop within 12 seconds. Your helper prioritizes the far end and may wave when you meet. Each pick uses its normal action slot. Other work continues. Only single-harvest, hand-picked crops whose identity survives across days in the same loaded game qualify. Replanting or reloading ends this link and leaves the old entry intact.
- **Rain check**  Also enable `--fish-along`. After a confirmed catch with you and a safe return, a helper may invite you to fish again on a rainy day. Press F4 within 20 seconds to prefer that companion or use a targeted shortcut to pick someone else. Cast first. A second verified catch and return adds a dated entry. If you ignore the invitation, the normal schedule resumes, including any authorized solo fishing.
- **Welcome back**  After a confirmed day together and at least three consecutive recorded days apart, two idle farmhands may greet each other on the farm. The greeter may walk up to four steps and wave, once per team per day, using one regular action slot. Missing days and unselected yet present farmhands never count as absences.

**Optional model recall**  Tick **允许模型提起共同回忆** with a positive idle budget, or use `--free 1 --recall`. Once per helper per day, an existing ordinary idle request may include one fixed sentence about a verified experience. It omits names, dates, locations, IDs and journal text. This adds no requests but may increase prompt costs. A reply never counts as evidence of an event. This option defaults to off and clears when stopping or resuming.

**When a helper asks for a clear path**  Leave an exit from the cabin or a way to the field. The helper reports when a fresh survey shows the route is open. If the original field task is gone, the helper skips the message.

The panel opens briefly when a helper runs out of water or energy, fills their bag, is blocked or waits outside a shop. Click the bar to dismiss it early. The reminder fades after a few seconds. A companion can wait outside for up to 90 seconds.

Each row shows a helper’s name and current activity or destination. Between tasks, it shows their location and any watering, harvesting or sowing confirmed by the bridge today. These are counts of completed actions. Watering and harvesting the same tile count separately. An outing adds a line for the pair, updated as they travel, meet and come home. Opening the panel makes no model requests and uses no daily actions.

## First launch

1. Back up your save. Stop old controllers, save and quit the game. Follow [Windows setup](INSTALL.md#download-and-verify) to download and verify the package. Extract it into a fresh folder and open PowerShell 7 inside `星露谷协作-0.8.1`. Check the [roster and plots](#farmhands-and-models). Run `pwsh -NoProfile -File .\install.ps1 -Game (Read-Host "Game directory") -SyncNames` when enabling helpers, upgrading older settings, changing players, renaming a character or adjusting plots.
2. Each helper needs a cabin and a character already created in the game. Launch through SMAPI, load a copy of your farm as P1, close menus and unpause. For host-only play go to [Host shortcuts](#host-shortcuts).
3. In the **SMAPI console**, enter `jz_join`. Check the seat, name, character ID and screen ID. Choose one command below. Replace the sample numbers with the actual IDs, **including any minus sign**. If the game was out of focus when you submitted the request, switch back within **15 seconds** and keep it in focus. Check `jz_join` again for **已确认** (confirmed) beside each helper.

| Console status or goal | SMAPI command |
| --- | --- |
| 可申请 · available to join | `jz_join p2 -123456789`. For more players, append `p3 234567890 p4 345678901` on the same line to request each in turn. |
| 屏 2，手动控制 · already on local screen 2 under manual control | `jz_join bind p2 -123456789 2`. Bind only the character you intend to automate. The last number is the actual screen ID. |
| Cancel joining and release all helpers | `jz_join cancel` leaves the split screens open under manual control. |

After an interruption, check `jz_join` before retrying. Finish or close any pending character selection. Check for duplicate names, occupied characters or cabins and a free local controller slot. You can also join through the game's local co-op menu, then use `bind`.

### Identify the farm

From the folder containing `farm_help.py`, run the following in PowerShell. Use the `save` value from the first command as the save folder name. Enter just the folder name, including the final digits. Use `pots.player` as the host character name.

```powershell
python -X utf8 farm_help.py host
$env:STARDEW_TRIO_SAVE = Read-Host "Save folder name"
$env:STARDEW_TRIO_HOST = Read-Host "Host character name"
python -X utf8 farm_help.py farm
python -X utf8 farm_permissions.py capabilities p2
```

Repeat both environment settings in each new PowerShell window. Stop the controller before switching saves. Check `ready` and `players` in `farm`. Under `capabilities`, `active` means the seat was found. Check `walk`, `water` and `harvest` for actions available now. If one is false, check focus, menus, location, plot and pause status. For commands that need game focus, run `Start-Sleep -Seconds 5` and the command together, then switch back during the delay.

### Pick a mode

| What you want | Run in the same window |
| --- | --- |
| Open the task panel | `python -X utf8 farm_panel.py` |
| Let farmhands respond, travel and tend crab pots | `python -X utf8 farm_help.py assist` |
| Get replies only, without travel, pot tending or bedtime routines | `python -X utf8 farm_help.py listen` |
| Let models choose actions for confirmed helpers | `python -X utf8 farm_crew.py`. This can repeatedly call the selected models and act in game. Try a save copy first. |

Wait for **求助模式已启动** (listener started) before issuing requests. Earlier requests are skipped. Both listener modes and free play use models and may incur charges. Requests can include the help location and task. Free play can send character details, positions, chat, inventory and nearby objects. It can trigger permitted chat, travel, fishing and plot work. You can keep playing while a model answers. A change of day, manual takeover or a change in the game can invalidate a pending reply.

## Farmhands and models

To keep both defaults, go to [Sync character names](#sync-character-names). To change the lineup, copy [farm_seats.example.json](farm_seats.example.json) to `farm_seats.json` beside the scripts. Save it as UTF-8. Alternatively, set `$env:STARDEW_TRIO_CONFIG = Read-Host "Full path to seat configuration"` before running the installer or scripts. This path takes priority. Use the same configuration in each PowerShell window.

Under `seats`, keep only the farmhands you want. Use lowercase `p2`, `p3` and `p4`. Include at least one farmhand and leave P1 out. To play with just P2, start with the following example and adjust the model to one available to you.

```json
{
  "seats": {
    "p2": {"name": "Codex", "backend": "codex", "model": "gpt-6.3-astra"}
  }
}
```

| Field | What to enter |
| --- | --- |
| `name` | The farmhand's character name in the save, including capitalization. It must differ from the host's name and every other farmhand's name. |
| `backend` and `model` | Use `codex` for Codex CLI, `agy` for Gemini via the agy CLI, or `openai` for a Chat Completions endpoint. Enter a model your client or service can access. You can switch models and keep the character name. |
| `base_url` | For `openai` only. Supply an API root such as `http://127.0.0.1:11434/v1`. The controller appends `/chat/completions`. Remote services require HTTPS. HTTP is limited to local loopback addresses. Leave credentials, query strings and fragments out of the URL. |
| `api_key_env` | For `openai` only. Enter the name of an environment variable such as `MY_KEY`. Keep the actual key out of the file. If the named variable is empty, no request is sent. Omit this field for a local service that requires no authentication. |
| `plot` | Optional. Use `[left, top, right, bottom]` with integer coordinates from 0 to 300. Edges count as part of the plot. Plots must not overlap. |

The example points P4 to a local service. Replace `local-model` and `MY_KEY` with suitable settings before using it. For P2 and P4 on one Codex login with Gemini on P3, use [this alternative](可选/双Codex与Gemini.json). Restart the panel and listener after editing the configuration.

### Sync character names

**Save and quit before syncing.** Use the `-SyncNames` installation command in [First launch](#first-launch). It writes both `Names` and `Plots` to `Mods\StardewBridge\config.json` and preserves spending limits. Field work requires a valid plot. With no configuration path or local `farm_seats.json`, synchronization restores the default roster and plots.

Model URLs and keys stay with the controller. Keep `backend` and `model` in your settings even for local schedules. You can sign in when you need a model. Switching models alone requires no reinstall. Syncing creates neither characters nor split screens. After P4 joins, use `python -X utf8 farm_actions.py p4 --details` to check that player's menu.

## Host shortcuts

Use these while P1 can move freely. For **F5** and **F6**, hold **Shift** for P2, **Ctrl** for P3 or **Shift+Alt** for P4. StardewBridge leaves F8 free.

| Keys | Effect |
| --- | --- |
| **F6**, **Shift+F6**, **Ctrl+F6**, **Shift+Alt+F6** | Call for help at your current tile. The four options are automatic assignment, P2, P3 and P4. **A new call replaces the previous call. Pot orders and daily rounds stay active.** |
| **Alt+F5** | Select a crab pot on your toolbar and point at a valid adjacent water tile. A successful placement uses one pot. |
| **F5**, **Shift+F5**, **Ctrl+F5**, **Shift+Alt+F5** | From the shore, point at an adjacent farmhand-owned or unowned pot. Choose automatic assignment, P2, P3 or P4. Reassigning the same pot replaces its previous request. |
| **Ctrl+Shift+F5** | Toggle daily rounds for the selected assigned pot. The original pot must remain on the same tile for the next day's request. Returning to the title screen ends the schedule. |
| **Shift+F7** | Cancel the request for the selected pot and tend it as the host if it's adjacent and yours or unowned. The catch goes into your inventory. Rebaiting uses your own bait. |
| **Ctrl+F7** or **F7** | **Ctrl+F7** cancels just the selected pot. **F7** cancels requests, daily rounds, jobs and trip chest access, stops bridge inputs and returns helpers to manual control. Pending actions may finish. Check `jz_join` and confirm the current screen before assigning more work. |
| **Ctrl+Shift+F6** | Face or point at a free ordinary chest next to you on the outdoor farm to designate a trip supply chest. Press again from anywhere to revoke access. This is separate from the F9 bait chest. |
| **F9** | Select an adjacent regular wooden or stone chest. Press again on the same chest to clear it. **Selecting, changing or clearing the chest cancels pot orders. Your F6 call stays active.** |
| **Shift+F9** or **Ctrl+F9** | Raise or lower the host's reserve of regular bait by one. The default is two and the minimum is zero. |
| **Ctrl+Shift+F9** | Pause or resume bridge assignments and panel submissions. Game time can still advance and pending actions may finish. Stop any other controller separately. |

**Calling for help.** In `assist`, the farmhand heads for the tile where you pressed F6 or an adjacent tile. Step aside to make room. Moving away leaves the original destination in place.

**Moving between maps.** Helpers use the game's entrances and exits. Start with the farm, bus stop, town, forest or beach. Shop hours, festival closures, locked doors and occupied tiles can block travel. Each helper returns to their own cabin. Seeing another player does not restart a task. If a player blocks a tile, move aside. Check where the helper stopped before issuing a new request. For the desert and cavern use [Trips](#skull-cavern-round-trip).

**Sharing work.** Automatic assignment asks the first online farmhand in seat order. They can accept, decline or pass the request to the next online farmhand. A direct request goes only to the chosen farmhand. Different farmhands can tend different pots at the same time when assigned directly. Each farmhand works through their own queue. Automatic assignments and calls for help wait for everyone to be free. New requests stop at 10 pm or when the host waits for others in bed.

**Pot ownership.** Use **Shift+F7** on pots you placed. Farmhands tend only their own pots or unowned ones. Assign an owned pot directly to its owner and leave a clear tile on the shore. A catch that will not fit in the bag stays in the pot. If the farmhand runs out of bait, they may collect the catch without rebaiting.

**Shared bait.** Farmhands try their own bait first. If they have none, they can take one piece of regular bait from the designated chest on the same map. Check the task result if the chest is busy, its contents are still syncing or only the reserve is left. Returning to the title screen resets the chest selection and reserve.

### Optional host voice

The Windows installer places `Host` next to `Mods/StardewBridge/StardewBridge.dll` with 12 lines each in Chinese, English and Japanese. Load your farm. Hold **V** on the host screen to show the shortcuts. Release it to hide them. With no pack installed, the usual text prompts still work.

| While holding V | Action |
| --- | --- |
| **1 / 2 / 3** on the number row | Share watering, step into a shop or say the path is clear |
| **4 / 5** | Call it a day or say good night to Nova |
| **L** | Cycle through installed Chinese, English and Japanese voices |
| **M** | Mute immediately or unmute |
| **Up / Down** | Change volume by ten percentage points |

Manual lines never assign work. F4 voices requests and withdrawals separately. Within six seconds of a fishing invitation, F4 or the inviter's shortcut uses the fishing reply. Asking for help, delegating a crab pot, canceling all work and selecting a bait chest also have lines. A line already playing or started within 1.25 seconds prevents another from starting. Gameplay continues.

Playback is local. Voice volume starts at 65% of the game's effects level. Preferences are stored in `Host/settings.json`. A language folder such as `Host/en-US` contains `voice_pack.json` with a matching `language` and a `clips` array. An entry like `{"scene":"good_night","wav":"wav/night.wav"}` plays a local WAV. Multiple entries for the same scene rotate. Use 16-bit mono PCM at 24 kHz, up to 512 KiB per clip and 64 clips per language. No synthesis service is needed. To change “Good night, Nova!” see [voice credits, custom clips and TTS recommendations](HOST_VOICE.md#english).

## Task panel

Open the relevant in-game menu as the player who will act, or move the two players to adjacent tiles. Start `python -X utf8 farm_panel.py` from a window where you've set the [save and host](#identify-the-farm).

1. Select P1 or an enabled farmhand at the top. Check the character, location and current menu.
2. Check the bait chest and crab pot assignments on the left. Select an action on the right.
3. Review the target and cost at the bottom. Click **确认执行** (confirm and run) to send the action. Before sending, press **Esc** or click **取消** (cancel) to clear your choice.

**Building and renovation previews are free.** Confirming construction, renovations or crafting can spend gold or consume materials. A payment from a shared wallet changes the balance for the whole team.

### Reading the Chinese labels

| On screen | Meaning |
| --- | --- |
| 房主 · 自动分配 · 未启用 | Host · automatic assignment · disabled seat |
| 共享鱼饵箱 · 库存 · 保留 · 可用 | Shared bait chest · total stock · reserved · available |
| 蟹笼工单 · 每日 | Crab pot assignments · daily rounds |
| 等待接单或到场 · 等待箱锁 | Waiting for a farmhand to accept or arrive · waiting for access to the chest |
| 等待玩家确认 · 确认执行 · 取消 | Awaiting your confirmation · confirm and run · cancel |
| 等待游戏回执 | Waiting for a response. Buttons can disappear briefly. Do not submit twice. |
| 请求已受理 · 操作进行中 | Request received or action in progress. Check the same player for the outcome. |
| 操作已完成 | That step finished. Reaching a shipping bin still leaves the shipment to verify. Exiting the mine still leaves the trip home. |
| 已停止 · 操作受阻 · 请求被拒绝 | Stopped, blocked or rejected. Check where the player is and whether any items were used. |
| 结果未确认 | Outcome unknown. Check the tile, bag, balance or chest before doing anything else. |
| 派单已暂停 · 已连接 · 等待连接 | Assignments paused · connected · waiting for a connection |
| 刷新 · 当前没有可用操作 | Refresh · no actions available for the current player and menu |
| 预览 · 开工 · 超出单笔上限 | Preview · start construction · exceeds the spending limit for one transaction |

### Choosing a tab

| Tab | What to do |
| --- | --- |
| 工坊 · Workshop | Open the sewing machine, Forge or dye pots. Release Shift and follow the prompts to place materials. Check the preview, random effects and Cinder Shard cost. Once crafting finishes, collect the held item. **Opening the color picker at the dye pots consumes all six dyes.** Adjust the color and confirm. |
| 建筑 · Buildings | Open Robin's farm building menu. For an eligible coop or barn, choose **预览** (preview). Check the coordinates, build time, price and materials in the player's inventory before choosing **开工** (start construction). |
| 改造 · Renovations | After the second house upgrade, have the homeowner open Robin's renovation list. Preview the change in the panel, check the selected area and obstructions, then confirm or exit the preview. |
| 递物 · Hand over an item | Stand on adjacent tiles on the same map. Check the item, quality, inventory slot and recipient. Offer one item. **等待答复** means the recipient must answer in the game. Check for acceptance, cancellation or refusal. If the outcome is unknown, check both inventories. |
| 家庭 · Family | For a proposal, two single players must stand next to each other and the proposer must hold a Wedding Ring. The button opens the game's prompt. The proposer decides whether to ask and the recipient answers in the game. For birth or adoption, wait for the game to ask. Each player makes their own choice on their own screen. |
| 节庆 · Festivals | Invite a nearby player to dance, check your egg count, arrange a shared Grange Display or fish through the ice. When the group is ready to leave, select each player in turn and choose **准备离开** (ready to leave). |
| 游戏 · Games | Interact with the machine or booth first. Check the entry fee, remaining attempts and score. For the two arcade machines, choose a short action or an [arcade challenge](#arcade-challenges). |
| 农活 · Farm work | Select the helpers and plots for [daily farm work](#daily-farm-work). Review the days, daily limits and optional seed budget before confirming. |
| 出行 · Trips | Select one helper for a [Skull Cavern round trip](#skull-cavern-round-trip). Preview the fare, destination and mining plan before confirming. |

If no buttons appear, click **刷新** (refresh). Check the hint, menu, materials, empty slots and selected character. Refresh and choose again after a price, menu, player or day change, or if the snapshot expires. A result stays with its original seat. Handle letters, item claims, proposals and unfamiliar menus yourself. **Ctrl+F2** restores split-screen when using Host View.

### Daily farm work

Stop `assist`, `listen` or free play and wait for the controller to release `crew.lock`. If you stopped it with `crew.stop`, move the marker aside once the process exits. Follow [First launch](#first-launch) to confirm the helpers, save and host.

1. Make sure the helpers you want are idle in their cabins or on the farm. Close their menus and conversations. Run `python -X utf8 farm_panel.py` and open **农活** (farm work). All boxes start unchecked. For four players, [enable P4](#farmhands-and-models) first.
2. In the left column, select your farmhands, the number of days including today (1–28) and the daily limit per helper (1–64, default 8). Click **预览农活** (preview). Check the names, estimated tasks and plot coordinates. Adjust each helper's `plot` for your farm map before you start. Previewing only reads game state.
3. Click **确认农活** (confirm) and switch back to the game within seven seconds. This authorizes the selected helpers and plots for the chosen days in this session. Rain, crop growth and supplies can change the plan.

Expand **种植** for planting, **协作** for F4 walks and F5 pots, **模型与出游** for model options, **自主生活** for shared goals and **生活安排** for team limits. The strip above the plan keeps model costs visible when sections are closed. You can expand or collapse a section without losing your preview.

Helpers walk outside, pick ripe crops by hand and water dry plants. They check bag space, water and energy. Each tile attempt counts toward the limit. Harvests stay in the helper's bag. When no work is available they wait for changes. The default schedule leaves storage, shipping and eating to you. **Seed purchases are off by default.**

Update the bridge and controller together. Helpers check the farm route from their cabin exit or current tile to a square beside each crop. They can work elsewhere while a plot is fenced off. The preview and ledger show a blocked target and a nearby obstacle. Opening a route lets the current schedule reconsider the plot without spending attempts on unreachable tiles. Helpers do not remove obstacles.

If the controller briefly loses its daytime feed, it waits up to 15 seconds for fresh farm, map and player readings under the original authorization. It checks outstanding requests by their original IDs. F7, manual takeover or a change of players stops the schedule. After a timeout, check the ledger and preview the remaining work before resuming.

- **允许在所选责任田间接力** (share work) allows another selected helper with spare capacity to take over confirmed unfinished watering or harvesting once after rechecking the plot and permissions. Sharing is off by default. Only selected plots participate.
- **摸室外畜禽** (pet outdoor livestock) is also off by default. Before 7 pm, the team can spend one task on a single batch of animals belonging to the acting helper or to nobody. Animals inside coops or barns need separate care.
- **按需去水边补水** (refill as needed) lets a helper with an empty watering can try to reach water on the farm when their plot needs watering. Each helper can try once a day.
- **在空锄地播种** (sow on empty tilled soil) uses eligible normal-quality seeds from the helper's bag. Helpers finish existing work first. Even with sharing enabled, a helper sows only on their own plot. Enable tilling separately to let the helper prepare empty tiles.
- Only `done` tiles count toward production. A wet tile or a crop with nothing left to pick can be `skipped`. Only `remaining` tiles still needing work can pass to a teammate. Helpers never retry `unknown` automatically. A skipped or uncertain harvest cannot authorize shipping or automatic replanting there that day. Check the field, pack and balance after a blocked route or uncertain purchase.
- At 10 pm or when the host starts waiting in bed, each selected helper tries to return to their own cabin, reach their bed and go to sleep. The host and other players decide for themselves. After a normal overnight transition the bridge rechecks characters, screens and the date. Work resumes from fresh field data and ends on the morning after the last day.
- Click **停止农活** (stop), close the panel or press F7 to cancel future work. Pausing with Ctrl+Shift+F9, losing game focus or manually taking over a selected helper also ends the whole run. Changing saves or returning to the title requires a fresh confirmation. The game can still complete actions it has already received, including sleep requests. Take over if a helper gets stuck.

The panel lists players still viewing shipping results, level-up menus or next-day messages and waits up to two minutes. Handle the host's screen first. Once the host closes the game's standard earthquake notice, each helper who went to sleep automatically on this run and is still on the same screen can dismiss the matching notice once. Handle all other messages, choices and results on each screen. If manual input cancels the schedule, finish the prompts and preview the remaining days again.

#### Help requests and idle time

Press **F6** while you can move freely. Keep playing as the host. A notice names the farmhand on the way. Arrival is confirmed at the original meeting spot or a neighboring tile, even if you have moved on. A blocked route gets a short chance to clear before the warning appears. These notices use Chinese in a Chinese game and English otherwise. **F6 replaces the previous help call.** You can call one helper while another tends a pot.

The **队友动态** section shows the six latest updates on calls, pots, shared work and walks that day. The last line is highlighted. Use **前一天** and **后一天** to browse days with entries, or **看最新** to return to the latest day. The panel also keeps morning plans, evening summaries and outings for up to 28 days in the current run. A new preview or a change of save clears this view.

Daily farm work accepts new F6 calls. Enable **接新 F5 蟹笼委托和每日续单** or pass `--pots` to include new F5 orders and orders renewed the next day. Start the schedule before placing the order. Only selected helpers participate. An owned pot requires its owner. For unowned pots, automatic assignment favors helpers on the same map close to the shore tile. If the named helper cannot tend that pot, reissue the order. Two helpers can tend separate pots, but orders for the same pot or shore tile wait for the first to finish.

The helper checks the exact shore tile and can use personal bait or the authorized bait chest. Read the actual receipt for issues such as missing bait. Helpers try to return to the farm after leaving the map. Calls and pot orders use no daily farm task slots. **Pot orders and calls can coexist.** A busy helper finishes the current job first. If both requests arrive together, the daily schedule gives the call priority.

**空闲问模型（次）** or `--free N` allows up to N idle requests per helper for the entire run, including stale or failed requests. It defaults to 0 and accepts up to 64. Charges may apply. Three helpers at 2 each can make six idle requests. Requests for the same helper are at least 30 seconds apart. The model receives game time, activity choices and team task counts. Each reply may select waiting, speaking, an emote, one step on the farm or one fishing attempt. Fishing can consume energy, bait and tackle. Each dispatched activity uses a daily action slot. New jobs take priority over pending suggestions. Resuming a schedule disables both options.

When sharing work, the scheduler reserves hard-to-reach tiles for the helpers who can reach them. It assigns shipping, mining and visits together, respecting your goal and matching as many roles as possible. This matching runs locally. Standalone free play still offers broader travel and actions. Run one controller at a time.

**When a helper needs you.** If work remains on a plot, a helper can flag an empty can, low energy, a full bag, unreachable crops or a blocked cabin exit. Look on the host screen or in **队友动态**. During a schedule each helper flags each issue at most once per day, with at least 20 seconds between farm alerts across the team. Alerts use no actions or model calls.

#### Water together and take a walk

Use the bridge and controller from the same bundle. Under **农活 → 协作**, tick **一起浇水和 F4 同行（本地）**. For a command-line preview, run `python -X utf8 farm_daily.py p2 p3 --together --limit 16`. Check the plan and add `--confirm` to start. These options work locally, default to off and reset when you resume a schedule.

**Water together.** Start at one end of a row on a helper’s plot. Once free, that helper can take the far end of the same continuous row or column. Each tile uses one daily action, subject to reach, energy and water. If you both water crops, the whole stretch is wet and you meet within two tiles, the helper can emote once that day. A charged pour registers only when the tile you aimed at changes from dry to wet.

**Take a walk.** After confirming the schedule, press **F4** while free to move. Use **Shift+F4**, **Ctrl+F4** or **Ctrl+Shift+F4** to choose P2, P3 or P4. The helper can leave their cabin and waits a tile or two away when you stop. Routes cover the farm, bus stop, town, forest, beach, mountain and saloon. Paths and opening hours still apply. Press F4 again, choose another helper or enter an unsupported area to send them home. If their starting tile on the farm is occupied, they try a neighboring tile. They resume work after the farm updates. At night the bedtime routine takes over. **F7** stops the schedule.

**A quick stop indoors.** Let your companion catch up within a tile or two before you enter the general store, blacksmith, clinic, community center, museum, mayor’s house, fish shop, ranch, carpenter’s shop or farmhouse. They wait at the last spot where you met outside for up to 90 seconds per visit. Return to the same outdoor map to continue. You get one waiting notice per walk. If you go elsewhere, time runs out or they never caught up, they try to return to the farm. They can still join you inside the saloon.

**Save a walk for later.** Each walk costs one daily action. Tick **每席每天给 F4 预留一次** or use `--together --reserve-walk` to save one action per helper for the first walk of the day. With a daily limit of eight, other tasks can use up to seven. With a limit of one, only the walk fits. Help calls, authorized pot orders and bedtime still work. This option defaults to off. Unused reservations expire and do not turn into extra farm work when you resume.

**Watch the host screen.** F4 first confirms that you sent a request. While a schedule is running, the game and **队友动态** can tell you why a helper is waiting, including a blocked cabin exit or a spent daily allowance. The game confirms acceptance when the helper starts moving or fishing with you. If they are already beside you, walk a few steps. The optional Host View shows when a helper is following, fishing with you or returning.

**Change of plans.** If you water or harvest first and the farm confirms the tile no longer needs work before dispatch, your helper keeps the action and gets no credit for it. Unsent farm work can wait while you check your inventory. If you cancel early bedtime before 10 pm, work can resume while everyone is awake and no helper has received a bedtime order. The schedule never resends an action with an uncertain result.

If you met away from the farm and your companion made it back, the local ledger remembers the last place you met on that walk. On a later day, **队友动态** can recall your most recent walk within 28 game days, matching the save, host, seat and farmhand. This memory stays on your computer.

**Fishing is optional.** Tick **同行跟钓和雨天钓鱼** or add `--fish-along` to `--together`. After your bobber hits the water, a companion can cast once per walk. On rainy or stormy days, idle helpers can each spend one extra action to fish once at a reachable farm shore between 9 am and 6 pm. They need a rod, a free inventory slot and at least 8 energy. Fishing can use energy, bait and tackle. In a balanced schedule, idle helpers also favor visits you have already authorized. Green rain skips these rainy-day plans.

With this option on, an idle helper a tile or two away may wave while a teammate reels in a fish on the farm. This costs the waving helper one regular action, at most once per team per day. It leaves the F4 reserve intact and makes no model request. A new call or a changed cast cancels the wave before it is sent.

#### Outings between farmhands

Choose at least two farmhands, allow at least one idle request per person, and tick **允许空闲助手结伴出游**. To preview from the command line, run `python -X utf8 farm_daily.py p2 p3 --free 1 --explore`. Outings default to off. Resuming a previous schedule leaves them off.

Before 6 pm, two idle helpers outdoors on the farm can make plans once per day. The first helper may stay home or suggest the bus stop, the forest or town. In rain or a thunderstorm, they save the invitation for noon, when they can step outside and consider the saloon as well. Festivals and green rain exclude the saloon. The other helper can accept or decline.

Each question uses one of that helper’s existing idle requests and may incur a charge. The prompts also include season, weather and places the pair visited together in the last 28 game days. Only trips with a confirmed meeting and two returns count. With three helpers available, recent pairs rotate before familiar partners get preference. The second helper receives a fixed destination choice. No free-form message passes between the models. Helpers can still take work while deciding. Changed orders or a 90-second timeout can cancel an invitation.

On acceptance, each helper reserves one daily action. The first steps aside after reaching the destination. The second walks to the spot just vacated. If there is no safe space, the second stays home and gets the action back. They try to greet each other and walk back to their individual starting tiles. No tickets or purchases are involved. If the panel asks you to take over, check that helper’s location before continuing.

#### Seed choices and spending

The scheduler checks that the crop has time to mature this season. It skips winter. A refill, a seed purchase, planting one tile and watering that tile each count as a separate action. Leave enough actions for watering dry soil. The shop price must match the expected price before a purchase.

| Season | Seed | Expected price each | Last planting day the scheduler allows |
| --- | --- | --- | --- |
| Spring | Parsnip Seeds | 20g | Spring 24 |
| Summer | Radish Seeds | 40g | Summer 22 |
| Fall | Bok Choy Seeds | 50g | Fall 24 |

Check **在空锄地播种** to edit **整轮买种上限（金）** (seed budget, 0–9,999g). Leave it at **0** to use only seeds already in each helper's bag. **All selected farmhands share one budget across the entire run. It does not reset overnight.** Each purchase also has to fit that farmhand's [per-transaction gold limit](#spending-limits). For example, with a shared 100g budget, the whole team can buy at most five Parsnip Seeds across three spring days.

If more seeds are needed, a helper can leave for Pierre's once per day, from 9 am to before 2 pm, skipping Wednesdays. A visit can buy at most eight seeds. Check the helper's bag and your balance after an interrupted purchase before trying again.

#### Autonomous schedules and shared goals

Start with a three-day Community Center preview and a zero seed budget. If a readable bundle needs a cauliflower and one is already growing, the crew counts it. Check the morning assignments and evening reports for progress and remaining needs. Schedules allow up to 28 days. Try a single day first.

Open **农活 → 自主生活 → 本轮目标**. This option starts off. Select the assistants, number of days and daily limits. Set a preference for each assistant, preview the work, check the permissions, then confirm and switch back to the game within seven seconds. Preview again after changing a role or budget.

| Goal | How the crew plans |
| --- | --- |
| 自由分工 · Flexible team | Generalists rotate based on completed tasks of the same kind earlier in this run. Growers favor watering and targeted planting. Ranchers favor outdoor animal care. Miners and social helpers favor authorized trips and visits. Everyone can do field work when free. |
| 社区中心 · Community Center | Only readable rooms available to the host are considered. For bundles with alternatives, the crew favors materials already held, existing crops and plants that can mature this season. You handle quality requirements, payments and donations. |
| 铜工具 · Copper tool, 鸡舍 · Coop, 首次扩建 · First house upgrade | Estimates use base costs for one copper tool upgrade, a basic coop or a first house upgrade. For copper bars the crew also checks ore and coal for a regular furnace. The cash shortfall uses the first selected helper’s wallet. Check eligibility and prices in the game. |

Setting a goal grants no extra permissions. Allow relays, petting, planting, spending, trips, storage, food or gifts separately. A preparation goal prioritizes an approved miner when minerals are missing. An explicit mining priority can send a miner independently. Cash remains spendable. You decide when to smelt, donate, upgrade or build.

For targeted planting, tick **在空锄地播种** and choose **补种收集包**. This selects the Community Center goal. Switching away disables targeted planting and resets the seed budget. Selecting the goal alone leaves your planting strategy unchanged. Keep the seed budget at zero to use only seeds on hand.

- Planning counts ordinary materials carried by selected helpers plus the designated chest if trip storage is authorized. Each live crop on the farm counts as one future unit, even outside the assigned plots. Helpers do not take seeds from each other or search other chests.
- The crew handles one targeted tilling, seed purchase or planting action at a time, then checks again. It prefers soil with fewer weeds in the eight surrounding tiles. A lost plant can be replaced within the existing limits. To allow only one seed, give the team a single seed and set the purchase budget to zero.
- Only verified spring, summer and fall hand-picked crops with time to mature qualify. Trellises, scythe crops and unknown varieties are skipped. Cauliflower, melons and pumpkins are limited to one plant when none of that crop exists anywhere on the farm, including dead plants.
- Current ordinary bundle ingredients, including alternatives, are excluded from scheduled shipping and gifts. Incomplete readings suspend both. If the center is closed, complete or replaced by Joja, no crops are targeted and no bundle stock is reserved. Other approved tasks continue.
- The panel keeps one morning assignment and one evening summary per day for this run. Ordinary progress updates only the current message. Summaries count verified outcomes. Journals and rotation history stay local to this run. A new preview clears the previous reports.

This three-day preview enables no purchases, shipping or external models. Add `--confirm` after checking the plan.

```powershell
python -X utf8 farm_daily.py p2 p3 p4 --days 3 --project community --role-p2 rancher --role-p3 grower --role-p4 neighbor --sow --strategy community
```

#### Work, visits and spending

The table above lists the basic seeds. Choose **先用库存** to prefer seeds already in each bag or **估算收益** to compare the expected value of remaining harvests minus seed cost. The latter can favor buying a different seed if you set a budget. Spring also supports potatoes, blue jazz and tulips. Summer adds tomatoes, blueberries and hot peppers. Fall adds eggplants, yams and cranberries. **逐格开垦** lets helpers hoe clear ground on their own plots, one tile at a time.

In **生活安排**, select a priority and set the caps below. Each starts at zero and applies across all selected helpers and days. A trip, visit or shipment each uses one daily task. A helper can take one role at a time while teammates continue their work.

| Setting | Scope |
| --- | --- |
| 出货 · Ship up to 999 units | Ship only confirmed new produce that day from the supported crops, excluding flowers. Keep the original count. Skip mixed quality, ambiguous stacks and special items. Normal overnight payment applies. A blocked route with an unchanged bag ends shipping for that helper that day. |
| 走访 · Up to 28 visits | Send one helper per day between 9 am and 3:30 pm. Birthdays take priority. Take over for questions, events or other menus. |
| 送礼 · Up to one gift per visit | Allow an existing normal-quality Daffodil, Parsnip, Potato, Tomato, Hot Pepper, Red Cabbage, Eggplant, Bok Choy or Tulip. Only a like or love already discovered by that player qualifies. Otherwise the helper just talks. |
| 车费 · Bus fares up to 14,000g | Set a positive amount to enable at most one short run per day. Pick a helper or rotate eligible players. Leave before 3 pm with a driver or permission to drive, equipment and sufficient funds. Each ticket must fit both 500g and the seat limit. Enable storage and food separately. Scheduled trips never place staircases. |

**Shipping and clearing a path require separate approval.** Scheduled work finds a reachable full-size shipping bin and opens that helper's in-game shipping menu. The helper ships confirmed new units one at a time when they share a stack with older stock. A whole stack can go in one click if all of it was approved. Check the pack and bin before doing anything else if the receipt is unclear.

If a plot is blocked, stop the schedule, select a helper standing on the farm and open **开路** (Clear path). Choose **查看出货路线** (Inspect route). Check the listed tiles, tool and energy cost before confirming. Return to the game within seven seconds. The helper uses a hotbar pickaxe for up to three small rocks or weeds, one swing per tile. The limit is 90 seconds with 22 energy held in reserve. Check every tile because the path can extend outside the assigned plot. Clearing a route ends there. New schedules keep previously harvested produce in the bag.

Select a player and click **查看当前席长期目标** for a read-only report on bundles, tools, housing and building materials. The host sees only progress available through StardewBridge. Verify costs in the game. The report never donates, upgrades or spends.

Try `python -X utf8 farm_daily.py p2 p3 p4 --days 3 --limit 12 --goal mining --miner p2 --tickets 500 --ship 4 --visits 2 --gifts 1` for a preview. Append `--confirm` to start. Other options include `--till`, `--sow --strategy stock`, `--sow --strategy profit`, `--store` and `--meal`.

#### Schedule from PowerShell

The first command previews three days of shared work with refills and sowing from existing supplies. The second starts it. Omit `p4` if that seat is disabled.

```powershell
python -X utf8 farm_daily.py p2 p3 p4 --days 3 --limit 8 --relay --refill --sow --gold 0
python -X utf8 farm_daily.py p2 p3 p4 --days 3 --limit 8 --relay --refill --sow --gold 0 --confirm
```

Use `--refill` and `--sow` independently. With `--sow` you can set `--gold` to an integer from 0 to 9999. Add `--pets` for outdoor animal care. Press Ctrl+C to stop.

Both the panel and the command line plan locally by default. Check **询问模型优先项（可能计费）** or pass `--models` on the command line. Once you confirm, the scheduler can ask each eligible helper's model for a priority at most once a day. Changing the checkbox requires a new preview. It clears when the run ends. Charges may apply. The prompt contains team size, task counts for that helper and the selected priority. Local scheduling handles timeouts or invalid answers. A model cannot authorize additional actions.

### Skull Cavern round trip

**出行** (Trips) sends **one confirmed farmhand** from their cabin or the farm for the day. Stop daily work, free play or the listener first. The host and other players keep control. Keep the miner's screen visible. **Monsters keep attacking in split-screen after a stop.**

1. Repair the bus in the game. On a regular day, unlock the Skull Cavern door with the Skull Key first. The game checks access during the Desert Festival. Put a sword on the farmhand's toolbar and add a pickaxe for mining. Start idle with more than half health, more than 22 energy and at least one empty inventory slot.
2. Open **出行**, select P2, P3 or P4, and choose one of the plans below. Allow time to reach the bus stop and the door. If the helper arrives too late to enter, the controller attempts the return trip.
3. Set **票价上限（金）** (fare cap, 0–500g). The default 0g allows only a free ride. The usual 500g ticket requires both a 500g trip cap and a [per-transaction limit](#spending-limits) of at least 500g for that player. Check the displayed price even on festival days. With a shared wallet, one helper's fare reduces the team's balance.
4. Click **预览出行** (preview trip). Check the character, destination, fare and supplies. Click **确认出行** (confirm trip) and switch back to the game within seven seconds. This authorizes one outbound ticket at the quoted price. If the driver is unavailable and the player cannot drive, the helper stops at the bus stop.

| Plan | Latest start at the door | Limits including the exit attempt |
| --- | --- | --- |
| 短程下矿 · Short run | Before 5 pm | Aim for floor 4. Up to three descents, 120 seconds, 36 pickaxe swings and 24 sword swings. The helper selects a pickaxe from the toolbar if needed. |
| 首层迎战 · First-floor defense | Before 7 pm | Defend on floor 1, then try to leave. Up to 30 seconds and 24 sword swings. |
| 长程下矿 · Extended run | Before noon | Aim for floor 30, up to 480 seconds, 120 pickaxe swings and 72 sword swings. |

Trips leave storage, meals and staircases off by default. Stand next to an ordinary farm chest as host and press **Ctrl+Shift+F6** to designate it. Press again or use F7 to revoke. F9 authorizes bait separately. Check **存取物资箱** for ordinary material storage and **按需进食** for meals. Together they allow a Salad pickup. Only extended runs offer **允许放梯**. See [trip supplies and limits](MINING.md).

Low health, low energy or a full bag can end a run early. After a verified return to the cavern entrance, the helper tries to leave, ride the bus back and walk home. Check the map, wallet and pack at each stage. At 10 pm or when the host waits in bed, the helper tries to go to bed. The journal stays local to this run. The host decides when to end the day. Trips never repeat automatically the next morning.

**停止出行** (stop trip), closing the panel, manual takeover, loss of game focus or host **F7** stops further commands. A walk, purchase or other action already sent may finish. There is no automatic refund or rescue. Check the player's location and balance before trying again. If the helper is still underground, take over immediately. The [Festivals tab](#skull-cavern) offers separate controls at the door and inside the mine.

### Festivals and minigames

**Check the suggested roles.** Choose a player at the festival and click **获取本地建议** (get local suggestions). The Festivals tab looks at the selected player's location, event phase and mine floor. For example, P2 can go first, P3 can guard the entrance and P4 can wait outside. If a teammate is injured, a nearby player can cover them while they heal or leave. Suggestions are for online farmhands. The host keeps control. **查看 P4 当前操作** refreshes P4’s available buttons without choosing or starting an action. Suggestions expire after 30 seconds. Refresh when the scene changes.

**Asking a model is optional.** Suggestions use local rules by default. Click **询问模型…** and then **确认询问一次** within 30 seconds to ask the configured models for one round. Each eligible farmhand in the same scene sends action codes, the number of nearby farmhands and relevant numbers such as level, health and energy. The request omits character names, save names and dialogue. Remote models may charge for requests. Canceling ignores replies and cannot recall requests already sent. The team uses local rules immediately in danger, at low health or energy, or while someone is guarding or covering. An invalid reply also falls back to local rules. Run `python -X utf8 farm_actions.py p2 --plan` for local suggestions based on P2's scene. Add `--models` to authorize model requests for that round. Both commands only display suggestions.

Open `python -X utf8 farm_panel.py`, select the player, choose an action and click **确认执行** (confirm). **Switch back to the game within seven seconds.** Alt+Tab helps avoid an accidental click. The bridge checks the player's current scene and budget before applying the request. If a request expires, check the current game state before trying again.

**停止本席输入** stops that player's controls. **F7** stops all players' minigame input and cancels all requests, including daily rounds. Game clocks keep running. Releasing a charged shot or claw can still trigger it. Stopping input does not refund a paid fee or stake. **取消** cancels a selection before you send it.

| Activity | Controls and results |
| --- | --- |
| Desert Festival races | Unlock the bus and enter the festival. Pick one racer for free at the booth. When the panel shows a pending prize, select the winning player and return to the booth. Finish the dialogue and confirm each stack of Calico Eggs. Check your bag before closing the menu. Handle prizes without buttons in the game. |
| Desert Festival requests and ratings | Accept Willy's request, catch the required fish and speak to Willy as directed by the quest. Each player can submit the team's best rating to Gil once a day. A best rating of zero means you cannot submit yet. Spend eggs at the shop one item at a time. |
| Marlon's challenges | Talk to Marlon at his booth, twice if needed. Check the objectives and rewards, then agree on a challenge. **The team shares one choice per day.** Track progress at the festival or in Skull Cavern. The game grants rewards. The panel keeps the result it observed that day. Check your bag and reward menus if the egg count differs. |
| Skull Cavern | Confirm a [cavern action](#skull-cavern) at the door or after entering. Search one floor, defend, cover a teammate, eat once, leave, descend up to three floors or aim for floor 30. Stay ready to take over. |
| Trout Derby | Fish in Cindersap Forest. Take Golden Tags to the booth with a free inventory slot. Confirm one tag per exchange. Check the remaining tags and lifetime total redeemed. |
| SquidFest | Check today's catch count at the beach. Tiers require 1, 3, 5 and 8 squid on day one, then 2, 5, 7 and 10 on day two. The booth issues all eligible unclaimed tiers together. Collect each stack from the resulting menu and check your bag. Handle items without buttons in the game. |
| Night Market | Approach the Magic Shop Boat or Decoration Boat to shop with gold. Enter the submarine, approach the captain and confirm the 1,000g fare. Wait for the hatch to open. Surfacing ends the trip. If there are other passengers, agree on diving and surfacing in the game. After the mermaid show, stand near the shells to play them one at a time. |
| Luau | Stand by the pot. Check the slot, quality and remaining quantity before adding one item. After contributing, the host can check Lewis's location and talk to him once everyone is ready. Confirm the start in the game and advance the tasting dialogue one page at a time. |
| Dance of the Moonlight Jellies | Check who is at the beach. The host should speak to Lewis. If he only greets you, finish the dialogue and speak to him again. The host confirms the start in the game. |
| Spirit's Eve | Leave one inventory slot free and select the walk to the maze chest. The player follows a route using the configured movement keys for up to 90 seconds. Manual input or an obstruction stops the walk. Stand still to try again. Confirm opening the chest separately. Check your bag for a Golden Pumpkin in odd years or a Prize Ticket in even years. |
| Feast of the Winter Star | Approach your recipient and check the item, quality and remaining quantity before giving one. Continue the conversation and read the gift notice. The panel keeps the inventory increase it observed during the scene. |
| Flower Dance | Stand beside another player and open the invitation. Both the sender and recipient make their own choices in the game. Check the partner shown for each player. |
| Stardew Valley Fair | Stand beside your display and open it. Place one item at a time into the first empty slot. Close the display and have the host speak to Mayor Lewis to start judging. Talk to him again to collect Star Tokens. Retrieve every item before leaving. |
| Fair purchases | Stand by the booth. Star Tokens cost 50g each. Enter a quantity, then confirm the total or cancel. Read the receipt if it appears. Leave a free slot to redeem one prize at a time. Choose the Stardrop yourself in the game. A fortune reading costs 100g once per player per year. |
| Fair booths | Fishing and slingshot cost 50g per game. Move toward the water first, then confirm one cast. Check the bobber's landing tile. The slingshot fires one shot per request. The strength test waits for the meter to peak. On the wheel, choose the color and confirm the stake separately. |
| Festival of Ice | Face a hole two tiles away. Check that the predicted landing tile is fishable before casting. Assistance lasts up to 35 seconds for one cast. Check your catch count and the mayor's announcement. For a first win, collect each reward separately. Once the tray is empty, confirm the game's OK button and finish the dialogue so everyone can return to the farm. |
| Journey of the Prairie King | Move, shoot, combine movement with aiming, or use an item. Aim assistance tracks visible enemies for up to 480 frames. A [full-game challenge](#arcade-challenges) can spend arcade coins on upgrades. |
| Junimo Kart | Choose a mode, start a run, jump briefly or hold a jump. Try up to 480 frames of jump assistance or a [full-game challenge](#arcade-challenges). Check your score and stage. |
| Darts | Talk to the pirate after 8 p.m. on an even day without rain. Pick a target for one throw. Reach exactly zero to win. The first three rewards allow 20, 15 and 10 darts respectively. Later games allow 20 darts with no more walnuts. Finish the dialogue and check the team's dart rewards dropped (up to three), total Golden Walnuts found and current balance. A teammate can pick up the reward. |
| Crane game | When the movie theater machine is free, confirm 500g for three tries. Each new game requires a separate confirmation. Choose the horizontal position, then the vertical position before time runs out. Claim eligible items individually from the rewards menu. Check inventory space and handle special items yourself. |
| Casino | Enter the casino with your Club Card and Qi Coins. Confirm the 100-coin or 1,000-coin table within your remaining budget. Bet 10 or 100 on one slot spin, or hit or stand in CalicoJack. Check the balance after settlement. A new hand requires a fresh confirmation. |

**Fair purchases start disabled for everyone, including the host.** Exit the game, add `"FairGold":{"p1":5000},"FairPrizes":{"p1":100}` to the top level of `Mods\StardewBridge\config.json` and restart. Keep the other settings. In this example P1 can spend up to 5,000g per token purchase or fortune reading and redeem a prize worth up to 100 Star Tokens. The regular gold cap also applies to gold purchases. Use lowercase seat names. Each confirmation can spend up to the limit again. Gold spent from a shared wallet affects the whole team.

**Betting starts disabled for every player.** To enable it, exit the game and edit `Mods\StardewBridge\config.json`. Keep your roster and gold limits. For example, add `"ClubCoins":{"p1":200,"p2":10}` for casino bets and `"StarTokens":{"p1":20}` for the fair wheel. Use lowercase seat names. Only positive integers allow bets. The limit covers total stakes placed through the bridge during the current day and save session. Winnings do not replenish it. The bridge counts a CalicoJack hand once, when it starts or when you first take control. A new day or reloading the save resets the count. Manual bets are outside these limits.

**Dialogue.** Once the full text appears, the panel can advance the race prize notice and turn one page at a time with Marlon, some characters at the Luau and Winter Star, and Lewis when the host attends the Moonlight Jellies. Handle questions and any pages without buttons in the game.

**Festival shops.** Release Shift, put down any held item and leave a free inventory slot. Scroll one row at a time. Check the price, balance and slot before confirming a single item. Handle recipes, mixed payments and purchases with extra effects in the game. If a receipt asks you to verify delivery, check the cursor, bag and balance before trying again.

**Calico Egg purchases start disabled.** To let the host spend up to 20 eggs per purchase, quit the game and add `"CalicoEggs":{"p1":20}` to the top level of `Mods\StardewBridge\config.json`. Keep the other fields and restart. Use lowercase seat names. Missing or nonpositive values disable purchases. Each confirmation can spend up to the limit again.

### Arcade challenges

Interact with an arcade machine in the Stardrop Saloon. Select the player and open **游戏** (Games). Choose the game mode first. Once the machine is ready, select **整局挑战** (play this game), click **确认执行** and switch back within seven seconds. A confirmation covers **one player's current game for up to 30 minutes or 108,000 frames, whichever comes first**. The panel shows frames remaining. A challenge can end in a loss. It will not start another game automatically.

- **Journey of the Prairie King** moves, aims, shoots, collects pickups and can use held power-ups. It can spend **coins earned inside this arcade game** on upgrades or extra lives. Use the short controls if you want to manage those purchases yourself. Decide whether to overwrite a saved game in the game itself. Challenges are unavailable during Abigail's event.
- **Junimo Kart** supports Progress and Endless modes. It times jumps for gaps and obstacles, waits through respawns, maps and cutscenes, and can continue to the next stage. Pausing or changing modes ends assistance.

Choose **停止本席输入** to stop one player. Host **F7** stops all players and cancels requests. Manual input, loss of focus or leaving the machine also stops assistance. Check the arcade screen before resuming or retrying. Stopping input can leave the game running.

### Skull Cavern

**Monsters keep attacking in split-screen after assistance stops.** Keep each player's view visible. On regular days or during the Desert Festival, stand beside the unlocked door or stop inside the mine and select the player on the **节庆** (Festivals) tab. For a helper still on the farm, see [Skull Cavern round trip](#skull-cavern-round-trip). Check the floor, equipment and food limit before confirming. Switch back to the game. Clicking the panel again takes focus away. **Stay ready to fight until the game reports 已开始 (started).** Taking damage or a change in conditions can invalidate a pending run. If enemies block the entrance, take control immediately or confirm defense or retreat when safe.

| Button | What happens |
|---|---|
| 入洞并… · Enter and defend or mine | Stand directly beside the door with more than half health. Confirm defense, a short run or a floor 30 run. The game opens the door. Assistance continues on floor 1. A locked door, a dialogue or an unexpected destination cancels the plan. Entry options close at 12:30 a.m. |
| 本层找梯 · Search one floor | Hold a pickaxe. Search for up to 12 swings or 60 seconds. Stop at a ladder, on damage or within four tiles of a monster. In solo play the bridge tries to open your inventory to pause. Confirm descent separately and take over on arrival. |
| 原地迎战 · Defend | Put a sword on the toolbar. Face nearby monsters and swing up to 24 times in 30 seconds. When the area clears the bridge tries to pause in solo play or exit in multiplayer. Danger, a standoff or repeated misses can trigger an earlier exit. |
| 同层掩护 · Cover a teammate | Start before midnight with more than half health and a sword on the toolbar. Select a split-screen teammate on the same floor within 12 tiles. Move beside them and fight nearby monsters. The limit is 45 seconds and 24 swings. Try to exit after 30 seconds, or sooner if the teammate leaves, disconnects, collapses or moves out of range. Your teammate still controls their own healing and exit. |
| 原地回血一次 · Eat once | Confirm one serving from the indicated slot when injured. Check health and the remaining stack. The bridge tries to pause afterward in solo play. Take over immediately in multiplayer. |
| 撤离到洞口 · Leave | Walk to the upward ladder and choose Leave on the game's exit prompt. Allow up to 30 seconds, including up to 24 defensive swings if you have a sword. You can request an exit without a weapon. Take over at the cavern entrance for the trip home. |
| 连续下矿 · Descend up to three floors | Start before midnight with a sword on the toolbar and a pickaxe in hand. The bridge breaks rocks, takes ladders, switches to the sword for defense and switches back to resume mining. It tries to leave at the target. The entire run, including the exit attempt, is limited to 120 seconds, 36 pickaxe swings and 24 sword swings. |
| 长程至第 30 层后撤离 · Aim for floor 30 | Start on floors 1–29 before 10 p.m. with a sword on the toolbar and a pickaxe in hand. Mining, defense and the exit attempt share a limit of 480 seconds, 120 pickaxe swings and 72 sword swings. Accept Marlon's challenge separately at his booth. The bridge tries to leave at the target or earlier if conditions become unsafe. |

**Working on the same floor.** Split-screen miners try to target separate rocks and use reachable ladders first. When one player is placing a staircase, other miners with staircase permission wait briefly. The floor 30 plan shows the distance left, the player's staircase allowance, the minimum number of floors that need another way down and free inventory space. Each player has separate food and staircase limits. Reaching the target is not guaranteed.

**Choose 不吃东西 to keep all food.** The alternative authorizes up to one serving for defense or cover, two for a short run or four for the floor 30 run, at or below 65% health. Only normal-quality Salad or Field Snack in the first 12 slots qualifies. The bridge offers the selected eligible stack or the first eligible one. It honors nausea and the no-food challenge. It never substitutes another stack, uses higher-quality food, jumps down shafts or uses bombs.

**Staircase use is off by default.** Choose 不放楼梯 for natural ladders only. To allow staircases, quit the game and add `"CavernStairs": {"p2": 29, "p4": 5}` to the top level of `Mods\StardewBridge\config.json`. Keep your other settings and restart. This example allows up to 29 per run for P2, five for P4 and zero for everyone else. Use lowercase seat IDs. Only the floor 30 run offers this choice, and each player must confirm it for that run. The limit is the lowest of the configured allowance, the first eligible toolbar stack and the floors remaining to 30. The bridge uses nearby reachable ladders first and attempts at most one placement per floor. After the allowance runs out, it keeps looking for natural ladders. If placement is uncertain, it tries to leave. Check the stack before trying again.

**Leave room for the return trip.** Mining costs energy. One-floor searches require a free slot, more than half health and more than 22 energy, and stop at 1 a.m. During a run the bridge tries authorized food first. It heads back if health remains at or below half, energy drops to 22 or less, the bag fills up or the clock reaches 12:30 a.m. It also turns back at 100 seconds or 20 sword swings on a short run and at 440 seconds or 68 sword swings on a floor 30 run. The bridge skips collapsed mummies until they revive. In split-screen, if monsters may be blocking the upward ladder, it briefly waits and checks the route again. A distant ladder, blocked path, hostile monsters or a timeout can leave the player in the mine. Verify the entrance map and exit record for that player. A stop can leave the helper underground.

**停止本席输入 stops one player.** The host's F7 stops all bridge inputs and cancels help requests. Manual controls, a tool change, loss of focus, unexpected menus or a different floor interrupt the run. The game can finish a swing, meal, staircase placement or ladder action already in progress. Check health and the stack before eating again after an interruption. After a stop the bridge waits for a new confirmation, including for an exit attempt. Only a button marked 关闭背包 can close the inventory the bridge opened to pause.

### Spending limits

By default, only the host can spend gold through the panel. The limit covers seed purchases, bus tickets, Night Market purchases, submarine fares, building upgrades, house renovations and minigame entry fees. Farmhands can choose free options and refunds. To change the limits, quit the game and edit `Mods\StardewBridge\config.json`. Merge the gold fields below into your existing settings. Keep `Names`, `Plots` and all other fields.

```json
{"P1": -1, "P2": 0, "P3": 0, "P4": 0}
```

A value of `-1` removes the limit. A nonnegative integer sets the maximum gold per transaction. Set `P2` to `10000` and restart the game to let P2 spend up to 10,000g on each eligible action. The panel hides preview and execution buttons for options over the limit. You can still inspect the quote with `farm_actions.py` and `--details`. The same limits apply to terminal submissions. They do not affect manual actions in the game.

### Workshop results and materials

Check the required Cinder Shards and available inventory space before forging. Using a Dragon Tooth consumes one tooth and randomly replaces the weapon's innate enchantment.

- **收回手持物** collects the held item. **退料** returns an ingredient. After collecting an item, check **上次收回** (last item collected) for its inventory slot.
- **上次配方余料（背包）** counts ingredients left in the player's bag. Check **槽位** (slots) for anything still on the workbench.
- After dyeing, compare **当前穿戴** (currently worn) and **上次染色** (last dye result) to see the actual colors.

For the rest of that in-game day, you can close the workbench and run `python -X utf8 farm_actions.py p2 --details` to inspect P2's `panels.craft`. The `lastResult` field records the last held item collected through the panel or a command. The `materialStock` and `shardStock` fields show ingredients and Cinder Shards currently in the bag. If `lastDye.returned` is empty after dyeing a single garment, check worn clothes, inventory and the ground at the player's feet.

## PowerShell commands

### Inspect the current state

These queries read local StardewBridge snapshots. Remove save names, character names, IDs, session details, permissions and secrets before sharing any output.

```powershell
python -X utf8 farm_help.py farm
python -X utf8 farm_help.py pots --keep 2
python -X utf8 farm_help.py preview
python -X utf8 farm_permissions.py capabilities p2
python -X utf8 farm_actions.py p1 --details
```

- `farm` shows the visible roster. `capabilities` reports whether the selected farmhand can walk, water or harvest right now.
- `pots --keep 2` estimates how much bait would remain available in the host's bag after reserving two. Use the **F9** shortcuts to change the shared chest reserve.
- `preview` shows possible upgrades and the host's sewing machine slots.
- `farm_actions.py` lists the same choices as the panel. Check the `label` and `id` under `buttons`. Keep that player's menu unchanged. Run the command below once using the ID you just checked for P1. Use the Trips tab and the `ship` command for `trip.*` and `ship.*` actions so the controller can verify each step.

```powershell
$id = Read-Host "P1 button ID you just checked"
python -X utf8 farm_actions.py p1 $id --confirm
```

### Farmhand festival commands

Choose one command. P1 and confirmed helpers can read their own calendar. For actions, stop any controller holding the lock, enter the venue, close menus and keep the game in focus. If needed, submit `Start-Sleep -Seconds 5` with the chosen command and switch back to the game during the delay.

| Goal | PowerShell command |
| --- | --- |
| Read P2's seasonal calendar | `python -X utf8 farm_actions.py p2 --festival calendar` |
| Have P1 speak to Lewis from an adjacent tile | `python -X utf8 farm_actions.py p1 --festival start --confirm` |
| Have P2 collect up to three eggs during the hunt | `python -X utf8 farm_actions.py p2 --festival eggs --eggs 3 --confirm` |
| Have P2 request departure | `python -X utf8 farm_actions.py p2 --festival leave --confirm` |

- **Only the host can request a start.** At the Egg Festival, Flower Dance, Luau, Dance of the Moonlight Jellies or Festival of Ice, use the command when Lewis's button is available. `submitted` means the conversation was requested. The host must choose in the game and watch for the scene or countdown.
- When the egg hunt is running, ask for 1–12 eggs. Check `request`, `phase`, `reason` and `quantity` against `scoreBefore` and `scoreAfter`. A timeout or blockage can leave a partial result. Avoid repeating the request.
- The `eggs` and `leave` commands take a helper seat. In **节庆**, have each player finish the current contest or dialogue and choose **准备离开**. Clear every exhibit at the fair first. Check prizes and gift exchanges before leaving. A departure request still needs everyone else to be ready.

Multi-day festivals use the regular game clock. Enter the venue and use the [Festivals tab](#festivals-and-minigames) or the current buttons in `farm_actions.py`. Leave through the map exit.

**Use your own rod for multi-day activities.** Stand still with a free inventory slot and check the predicted landing tile. Confirm one short cast or cast farther yourself and choose **协助本竿** to assist the current cast. Assistance lasts at most 35 seconds. Fishing uses energy and can consume bait and tackle durability. Choose **收取本竿渔获** separately when holding up a catch. Changing scenes, losing focus, pausing assignments or starting the ascent stops assistance.

### One-off jobs

**Stop `assist`, `listen` or a standalone `farm_crew.py` and wait for it to exit first.** Even queries through `farm_tasks.py` use the controller lock. Daily work and trips also hold it while running. Copies extracted to different folders share that lock under the same Windows account. Ordinary menu actions use a separate submission path. Wait for the selected farmhand to finish a request or menu action before using that seat.

These examples are independent. Choose the one you need and replace the player, coordinates and quantities with your own. **Action commands take effect immediately.** To water or harvest, the farmhand must already be on `Farm`. Specify one to eight tiles per command.

The default plots use the Four Corners Farm layout. All boundaries are inclusive.

| Farmhand | Plot | X range | Y range |
| --- | --- | --- | --- |
| P2 | Northwest | 3–38 | 7–37 |
| P3 | Southwest | 3–38 | 43–74 |
| P4 | Southeast | 42–76 | 43–74 |

Other maps do not automatically change these coordinates. Set `plot` in the [farmhand configuration](#farmhands-and-models) for your layout.

| Job | Command |
| --- | --- |
| Walk to a free tile on this map | `python -X utf8 farm_permissions.py walk p2 12,14` |
| Water two tiles | `python -X utf8 farm_permissions.py water p2 12,14 13,14` |
| Harvest one tile | `python -X utf8 farm_permissions.py harvest p3 8,47` |
| Have P2 start watering and let other online farmhands finish the remaining tiles | `python -X utf8 farm_tasks.py relay water p2 12,14 13,14` |
| Check inventory IDs, quality and quantities | `python -X utf8 farm_tasks.py stock p2` |
| Store five pieces of normal-quality wood in an adjacent chest and keep at least two in the bag | `python -X utf8 farm_tasks.py store p2 "(O)388" normal 5 Farm 12,14 --keep 2` |
| Take one gold-quality parsnip from an adjacent regular chest | `python -X utf8 farm_tasks.py take p2 Parsnip gold 1 Farm 71,29` |
| Ship one gold-quality parsnip and keep at least five | `python -X utf8 farm_tasks.py ship p2 "(O)24" gold 1 --keep 5 --confirm` |
| List craftable recipes | `python -X utf8 farm_tasks.py craft p2` |
| Craft by the exact recipe name shown in the list | `python -X utf8 farm_tasks.py craft p2 "Wood Fence" --quantity 1` |
| List animals | `python -X utf8 farm_tasks.py animals p3 list`. Replace `list` with `pet`, `feed` or `collect` to pet, feed or collect produce. |
| Follow the host briefly on the same map | `python -X utf8 farm_tasks.py follow p3 --steps 3` |
| Gather confirmed online helpers or just P2 | `python -X utf8 farm_tasks.py gather` or `python -X utf8 farm_tasks.py gather p2` |

**Regular chest transfers.** Stand next to the chosen chest. Leave one inventory slot free when taking an item. For `take`, use the exact display name in your game language. `Parsnip` is an English example. Quote names containing spaces. The name and quality must identify one stack. For `store`, use the item ID from your inventory. A locked chest, changed stack or insufficient room can stop the transfer. The command covers one transfer at the specified chest. Trip storage needs the separate **Ctrl+Shift+F6** designation.

**Shipping.** Return to `Farm` and check `stock`. The specified item ID must have just one eligible stack in the bag. Both `--keep` and `--confirm` are required. The example needs at least six gold-quality parsnips, ships one and keeps at least five. Payment arrives overnight.

**Following and gathering.** `follow` stays on the same map. `--steps` sets 1–120 position checks. `gather` can bring helpers across supported map exits to separate tiles near the host. If the host changes maps, a route is blocked or a permission changes, check each helper's result. `arrived` means their position was verified.

**Results.** For buttons check `request`, `op` and `phase`. For jobs check `status`, `reason` and the actual quantities. For a transfer or shipment, `done` means the change was verified. `delta` is the verified amount and `remaining` is the quantity left in the bag. Crafting reports `completed` and `produced`. For field work, `done`, `skipped`, `remaining` and `unknown` identify four separate sets of tiles. Only a confirmed unfinished tile that still needs work can pass to another player. Check the game after a timeout or unknown result. Repeating the command creates a new request and could consume items twice.

## Troubleshooting and shutdown

### At the end of the day

`assist`, free play, [daily work](#daily-farm-work) and [standalone trips](#skull-cavern-round-trip) can arrange sleep. Daily work covers the selected helpers and a trip covers just the returning miner. `listen` leaves sleep to you. At 10 pm or when the host waits for others in bed, let current work settle. Each eligible helper gets at most one bedtime request per game day in that run. Festival readiness, day changes, mine levels and unrelated menus block bedtime. Check the helper's cabin, bed and waiting status. Take over if needed. The host goes to bed personally and decides when to end the day.

### If the connection drops

The panel clears the current selection and tries to reconnect. Check that SMAPI loaded the matching StardewBridge build.

| Check | What to look for |
| --- | --- |
| `python -X utf8 farm_help.py host` | Check the read-only snapshot on port `8771`, save name, host and `paused` flag. |
| `python -X utf8 farm_help.py farm` | Check `ready` and the names and maps in `players`. |
| `python -X utf8 farm_permissions.py capabilities p2` | Check the current seat and permissions. Bring the game to the foreground, resume assignments and close menus. |

After a disconnect, manual takeover, F7 or reloading, run `jz_join` in the SMAPI console. Confirm the current character and screen again. If the listener exited, restart it and wait for **求助模式已启动**. Check what actually changed before previewing again. Do not resend an uncertain request.

### Stop or remove the plugin

- Press **Ctrl+C** in the listener window. For a background listener, run `New-Item -ItemType File -Path .\crew.stop -Force` in its own folder. Wait for the old process to exit.
- Restarting the listener archives the old stop marker. To switch directly to one-off commands, move the old `crew.stop` out of the way first. If `crew.lock` is busy, look for another running controller.
- Closing the panel leaves the listener running. Stopping the listener leaves farmhands where they are. To disable the plugin, close the panel, stop the listener, save and exit the game, then move `Mods\StardewBridge` out of `Mods`. If you also installed Host View and want to disable it, move `Mods\HostView` out as well.

## Verification scope

Testing on isolated farm copies covered joining, detours, watering, harvesting, skipping a tile already handled by the host, stopping and switching views. A test harness simulated P1's key presses. In a four-player schedule, P2 and P3 harvested one tile and watered three while P4 stood by. All four stayed through the night. The one-day schedule ended the next morning. A separate check verified shipping one of three regular parsnips and keeping two. With the bus, key, funds and equipment set up in advance, a helper traveled from the cabin to the first cavern floor, fought and returned home. Consecutive schedules, complete festivals and deeper mining need separate checks.

Earlier results belong to earlier releases. The published 0.7.0 shared-goal schedule ran for three accelerated days on a four-player farm copy. The 28-day season change used 0.6.0 basic scheduling.
