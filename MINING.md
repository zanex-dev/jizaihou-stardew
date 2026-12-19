# 骷髅洞穴往返 · Skull Cavern trips

**分屏停手后怪物仍会攻击。请让矿工画面保持可见，受阻或血量骤降时立即接管。**  
**Monsters keep attacking in split-screen after assistance stops. Keep the miner in view and take over immediately if the exit is blocked or health drops sharply.**

## 从农场出发 · Setting out

| 操作 | 简体中文 | English |
| --- | --- | --- |
| 1 · 准备 | 按[安装说明](INSTALL.md)连接本地分屏、StardewBridge、StardewMCP 和派单台。先用存档副本试跑。 | Follow the [setup guide](INSTALL.md) for local split-screen, StardewBridge, StardewMCP and the task panel. Try a copy of your save first. |
| 2 · 选人 | 在 **出行** 选一位在线助手 P2、P3 或 P4。让该席在农场或自己的小屋空闲，关掉菜单和对话。 | Open **出行** (Trips). Select one online helper, P2, P3 or P4. Leave them idle on the farm or in their cabin with menus and dialogue closed. |
| 3 · 装备 | 生命过半，体力超过 22。前 12 格放剑，短程和长程还要放镐。整理后至少留一个空格。 | Start above half health with over 22 energy. Put a sword in the first 12 slots. Mining also needs a pickaxe there. Leave one free slot after packing. |
| 4 · 预览 | 选择模式和票价上限，按需勾选物资。点 **预览出行**，核对助手、车票、箱子坐标、取用数量和消耗上限。 | Choose a plan and fare cap. Select any supplies you want to allow. Click **预览出行** (Preview trip). Check the helper, fare, chest coordinates, withdrawals and spending limits. |
| 5 · 确认 | 点 **确认出行**，7 秒内切回游戏。每次只派这一席往返一趟。失焦或手动接管会中断安排。 | Click **确认出行** (Confirm trip) and return to the game within seven seconds. Each confirmation covers one round trip for this helper. Losing focus or taking manual control interrupts the trip. |

**路线**　农场或小屋 → 巴士站 → 沙漠或沙漠节 → 骷髅洞口 → 矿内。确认离矿后，助手尝试搭返程巴士回小屋。  
**Route**　Farm or cabin → bus stop → desert or Desert Festival → cavern entrance → mine. After the game confirms the exit, the helper tries to take the bus back and walk home.

先修好巴士。普通日须先取得骷髅钥匙并解锁洞门。沙漠节按游戏当天的通行条件和票价判断。司机不在且当天不能自驾时，助手会停在车站。  
Repair the bus first. On ordinary days, obtain the Skull Key and unlock the door first. The Desert Festival follows the game's access rules and fare for that day. If the driver is away and the game does not allow self-driving, the helper stops at the bus stop.

## 选一趟行程 · Choose a plan

| 模式 · Plan | 须在此时间前入洞 · Enter before | 目标 · Goal | 矿内上限 · Limits inside | 可选食物 · Optional food |
| --- | --- | --- | --- | --- |
| 首层迎战 · Defend | 19:00 | 第 1 层 · Floor 1 | 30 秒、24 剑 · 30 s, 24 sword swings | 1 份 · 1 serving |
| 短程下矿 · Short run | 17:00 | 第 4 层 · Floor 4 | 120 秒、36 镐、24 剑 · 120 s, 36 pickaxe and 24 sword swings | 2 份 · 2 servings |
| 长程下矿 · Long run | 12:00 | 第 30 层 · Floor 30 | 480 秒、120 镐、72 剑 · 480 s, 120 pickaxe and 72 sword swings | 4 份 · 4 servings |

以上为游戏内入洞时间和每趟行动上限。请留出走路和乘车的时间。到洞口已过截止时间会折返。血量、体力、背包空间或撤离时间不足都可能提前结束。  
Allow time for walking and the bus before the in-game cutoff. The helper turns back on a late arrival at the cavern. Low health or energy, a full pack or the need to leave time to escape can end a run before the target floor.

## 授权和限额 · Permissions and limits

| 选项 | 简体中文 | English |
| --- | --- | --- |
| 车票 · Fare | **票价上限**填 0–500 金，默认 0 只搭免费车。每趟按预览价最多购票一次，还要符合该席单笔上限。共享钱包由全队承担票款。 | **票价上限** accepts 0–500g. The default of 0 allows only free rides. One ticket at the quoted fare must also fit the helper's transaction limit. A shared wallet pays from team funds. |
| 存取物资箱 · Storage | 默认关闭。房主站到农场室外的普通箱旁，面向或指向箱子，按 **Ctrl+Shift+F6** 指定。再按一次撤销。选好箱子后，还要在本趟出行勾选此项。 | Off by default. As host, stand beside an ordinary outdoor farm chest. Face it or point at it and press **Ctrl+Shift+F6** to select it. Press again to revoke. Enable storage for this trip as well. |
| 按需进食 · Healing | 默认关闭。勾选后仅用预览指定的一堆普通沙拉或野外零食，矿内生命降至 65% 或以下时才尝试进食。恶心或禁食时不可用。 | Off by default. Allow one specified stack of regular Salad or Field Snacks. The helper tries to eat at 65% health or below in the mine. Nausea and no-food rules block eating. |
| 补给 · Restock | 同时勾选 **存取物资箱** 和 **按需进食**，才可从指定箱补取普通沙拉。按本趟上限补足，数量以预览为准。要有可合并的工具栏堆叠或空格，还要留一个采矿空格。 | Enable both storage and healing to top up regular Salad from the selected chest. Check the exact quantity in the preview. Leave a matching toolbar stack or an empty toolbar slot, plus one free mining slot. |
| 允许放梯 · Staircases | 默认关闭。仅限长程，需单独勾选。最多消耗该席上限、工具栏第一堆可用楼梯和剩余层数三者中的最小值。从首层到第 30 层最多 29 座。 | Off by default. Opt in separately for a long run. The limit is the lowest of the seat allowance, the first eligible toolbar stack and floors left to 30. From floor 1 the maximum is 29. |

