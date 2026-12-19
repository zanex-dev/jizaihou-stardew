# Jizaihou for Stardew Valley 0.7.0 · Player guide

[简体中文](星露谷求助.md) · [Windows setup](INSTALL.md) · [First launch](#first-launch) · [Farmhands and models](#farmhands-and-models) · [Host shortcuts](#host-shortcuts) · [Task panel](#task-panel) · [Shared goals](#autonomous-schedules-and-shared-goals) · [Skull Cavern](MINING.md) · [PowerShell commands](#powershell-commands) · [Troubleshooting](#troubleshooting-and-shutdown)

You play as the host (**P1**). Choose one to three farmhands from **P2**, **P3** and **P4**. The defaults are Codex on P2 and Gemini on P3. Farmhands need distinct character names but can share a model.

To try the mod without an AI account, start with a regular wooden or stone chest on a copy of your farm. Before assigning work, stand beside it and point at it. Press **F9** to designate it as the bait chest and **F9** again to clear it. Either action clears existing requests.

## Choose how to play

| Goal | Setup |
| --- | --- |
| Place your own crab pots, collect catches, add bait or choose a bait chest | Stardew Valley for Windows, SMAPI and StardewBridge. The mod can also issue requests. A listener is required for replies. |
| Check crab pot assignments and player menus, then confirm actions in the task panel | Add Python with `jizaihou` and `tkinter`. Run the scripts and the game under the same Windows account. |
| Try [festivals and minigames](#festivals-and-minigames) | Use the task panel with StardewBridge. Farmhand calendar, start, egg hunt and exit commands also require StardewMCP. |
| [Schedule several days of farm work](#daily-farm-work) or [send one helper to Skull Cavern](#skull-cavern-round-trip) | Use the panel, StardewBridge and StardewMCP with local split-screen. Both options work without a model. |
| Give one-off commands to water, harvest, store or ship items, craft, tend animals or gather | Add the community mod StardewMCP and configure local split-screen. No model is needed for these commands. |
| Call someone over with F6, have them tend a pot with F5 or just hear replies | In addition to local split-screen, configure model access for each farmhand. The default clients are `codex.exe` and `agy.exe`. Sign in and make sure you can run them from the terminal. You can also use a service that supports Chat Completions. |

The [Windows package](INSTALL.md) includes the bridge mod, installer, controller, task panel and optional Host View. Install the other components separately. The selected model can receive game state, chat, task details and the location where you called for help.

## First launch

1. Back up your save. For an upgrade, press **Ctrl+C** in the old listener window and wait for it to exit. Save and quit the game.
2. Extract `jizaihou-stardew-0.7.0-Windows.zip`. Open PowerShell in the folder containing `install.ps1` and `farm_help.py`. If you plan to add P4 or change character names, [configure the roster](#farmhands-and-models) first and add `-SyncNames` to the install command.
3. Run `.\install.ps1` for the default Steam installation. For a custom location, run `.\install.ps1 -Game (Read-Host "Game directory with SMAPI")` and enter the folder containing `Stardew Valley.dll`. The script installs StardewBridge only. On upgrade, it preserves `config.json` and moves the previous mod to `_versions\StardewBridge_vN` under the game directory.
4. Launch the game through SMAPI and load the farm. For host-only play, go straight to [host shortcuts](#host-shortcuts). For the listener, wait for the host and at least one configured farmhand to join and unpause. A farmhand you call by name must be online.

**Manual installation.** Extract `StardewBridge/dist/StardewBridge-0.7.0.zip` from the package into the game's `Mods` folder. Check that `manifest.json`, `StardewBridge.dll` and `LICENSE` are directly inside `Mods\StardewBridge`. For instructions on hiding farmhand views, see [optional Host View](INSTALL.md#optional-host-view).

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
| **Ctrl+F7** or **F7** | **Ctrl+F7** cancels just the selected pot. **F7** cancels requests, farm work, trips and crab pot rounds and stops bridge input for every player. Actions already sent to the game may finish. |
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
| 游戏 · Games | Interact with the machine or booth first. Check the entry fee, remaining attempts and score. For the two arcade machines, choose a short action or an [arcade challenge](#arcade-challenges). |
| 农活 · Farm work | Select the helpers and plots for [daily farm work](#daily-farm-work). Review the days, daily limits and optional seed budget before confirming. |
| 出行 · Trips | Select one helper for a [Skull Cavern round trip](#skull-cavern-round-trip). Preview the fare, destination and mining plan before confirming. |

If no buttons appear, click **刷新** (refresh). Check the hint on the tab, the open menu, materials, empty inventory slots and selected character. Choose the action again after changing players, menus, items or days. Handle letters, item claims, pending proposals and unfamiliar menus in the game. If Host View is hiding a player's screen, press **Ctrl+F2** to show it.

### Daily farm work

Stop `assist` or `listen` and wait for the controller to release `crew.lock`. If you stopped it with `crew.stop`, move the marker aside once the old process exits. Follow [First launch](#first-launch) to identify the save and host. This mode needs StardewBridge and StardewMCP in local split-screen.

1. Make sure the helpers you want are idle in their cabins or on the farm. Close their menus and conversations. Run `python -X utf8 farm_panel.py` and open **农活** (farm work). All boxes start unchecked. For four players, [enable P4](#farmhands-and-models) first.
2. Select your farmhands, the number of days including today (1–28) and the daily limit per helper (1–64, default 8). Click **预览农活** (preview). Check the names, estimated tasks and plot coordinates. Adjust each helper's `plot` for your farm map before you start. Previewing only reads game state.
3. Click **确认农活** (confirm) and switch back to the game within seven seconds. This authorizes the selected helpers and plots for the chosen days in this session. Rain, crop growth and supplies can change the plan.

Helpers walk outside, pick ripe crops by hand and water dry plants. They check bag space, water and energy. Each tile attempt counts toward the limit. Harvests stay in the helper's bag. When no work is available they wait for changes. The default schedule leaves storage, shipping and eating to you. **Seed purchases are off by default.**

- **允许在所选责任田间接力** (share work) lets a helper take on extra tiles from another selected plot. This is off by default. Unselected plots stay out of scope.
- **摸室外畜禽** (pet outdoor livestock) is also off by default. Before 7 pm, the team can spend one task on a single batch of animals belonging to the acting helper or to nobody. Animals inside coops or barns need separate care.
- **按需去水边补水** (refill as needed) lets a helper with an empty watering can try to reach water on the farm when their plot needs watering. Each helper can try once a day.
- **在空锄地播种** (sow on empty tilled soil) uses eligible normal-quality seeds from the helper's bag. Helpers finish existing work first. Even with sharing enabled, a helper sows only on their own plot. Enable tilling separately to let the helper prepare empty tiles.
- If a teammate coming into view interrupts work, the same helper can retry after checking the tile and daily allowance again. Sowing allows up to two retries with a fresh seed count each time. Other tasks allow one retry. A trip to buy seeds can restart only before leaving the farm. Purchases are never retried. Inaccessible tiles are skipped for the rest of the run. Check the game if a result is unclear.
- At 10 pm or when the host starts waiting for others in bed, selected helpers try to return home, write their journals and go to sleep. **This can overwrite their diary and plan for the day.** The host and other players decide when to sleep. Scheduling resumes after the new day is verified and ends on the morning after the final day.
- Click **停止农活** (stop), close the panel or press F7 to cancel future work. Pausing with Ctrl+Shift+F9, losing game focus or manually taking over a selected helper also ends the whole run. Changing saves or returning to the title requires a fresh confirmation. The game can still complete actions it has already received, including sleep requests. Take over if a helper gets stuck.

The panel lists players still viewing shipping results, level-up menus or next-day messages. It waits up to two minutes and leaves every choice to you. If manual input cancels the schedule, finish the prompts and preview the remaining days again.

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

**Coming from an older version?** In 0.6.1, **查看当前席长期目标** shows progress for one player. In 0.7.0, several helpers can work toward one goal. Try a three-day Community Center preview with a zero seed budget. If a readable bundle needs a cauliflower and one is already growing, the crew counts it. Check the morning assignments and evening reports for each helper’s work and remaining needs.

The schedule accepts up to 28 game days. We tested 0.7.0 shared goals for 3 accelerated days on a four-player farm copy. The earlier 28-day season change used 0.6.0 basic scheduling.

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
- The panel keeps morning assignments and evening reports for this run. Counts include verified outcomes only. Bedtime uses the existing journal routine. The next run starts with fresh history and permissions. F7, focus loss or taking over interrupts new orders. Monsters still attack in split-screen.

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

**出行** (Trips) sends **one configured farmhand** from their cabin or the farm. The host and the other players keep control. This works on regular days and during the Desert Festival. Stop daily work or the listener first. Keep the miner's screen visible. **Monsters keep attacking in split-screen after a stop.**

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

A full bag, low health or low energy can end the run early. After the game confirms a return to the entrance, the helper tries to walk out, take the bus back and walk home. Look for **已回到小屋** (back in the cabin). At 10 pm or when the host waits in bed, the helper tries to write a journal entry and request sleep. This can overwrite today's diary and plan. The host decides when to end the day.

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

**Leave room for the return trip.** Mining costs energy. One-floor searches require a free slot, more than half health and more than 22 energy, and stop at 1 a.m. During a run the bridge tries authorized food first. It heads back if health remains at or below half, energy drops to 22 or less, the bag fills up or the clock reaches 12:30 a.m. It also turns back at 100 seconds or 20 sword swings on a short run and at 440 seconds or 68 sword swings on a floor 30 run. The bridge skips collapsed mummies until they revive. In split-screen, if monsters may be blocking the upward ladder, it briefly waits and checks the route again. A distant ladder, blocked path, hostile monsters or a timeout can leave the player in the mine. Look for 已回到骷髅洞穴入口 to confirm arrival.

**停止本席输入 stops one player.** The host's F7 stops all bridge inputs and cancels help requests. Manual controls, a tool change, loss of focus, unexpected menus or a different floor interrupt the run. The game can finish a swing, meal, staircase placement or ladder action already in progress. Check health and the stack before eating again after an interruption. After a stop the bridge waits for a new confirmation, including for an exit attempt. Only a button marked 关闭背包 can close the inventory the bridge opened to pause.

### Spending limits

By default, only the host can spend gold through the panel. The limit covers seed purchases, bus tickets, Night Market purchases, submarine fares, building upgrades, house renovations and minigame entry fees. Farmhands can choose free options and refunds. To change the limits, quit the game and edit `Mods\StardewBridge\config.json`. This example shows the default roster. Keep your own `Names` if you've already synced it.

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

[Daily farm work](#daily-farm-work) handles bedtime only for the selected seats. A [Skull Cavern trip](#skull-cavern-round-trip) handles bedtime only for the one returning helper. In `assist` mode, new requests stop at 10 pm in the game or when the host enters the waiting screen at bedtime. Once pending work finishes and the game is unpaused, online farmhands each try to return to their cabin, write a diary entry and request sleep. This can overwrite the current day's diary and plan. The listener tries this once per in-game day during each run. The host decides when to go to bed. Check that everyone actually made it home.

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
