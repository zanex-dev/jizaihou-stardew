# Jizaihou for Stardew Valley 0.5.0 · Player guide

[简体中文](星露谷求助.md) · [Windows setup](INSTALL.md) · [First launch](#first-launch) · [Farmhands and models](#farmhands-and-models) · [Host shortcuts](#host-shortcuts) · [Task panel](#task-panel) · [PowerShell commands](#powershell-commands) · [Troubleshooting](#troubleshooting-and-shutdown)

You play as the host (**P1**). Choose one to three farmhands from **P2**, **P3** and **P4**. The defaults are Codex on P2 and Gemini on P3. Farmhands need distinct character names but can share a model.

To try the mod without an AI account, start with a regular wooden or stone chest on a copy of your farm. Before assigning work, stand beside it and point at it. Press **F9** to designate it as the bait chest and **F9** again to clear it. Either action clears existing requests.

## Choose how to play

| Goal | Setup |
| --- | --- |
| Place your own crab pots, collect catches, add bait or choose a bait chest | Stardew Valley for Windows, SMAPI and StardewBridge. The mod can also issue requests. A listener is required for replies. |
| Check crab pot assignments and player menus, then confirm actions in the task panel | Add Python with `jizaihou` and `tkinter`. Run the scripts and the game under the same Windows account. |
| Try [festivals and minigames](#festivals-and-minigames) | Use the task panel with StardewBridge. Farmhand calendar, start, egg hunt and exit commands also require StardewMCP. |
| Give one-off commands to water, harvest, store or ship items, craft, tend animals or gather | Add the community mod StardewMCP and configure local split-screen. No model is needed for these commands. |
| Call someone over with F6, have them tend a pot with F5 or just hear replies | In addition to local split-screen, configure model access for each farmhand. The default clients are `codex.exe` and `agy.exe`. Sign in and make sure you can run them from the terminal. You can also use a service that supports Chat Completions. |

The [Windows package](INSTALL.md) includes the bridge mod, installer, controller, task panel and optional Host View. Install the other components separately. The selected model can receive game state, chat, task details and the location where you called for help.

## First launch

1. Back up your save. For an upgrade, press **Ctrl+C** in the old listener window and wait for it to exit. Save and quit the game.
2. Extract `星露谷协作-0.5.0-Windows.zip`. Open PowerShell in the folder containing `install.ps1` and `farm_help.py`. If you plan to add P4 or change character names, [configure the roster](#farmhands-and-models) first and add `-SyncNames` to the install command.
3. Run `.\install.ps1` for the default Steam installation. For a custom location, run `.\install.ps1 -Game (Read-Host "Game directory with SMAPI")` and enter the folder containing `Stardew Valley.dll`. The script installs StardewBridge only. On upgrade, it preserves `config.json` and moves the previous mod to `_versions\StardewBridge_vN` under the game directory.
4. Launch the game through SMAPI and load the farm. For host-only play, go straight to [host shortcuts](#host-shortcuts). For the listener, wait for the host and at least one configured farmhand to join and unpause. A farmhand you call by name must be online.

**Manual installation.** Extract `StardewBridge/dist/StardewBridge-0.5.0.zip` from the package into the game's `Mods` folder. Both `manifest.json` and `StardewBridge.dll` should be directly inside `Mods\StardewBridge`. For instructions on hiding farmhand views, see [optional Host View](INSTALL.md#optional-host-view).

### Identify the farm

From the folder containing `farm_help.py`, run the following in PowerShell. Use the `save` value from the first command as the save folder name. Enter just the folder name, including the final digits. Use `pots.player` as the host character name.

```powershell
python -X utf8 farm_help.py host
$env:STARDEW_TRIO_SAVE = Read-Host "Save folder name"
$env:STARDEW_TRIO_HOST = Read-Host "Host character name"
```

The package leaves both values blank. They apply to this PowerShell window and its child processes. If you open a second window for the panel or commands, set both variables there too. Stop the listener before switching saves, update the values and restart it.

### Pick a mode

| What you want | Run in the same window |
| --- | --- |
| Open the task panel | `python -X utf8 farm_panel.py` |
| Let farmhands respond, travel and tend crab pots | `python -X utf8 farm_help.py assist` |
| Get replies only, without travel, pot tending or bedtime routines | `python -X utf8 farm_help.py listen` |

Wait until the terminal says **求助模式已启动** (listener started) before issuing requests. The listener skips requests that already existed when it started.

## Farmhands and models

Skip this section to keep the two defaults. To change the lineup, copy [farm_seats.example.json](farm_seats.example.json) to `farm_seats.json` beside the scripts. Save it as UTF-8. Alternatively, run `$env:STARDEW_TRIO_CONFIG = Read-Host "Full path to seat configuration"` before starting a script. That path takes priority. Use the same configuration in every PowerShell window.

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

**Save and exit the game before adding P4 or renaming a character.** In the extracted folder, run `.\install.ps1 -SyncNames`. For a custom location, run `.\install.ps1 -Game (Read-Host "Game directory with SMAPI") -SyncNames`.

This step requires Python. It replaces `Names` in `Mods\StardewBridge\config.json` with the current roster and preserves your spending limits. Model URLs and keys stay out of the mod configuration. You can also edit `Names` manually, for example `{"p2":"Wheat","p4":"Summer"}`.

- Switching models alone requires no reinstall. If you use only one of the two default farmhands, you can keep the default bridge roster. The listener ignores calls to disabled seats.
- If you have neither a custom configuration path nor a local `farm_seats.json`, `-SyncNames` restores the default roster.
- Syncing leaves your save unchanged and does not create split-screen players. Run `python -X utf8 farm_help.py farm` to check the seats and character names StardewMCP sees. Before using P4, make sure P4 is active in both the game and StardewMCP. Once configured, run `python -X utf8 farm_actions.py p4 --details` to inspect P4's menu and choices.

## Host shortcuts

Use these while P1 can move freely. For **F5** and **F6**, hold **Shift** for P2, **Ctrl** for P3 or **Shift+Alt** for P4. StardewBridge leaves F8 free.

| Keys | Effect |
| --- | --- |
| **F6**, **Shift+F6**, **Ctrl+F6**, **Shift+Alt+F6** | Call for help at your current tile. The four options are automatic assignment, P2, P3 and P4. **All four clear existing requests, including daily crab pot rounds.** |
| **Alt+F5** | Select a crab pot on your toolbar and point at a valid adjacent water tile. A successful placement uses one pot. |
| **F5**, **Shift+F5**, **Ctrl+F5**, **Shift+Alt+F5** | From the shore, point at an adjacent farmhand-owned or unowned pot. Choose automatic assignment, P2, P3 or P4. Reassigning the same pot replaces its previous request. |
| **Ctrl+Shift+F5** | Toggle daily rounds for the selected assigned pot. The original pot must remain on the same tile for the next day's request. Returning to the title screen ends the schedule. |
| **Shift+F7** | Cancel the request for the selected pot and tend it as the host if it's adjacent and yours or unowned. The catch goes into your inventory. Rebaiting uses your own bait. |
| **Ctrl+F7** or **F7** | **Ctrl+F7** cancels just the selected pot. **F7** cancels all requests and daily rounds and stops minigame input for every player. Actions already sent to the game may finish. |
| **F9** | Select an adjacent regular wooden or stone chest. Press again on the same chest to clear it. **Selecting, changing or clearing the chest cancels requests. Choose the chest first.** |
| **Shift+F9** or **Ctrl+F9** | Raise or lower the host's reserve of regular bait by one. The default is two and the minimum is zero. |
| **Ctrl+Shift+F9** | Pause or resume bridge assignments and panel submissions. Game time can still advance and pending actions may finish. Stop any other controller separately. |

**Calling for help.** The farmhand heads for the tile where you pressed F6. Step aside to leave space. Moving away does not change the destination. Routes between maps depend on the destination and available paths. Try the farm or beach first.

**Sharing work.** Automatic assignment asks the first online farmhand in seat order. They can accept, decline or pass the request to the next online farmhand. A direct request goes only to the chosen farmhand. Different farmhands can tend different pots at the same time when assigned directly. Each farmhand works through their own queue. Automatic assignments and calls for help wait for everyone to be free. New pot requests stop at 10 pm in the game.

**Pot ownership.** Use **Shift+F7** on pots you placed. Farmhands tend only their own pots or unowned ones. Assign an owned pot directly to its owner and leave a clear tile on the shore. A catch that will not fit in the bag stays in the pot. If the farmhand runs out of bait, they may collect the catch without rebaiting.

**Shared bait.** Farmhands try their own bait first. If they have none, they can take one piece of regular bait from the designated chest on the same map. Check the task result if the chest is busy, its contents are still syncing or only the reserve is left. Returning to the title screen resets the chest selection and reserve.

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
| 等待游戏回执 · 最近回执 | Waiting for the game's result · latest result. Avoid submitting again while waiting. |
| 派单已暂停 · 已连接 · 等待连接 | Assignments paused · connected · waiting for a connection |
| 刷新 · 当前没有可用操作 | Refresh · no actions available for the current player and menu |
| 预览 · 开工 · 超出单笔上限 | Preview · start construction · exceeds the spending limit for one transaction |

### Choosing a tab

| Tab | What to do |
| --- | --- |
| 工坊 · Workshop | Open the sewing machine, Forge or dye pots. Release Shift and follow the prompts to place materials. Check the preview, random effects and Cinder Shard cost. Once crafting finishes, collect the held item. **Opening the color picker at the dye pots consumes all six dyes.** Adjust the color and confirm. |
| 建筑 · Buildings | Open Robin's farm building menu. For an eligible coop or barn, choose **预览** (preview). Check the coordinates, build time, price and materials in the player's inventory before choosing **开工** (start construction). |
| 改造 · Renovations | After the second house upgrade, have the homeowner open Robin's renovation list. Preview the change in the panel, check the selected area and obstructions, then confirm or exit the preview. |
| 递物 · Hand over an item | Stand on adjacent tiles on the same map. Check the item, quality, inventory slot and recipient. Offer one item at a time. Wait for the recipient to accept or decline in the game. |
| 家庭 · Family | For a proposal, two single players must stand next to each other and the proposer must hold a Wedding Ring. The button opens the game's prompt. The proposer decides whether to ask and the recipient answers in the game. For birth or adoption, wait for the game to ask. Each player makes their own choice on their own screen. |
| 节庆 · Festivals | Invite a nearby player to dance, check your egg count, arrange a shared Grange Display or fish through the ice. When the group is ready to leave, select each player in turn and choose **准备离开** (ready to leave). |
| 游戏 · Games | Approach the machine or booth first. Check the entry fee, remaining attempts and score. Available actions change as the game progresses. |

If no buttons appear, click **刷新** (refresh). Check the hint on the tab, the open menu, materials, empty inventory slots and selected character. Choose the action again after changing players, menus, items or days. Handle letters, item claims, pending proposals and unfamiliar menus in the game. If Host View is hiding a player's screen, press **Ctrl+F2** to show it.

### Festivals and minigames

Open `python -X utf8 farm_panel.py`, select the player, choose an action and click **确认执行** (confirm). **Switch back to the game within seven seconds.** Alt+Tab helps avoid an accidental click. The bridge checks the player's current scene and budget before applying the request. If a request expires, check the current game state before trying again.

**停止本席输入** stops that player's controls. **F7** stops all players' minigame input and cancels all requests, including daily rounds. Game clocks keep running. Releasing a charged shot or claw can still trigger it. Stopping input does not refund a paid fee or stake. **取消** cancels a selection before you send it.

| Activity | Controls and results |
| --- | --- |
| Flower Dance | Stand beside another player and open the invitation. Both the sender and recipient make their own choices in the game. Check the partner shown for each player. |
| Stardew Valley Fair | Stand beside your display and open it. Place one item at a time into the first empty slot. Close the display and have the host speak to Mayor Lewis to start judging. Talk to him again to collect Star Tokens. Retrieve every item before leaving. |
| Fair booths | Fishing and slingshot cost 50g per game. Move toward the water first, then confirm one cast. Check the bobber's landing tile. The slingshot fires one shot per request. The strength test waits for the meter to peak. On the wheel, choose the color and confirm the stake separately. |
| Festival of Ice | Face a hole two tiles away. Check that the predicted landing tile is fishable before casting. Assistance lasts up to 35 seconds for one cast. Check the remaining time, catch count and mayor's announcement. Follow the award sequence to leave. |
| Journey of the Prairie King | Move, shoot, combine movement with aiming, or use an item. Aim assistance tracks visible enemies for up to 480 frames. Handle purchases and save choices yourself. |
| Junimo Kart | Choose a mode, start a run, jump briefly or hold a jump. Optional jump assistance uses the track and obstacles ahead for up to 480 frames at a time. Check your score and stage. |
| Darts | Pick a target for one throw. Check the actual score and darts remaining before choosing the next target. |
| Crane game | When the movie theater machine is free, confirm the 500g entry fee. Choose the horizontal position, then the vertical position before time runs out. Claim eligible items individually from the rewards menu. Check inventory space and handle special items yourself. |
| Casino | Bring Qi Coins and enter the casino. Bet 10 or 100 on one slot spin, or hit or stand in CalicoJack. Check the balance after settlement. A new hand requires a fresh confirmation. |

**Betting starts disabled for every player.** To enable it, exit the game and edit `Mods\StardewBridge\config.json`. Keep your roster and gold limits. For example, add `"ClubCoins":{"p1":200,"p2":10}` for casino bets and `"StarTokens":{"p1":20}` for the fair wheel. Use lowercase seat names. Only positive integers allow bets. The limit covers total stakes placed through the bridge during the current day and save session. Winnings do not replenish it. The bridge counts a CalicoJack hand once, when it starts or when you first take control. A new day or reloading the save resets the count. Manual bets are outside these limits.

### Spending limits

By default, only the host can spend gold through the panel on building upgrades, house renovations or minigame entry fees. Farmhands can choose free options and refunds. To change the limits, quit the game and edit `Mods\StardewBridge\config.json`. This example shows the default roster. Keep your own `Names` if you've already synced it.

```json
{"P1": -1, "P2": 0, "P3": 0, "P4": 0, "Names": {"p2": "Codex", "p3": "Gemini"}}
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

Run individual commands as needed. The `farm` and `capabilities` queries need StardewMCP. The others read from StardewBridge.

```powershell
python -X utf8 farm_help.py farm
python -X utf8 farm_help.py pots --keep 2
python -X utf8 farm_help.py preview
python -X utf8 farm_permissions.py capabilities p2
python -X utf8 farm_actions.py p1 --details
```

- `farm` shows the current players. `capabilities` lists available tools for a farmhand.
- `pots --keep 2` estimates how much bait would remain available in the host's bag after reserving two. Use the **F9** shortcuts to change the shared chest reserve.
- `preview` shows possible upgrades and the host's sewing machine slots.
- `farm_actions.py` lists the same choices as the panel. To submit one from the terminal, check its `label` and `id` under `buttons`. Keep that player's menu open and unchanged. Run the command below once, using the ID you just checked for P1.

```powershell
$id = Read-Host "P1 button ID you just checked"
python -X utf8 farm_actions.py p1 $id --confirm
```

### Farmhand festival commands

Stop the listener before running these commands. They share the controller lock with one-off jobs. Choose just the command you need. Enter the festival first and keep the game in focus for actions.

```powershell
python -X utf8 farm_actions.py p2 --festival calendar
python -X utf8 farm_actions.py p2 --festival start --confirm
python -X utf8 farm_actions.py p2 --festival eggs --eggs 3 --confirm
python -X utf8 farm_actions.py p2 --festival leave --confirm
```

At the Egg Festival, Flower Dance, Luau, Dance of the Moonlight Jellies or Festival of Ice, `start` asks the farmhand to approach Lewis and agree to begin. He may only greet the farmhand. Check `report`, `after` and the in-game countdown before retrying. The host may need to speak to Lewis. During the egg hunt, request 1–12 eggs at a time.

For group departures, use the **节庆** tab to ready each player. The command-line `leave` can hold the controller lock while waiting for teammates. At the fair, use the panel and collect all exhibits first. **F7** cannot cancel pathfinding or waiting already under way in StardewMCP.

Handle the Luau ingredient, Spirit's Eve maze and Feast of the Winter Star gift yourself. The Desert Festival, Trout Derby, SquidFest and Night Market currently have calendar entries only.

### One-off jobs

**Stop `assist`, `listen` or a standalone `farm_crew.py` and wait for it to exit first.** Even queries through `farm_tasks.py` use the controller lock. Copies extracted to different folders share that lock under the same Windows account. The panel submits separately. Wait for the selected farmhand to finish a request or menu action before using that seat.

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
| Gather online farmhands | `python -X utf8 farm_tasks.py gather` |

**Taking items.** Stand next to the specified regular chest with at least one empty inventory slot. Use the full item name from the chest listing in place of `Parsnip`. Put names containing spaces in double quotes. The controller checks StardewMCP's `chest all` listing first. It shows up to the first 15 item types per chest. If the name, quality and quantity cannot be verified unambiguously, the controller leaves the chest closed.

**Storing and shipping.** Use the item ID from the farmhand's inventory. Before shipping, return to `Farm` and check `stock`. Shipping stops if the bag contains mixed qualities of the same item or the first stack is too small. Both `--keep` and `--confirm` are required. The example needs at least six gold-quality parsnips. One goes straight into the shipping bin and the payment arrives overnight.

**Reading results.** A `done` result is verified. For storage, retrieval and shipping, `remaining` means the quantity of the specified quality left in the bag. For fieldwork, `remaining` lists unfinished tiles. Only those tiles pass to the next farmhand in a relay. If you see `unknown` or a timeout, check the field, chest or inventory before doing anything else. Running the command again creates a new request and could ship the item twice.

## Troubleshooting and shutdown

### At the end of the day

In `assist` mode, new requests stop at 10 pm in the game or when the host enters the waiting screen at bedtime. Once pending work finishes and the game is unpaused, online farmhands each try to return to their cabin, write a diary entry and request sleep. This can overwrite the current day's diary and plan. The listener tries this once per in-game day during each run. The host decides when to go to bed. Check that everyone actually made it home.

### If the connection drops

The panel clears the current selection and tries to reconnect. Check that SMAPI loaded StardewBridge. Use these two commands to narrow down the problem.

| Check | What to look for |
| --- | --- |
| `python -X utf8 farm_help.py host` | The bridge snapshot on local port `8771`. Check the save folder and host name. |
| `python -X utf8 farm_help.py farm` | StardewMCP's split-screen state on local port `8770`. Check online seats, names and whether play is paused. |

If the listener exited, restart it and wait for **求助模式已启动**. After a timeout or missing result, verify what changed in the game before deciding whether to send another request.

### Stop or remove the plugin

- Press **Ctrl+C** in the listener window. For a background listener, run `New-Item -ItemType File -Path .\crew.stop -Force` in its own folder. Wait for the old process to exit.
- Restarting the listener archives the old stop marker. To switch directly to one-off commands, move the old `crew.stop` out of the way first. If `crew.lock` is busy, look for another running controller.
- Closing the panel leaves the listener running. Stopping the listener leaves farmhands where they are. To disable the plugin, close the panel, stop the listener, save and exit the game, then move `Mods\StardewBridge` out of `Mods`. If you also installed Host View and want to disable it, move `Mods\HostView` out as well.