**可存物品**　只存普通石头、木材、纤维、树液、煤炭、铜矿石、铁矿石、史莱姆泥、蝙蝠翅膀和虫肉。出发前和回程各尝试整理一次。满包时须能实际腾出空格。出行不会出货、丢弃物品或自动换格。  
**Storage list**　Only regular Stone, Wood, Fiber, Sap, Coal, Copper Ore, Iron Ore, Slime, Bat Wings and Bug Meat are eligible. The helper tries to unload before departure and on return. A full pack must have something the chest can accept. Trips leave shipping, discarding and rearranging slots to you.

**示例**　允许 P2 买一张 500 金车票，长程最多用 3 座楼梯。退出游戏后，将下列字段合并到 `Mods\StardewBridge\config.json`，保留其他设置和其他席位，再启动游戏。  
**Example**　To allow a 500g ticket and up to three staircases for P2, quit the game. Merge these fields into `Mods\StardewBridge\config.json`, keep other settings and seats, then restart.

```json
{
  "P2": 500,
  "CavernStairs": { "p2": 3 }
}
```

金币用大写 `P2`，楼梯用小写 `p2`。金币上限也适用于该席其他付费项目。派单台仍须选 P2、长程、票价上限 500 金并勾选放梯，再预览和确认。  
Use uppercase `P2` for gold and lowercase `p2` for staircases. The gold cap also applies to other purchases by P2. On the panel, select P2, a long run and a 500g fare cap. Enable staircases, preview and confirm.

## 接管和返程 · Taking over and getting home

| 情况 · Situation | 简体中文 | English |
| --- | --- | --- |
| 立即停止 · Stop | **停止出行** 停止本趟后续派单。房主按 **F7** 撤销全队派单、求助及物资箱授权。已发出的动作可能完成。 | **停止出行** (Stop trip) cancels further commands for this trip. Host **F7** cancels team orders, help requests and chest access. Actions already sent may finish. |
| 来历不明的攻击 · Unseen attacker | 已确认的矿洞协助中，受伤时若剑程内没有可迎战的怪物，助手会撤离。途中按授权进食也不会取消撤离。到了上行梯旁先尝试离矿。 | During assisted combat or mining, damage with no target in sword range triggers a retreat. Eating an authorized meal en route keeps the retreat active. At the exit ladder the helper tries to leave first. |
| 梯口受阻 · Blocked ladder | 被挤开后按实际位置重新找路。分屏中临时受阻和等待站稳合计最多等 900 帧，仍受本次总时限约束。无路、超时或停手后须立即接管。 | The helper checks the route again after a shove. In split-screen, temporary blockages and waiting to stand still share a 900-frame allowance within the original time limit. Take over immediately if the route fails or assistance stops. |
| 被困 · Blocked | 停手后请立即接管战斗或撤离。看到 **已回到骷髅洞穴入口** 才确认离矿。已在洞口或矿内时，可在 **节庆** 逐席确认原地迎战、找梯、回血或撤离等可用操作。 | Take over combat or escape immediately. Look for **已回到骷髅洞穴入口** to confirm the exit. At the entrance or in the mine, use **节庆** (Festivals) to confirm available actions such as defense, ladder search, eating or retreat for one player. |
| 回执不明 · Unclear result | 核对钱包、背包、箱子和所在地图。存取结果不明会停止，不自动重试。恢复空闲后重新预览。 | Check the wallet, pack, chest and current map. An uncertain transfer stops the trip without retrying. Preview again when the helper is idle. |
| 赶晚 · Late return | 返抵车站已到 22:00 或房主等睡时，跳过卸货。卸货时到了 22:00，剩下的物资留在背包。 | If it is 22:00 or the host is waiting in bed when the bus returns, the helper skips unloading. At 22:00 any remaining cargo stays in the pack. |
| 就寝 · Bedtime | 单独出行回屋后，等到 22:00 或房主等睡时尝试写日记和就寝，可能覆盖当日日记和计划。团队排程统一安排就寝。最终由房主决定过夜。 | On a standalone trip the helper waits at home for 22:00 or the host to go to bed, then tries to write a journal and sleep. This can overwrite today's journal and plan. A team schedule handles bedtime together. The host decides when to end the day. |
