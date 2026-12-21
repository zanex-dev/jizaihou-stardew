# 更新日志 · Changelog

## 0.8.1 · 房主语音随包安装 / Host voices included

**[Windows ZIP · 0.8.1](https://github.com/zanex-dev/jizaihou-stardew/releases/download/v0.8.1/jizaihou-stardew-0.8.1-Windows.zip)** · [SHA-256](https://github.com/zanex-dev/jizaihou-stardew/releases/download/v0.8.1/SHA256.txt) · [升级说明](docs/releases/0.8.1.md#升级) · [Upgrade notes](docs/releases/0.8.1.md#upgrading)

- 中、英、日三语各 12 句，使用作者本人的声音和 MOSS-TTS v1.5（8B）预先合成。按 **V + 5** 道晚安，播放无需联网。升级保留本地设置和已有语言包。新增[自定义语音与 TTS 推荐](HOST_VOICE.md#简体中文)。
- The Windows installer adds 36 local lines in Chinese, English and Japanese, synthesized ahead of time with the author’s voice and MOSS-TTS v1.5 (8B). Press **V + 5** to say good night. Upgrades keep existing packs and settings. See [custom voices and TTS recommendations](HOST_VOICE.md#english).

## 0.8.0 · 一起过农场生活 / A day on the farm

**[Windows ZIP · 0.8.0](https://github.com/zanex-dev/jizaihou-stardew/releases/download/v0.8.0/jizaihou-stardew-0.8.0-Windows.zip)** · [SHA-256](https://github.com/zanex-dev/jizaihou-stardew/releases/download/v0.8.0/SHA256.txt) · [升级说明](docs/releases/0.8.0.md#简体中文) · [Upgrade notes](docs/releases/0.8.0.md#english)

### 简体中文

- **原生分屏。** StardewBridge 0.8.0 直接接入游戏的本地分屏，移除了 StardewMCP 依赖。用 `jz_join` 确认角色和副屏，**F7** 停止派单并交还控制。等待模型回复时，房主可以继续玩。
- **一起干活，也能临时改主意。** 打开[一起浇水和同行](星露谷求助.md#一起浇水和同行)，队友会从同一垄的另一端浇过来。按 **F4** 邀他散步，进店时他可以在门口等你。跟钓另行开启。农活日程中，**F6** 求助和 **F5** 蟹笼委托可以并存。
- **队友近况与日记。** 可选的 Host View 1.2.0 新增队友栏、沉浸模式和农场日记。一起浇过的菜成熟时，队友可能招呼你来收。下雨时，钓过鱼的同伴可能再约你。基础互动在本地运行，允许模型提起往事的选项默认关闭。
- **中断与恢复。** 部分田地被围时先做能到达的格子。通路恢复后重新查看田况。房主抢先浇过的格子，在派单前确认后不扣队友次数。可[查账本并预览续作](星露谷求助.md#中断后继续日程)，结果不明的动作不会自动重发。
- **本地房主语音。** 支持中、英、日语音包，按住 **V** 换语言、调音量或静音。升级保留受支持的本地录音和设置。标准包不附带录音。
- **从 0.7.0 升级。** 请同步更换桥接和 Python 控制器，重新同步名单与责任田。使用 Host View 时，另装同一整包里的 1.2.0。

### English

- **Native split-screen.** StardewBridge 0.8.0 now uses Stardew Valley’s local split-screen directly. StardewMCP is no longer required. Confirm characters and screens with `jz_join`. **F7** stops new orders and hands control back. The host can keep playing during model requests.
- **Working together.** Enable [shared watering and walks](PLAYER_GUIDE.md#water-together-and-take-a-walk) to meet halfway along a row. Invite a farmhand with **F4**. They can wait outside a shop or, with fishing enabled, cast beside you. An **F6** call and an **F5** crab pot order can now coexist during daily work.
- **Crew and journal.** Optional Host View 1.2.0 adds a crew bar, immersive mode and a farm journal. A farmhand may call you over when a shared crop ripens or invite you fishing again when it rains. These moments run locally. Model recall is off by default.
- **Interruptions and recovery.** Farmhands work reachable tiles first and check the field again when a path opens. A tile you finish before dispatch costs the helper no action once verified. Review the ledger before [resuming a schedule](PLAYER_GUIDE.md#daily-farm-work). Unconfirmed actions are never retried automatically.
- **Local host voices.** Hold **V** to switch between installed Chinese, English and Japanese packs, adjust volume or mute. The installer keeps supported clips and settings. The standard bundle contains no recordings.
- **Upgrading from 0.7.0.** Replace the bridge and Python scripts together, then sync names and plots. If you use Host View, install 1.2.0 separately from the same bundle.

## 0.7.0 · 自主生活与长期协作 / Autonomous schedules and shared goals

[中文发行说明](docs/releases/0.7.0.md#简体中文) · [English release notes](docs/releases/0.7.0.md#english)

- 在「农活」选择助手偏好、共同目标和天数。机动助手可跨日轮换。本轮保留晨间分工和收工小结。
- 选择「补种收集包」后，先看开放的收集包、所选助手背包和农场作物。优先挑杂草少的地，给未完成的收集包保留普通材料。也可为铜工具、鸡舍和首次扩建备料。
- 目标不会额外授权买种、送礼或出行。玩家决定熔炼、捐赠、升级和施工。0.7.0 四人分屏验证了 3 个加速游戏日。28 天跨季测试使用 0.6.0 基础日程。

- Assign roles, shared goals and a schedule in the Farm work tab. Flexible helpers can rotate across days. Morning plans and evening reports last for the current run.
- Targeted planting checks open bundles, selected inventories and existing crops. Helpers favor plots with fewer weeds and keep ordinary bundle ingredients out of scheduled sales and gifts. They can also plan for a copper tool, a coop or the first house upgrade.
- Goals grant no extra permission to buy seeds, give gifts or travel. Players handle smelting, donations, upgrades and construction. The 0.7.0 test covered 3 accelerated days in four-player split-screen. The 28-day season change used 0.6.0 basic scheduling.

## 0.6.1 · 矿洞撤离与农场出货 / Retreat and shipping

- 受到无法近身应对的攻击后，进食不再取消撤离。被挤离梯口会重新寻路，已在上行梯旁时优先离矿。
- 农活助手会走到可达的原版大出货箱，按本席菜单核对投放量。旧库存单独保留。走不通时可停止派工，在 **开路** 页预览并单独确认清除最多三格普通杂草或小石头。
- Damage from outside sword range triggers a retreat that survives a meal. Helpers check the route again after a shove and prioritize the exit at the ladder.
- Scheduled shipping uses a reachable full-size bin and verifies each in-game menu action. The separate **开路** tab previews up to three weeds or small rocks. Clearing a path requires its own confirmation.

## 0.6.0 · Windows 本地整包 / Local Windows build

- [多人日程](星露谷求助.md#种植和生活安排)可以将田间工作、出货、拜访邻居和一席短程下矿安排在同一天。各项额度独立，整轮共用。选定助手被接管时停止团队派工。手动单席出行仍只跟随本席。
- 支持单格开垦、春夏秋普通种子选择、库存优先和按剩余收成估算收益。只出货本轮当日核实的新增普通蔬果。走访优先寿星，另行授权后只送本席已知对方喜欢的普通物品。可查看社区中心、工具、农舍和建筑进度。
- [骷髅洞穴往返](MINING.md)增加长程和可选的工具栏食物、限额楼梯、指定物资箱。Ctrl+Shift+F6 在农场普通箱旁授权或撤销，和 F9 鱼饵箱独立。按 F7 停止后怪物仍会攻击。
- 祝尼魔赛车在同一位置反复失败时调整起跳，并改进滑落和落石应对。两种帧时长各 20 个固定开局离线跑通，样本也用于调校。
- 本地构建不会更改已安装版本。压缩包包含中英文说明、安装脚本、StardewBridge 0.6.0 和可选 Host View 1.1.0。

The [daily scheduler](PLAYER_GUIDE.md#work-visits-and-spending) can coordinate field work, shipping, visits and a short mining trip. All purchases, shipments, gifts and visits start with zero allowance. Optional tilling and seed selection respect assigned plots and the remaining season. A read-only report shows bundle, tool and construction progress.

[Skull Cavern trips](MINING.md) add an extended run, optional food, limited staircases and a designated supply chest. Junimo Kart adjusts jumps after repeated misses. Both sets of 20 fixed test starts completed in offline physics trials. These were tuning samples. The Windows download on the public release page has not been updated by this build.

## 0.6.0-alpha.10 · Windows 预览版 / Preview

- [日常农活](星露谷求助.md#日常农活)可以单独勾选空壶补水和播种。仅使用本席普通当季种子，在自己的空锄地播种。买种默认 0 金，整轮共用上限，跨天不重置。到皮埃尔店里核对报价，交易后核验背包和余额。
- [骷髅洞穴往返](星露谷求助.md#骷髅洞穴往返)可以安排一位助手从农场或小屋出发，在普通日或沙漠节乘巴士入洞、迎战或短程下矿，随后撤离并回屋。票价需另行确认。往返任务不吃食物、不放楼梯。停手后怪物仍会攻击。
- [街机整局挑战](星露谷求助.md#街机整局挑战)支持草原之王和祝尼魔赛车，每局上限 108000 帧或 30 分钟。保留短时辅助、单席停止和 F7 全停，结束不重开。

- [Daily farm work](PLAYER_GUIDE.md#daily-farm-work) adds optional refills and sowing on each helper's own tilled soil. Seed purchases default to zero. All selected helpers share one budget across all days. Helpers check Pierre's prices, inventory and balance.
- A [Skull Cavern round trip](PLAYER_GUIDE.md#skull-cavern-round-trip) takes one helper from home or the farm to the desert and back by bus on ordinary days or during the Desert Festival. Confirm the fare separately. Defense and short mining trips use no food or staircases. Monsters can attack after a stop.
- [Arcade challenges](PLAYER_GUIDE.md#arcade-challenges) allow a single run of Prairie King or Junimo Kart for up to 108,000 frames or 30 minutes. Short assists, individual stops and F7 remain available. Neither game restarts automatically.

## 0.6.0-alpha.9 · Windows 预览版 / Preview

- [日常农活](星露谷求助.md#日常农活)支持一次选择一至三名助手，安排 1–28 个农场日，每席每天 1–64 项。按田况、体力、浇水壶和背包余量分工。跨田接力和抚摸室外畜禽默认关闭。
- 派单台和 `farm_daily.py` 默认本地排活。可额外授权模型选择优先项，预览不调用模型。夜间助手尝试回屋、写日记和就寝，房主自己决定何时睡。
- F7、失焦或手动接管已选助手会撤销整轮后续派工。修复 Windows 下多席并发写日志时漏行的问题。

- [Daily farm work](PLAYER_GUIDE.md#daily-farm-work) supports one to three helpers for 1–28 farm days with 1–64 tasks per helper each day. Scheduling considers crop state, stamina, water and bag space. Plot sharing and outdoor animal care are optional.
- The task panel and `farm_daily.py` plan locally by default. Models can suggest priorities with explicit permission. Previews make no model requests. Selected helpers try to return home, write journals and sleep. The host decides when to go to bed.
- F7, losing game focus or taking over a selected helper cancels future work for the entire run. Concurrent log writes on Windows now preserve each helper's entries.

## 0.6.0-alpha.8 · Windows 预览版 / Preview

- [节庆分工](星露谷求助.md#节庆和小游戏)默认本地计算，按同场助手的状态和可用按钮给出建议。可另行确认本轮询问各席模型，遇险时优先本地处理。查看其他席会重读可用操作，每席单独确认。
- 沙漠节可在[骷髅门旁](星露谷求助.md#骷髅洞穴)确认入洞迎战、短程或长程。长程会列出楼梯额度、还需找梯的层数和背包空位。原版进洞请求未核实时，取消本次协助。
- 本机分屏同层可指定一名队友进行掩护，最多 45 秒、24 剑。读取队友本屏生命值，按各席目标分开敲石，优先共用可达的梯子。分屏停手后怪物仍会攻击。

- The [Festivals tab](PLAYER_GUIDE.md#festivals-and-minigames) suggests roles for farmhands in the same scene. Local rules are the default. Model requests require a separate opt-in for each round. Urgent situations use local rules. Viewing a player refreshes the available actions. Each action still needs confirmation.
- During the Desert Festival, confirm defense or a mining run at the [Skull Cavern door](PLAYER_GUIDE.md#skull-cavern). Check the staircase allowance, floors left to search and bag space before a floor 30 run. Assistance cancels if the game does not request the expected first floor.
- Cover a nearby split-screen teammate for up to 45 seconds and 24 swings. Health comes from each player's own screen. Miners avoid targeting the same rock and try to use reachable ladders together. Monsters can still attack after a stop.

## 0.6.0-alpha.7 · Windows 预览版 / Preview

- 沙漠节新增[长程下矿](星露谷求助.md#骷髅洞穴)。从第 1 至 29 层出发，以第 30 层为目标，含撤离最多 480 秒、120 镐、72 剑。食物单独确认，最多 4 份。保留单层找梯和连续下 3 层。
- `CavernStairs` 默认关闭。按席配置后，每趟仍需确认楼梯的格子和上限。优先使用附近可达的普通梯，确认原版放置结果后才下层。
- 优先迎击近身怪物，跳过倒地的木乃伊。队友挖掉石块、挖出新梯或撤离路线受阻时，重新核对路线。手动接管时停止展览会测力和节庆钓鱼。

- A new [Skull Cavern](PLAYER_GUIDE.md#skull-cavern) option targets floor 30 during the Desert Festival. The run includes the exit attempt and allows 480 seconds, 120 pickaxe swings and 72 sword swings. Players can authorize up to four servings. Single-floor and three-floor options remain available.
- `CavernStairs` defaults to zero. Each player confirms the stack and limit for that run. Nearby reachable ladders take priority. The bridge verifies each staircase placement before descending.
- Target nearby threats first and skip collapsed mummies. Recheck routes when a teammate removes a rock, uncovers a ladder or the path back is blocked. Manual controls interrupt the Fair strength game and festival fishing.

## 0.6.0-alpha.6 · Windows 预览版 / Preview

- 展览会可逐席确认买币、取消、兑奖和占卜。新增单笔上限 `FairGold` 和 `FairPrizes`，默认关闭。买币后如仍不能行动，可读完收据再走。转盘下注仍单独授权。
- 冰钓首次获胜可逐格收取奖品，奖品栏清空后确认原版「确定」，让颁奖剧情继续。
- 修复飞镖、21 点和街机入场问答收起时挡住本席输入的问题。飞镖显示团队核桃进度，娃娃机核对扣费。两台游戏在结算后都可原地重新确认开局。摊位连续操作会在手柄摇杆、方向键或扳机接管时停止。

- Fair visitors can confirm token purchases, cancel, redeem a prize or request a fortune reading. The new per-purchase limits `FairGold` and `FairPrizes` default to zero. Finish the receipt if movement stays locked. Wheel stakes have a separate budget.
- First-time ice fishing winners can collect each reward, then use the original OK button on the empty tray to continue the ceremony.
- Fixed a closing dialogue blocking darts, CalicoJack and arcade controls. Darts now shows the team's Golden Walnut progress. The crane game checks the entry charge. Both games allow a fresh confirmation after a round ends. Stick, D-pad and trigger input interrupt ongoing booth controls.

## 0.6.0-alpha.5 · Windows 预览版 / Preview

- 沙漠节竞速猜中后，获奖席位会显示「竞速奖励待领」。回摊位继续领奖对白，逐格确认收取彩蛋。切换菜单或离开地图后，旧按钮失效。
- 修正骷髅洞穴当前评级和今日最高评级少显示一级的问题。最高评级尚未产生时仍显示 0，不能向吉尔提交。

- The Desert Festival panel now flags race winnings for each winner. Return to the booth, advance the reward notice and collect Calico Eggs one stack at a time. Changing menus or leaving the map invalidates the old buttons.
- Corrected an off-by-one error in the current and best Skull Cavern ratings. The best rating stays at zero until the team has a result that Gil accepts.

## 0.6.0-alpha.4 · Windows 预览版 / Preview

- 沙漠节在[骷髅洞穴](星露谷求助.md#骷髅洞穴)新增原地迎战、吃一份食物和从上行梯撤离。原来的本层找梯仍可单独使用。
- 每席可确认连续下矿，最多下 3 层、120 秒、36 镐、24 剑，遇险或到目标层尝试撤离。食物另选，仅用确认过的普通沙拉或野外零食，连续下矿最多 2 份。
- 换层时仍能停止本席。房主 F7、失焦或玩家接管后不会继续自动操作。分屏中怪物仍会攻击。

During the Desert Festival, [Skull Cavern](PLAYER_GUIDE.md#skull-cavern) now offers sword defense, a single meal and an exit via the upward ladder. Single-floor searches remain available.

- Each player can confirm up to three descents, 120 seconds, 36 pickaxe swings and 24 sword swings. The bridge tries to leave on danger or at the target. Optional food is limited to the confirmed stack of normal Salad or Field Snack, up to two servings per run.
- Stop one player even during a floor change. Host F7, focus loss or manual takeover interrupt assistance. Monsters can still attack in split-screen.

## 0.6.0-alpha.3 · Windows 预览版 / Preview

- 沙漠节在骷髅洞穴可确认本层找梯。每次最多挥镐 12 次或持续 60 秒。找到梯子后单独确认下层。单人到梯旁或遇敌时会尝试打开背包暂停，分屏停手后怪物仍能攻击。详见[矿洞操作](星露谷求助.md#节庆和小游戏)。
- 马龙的任务板显示各项彩蛋奖励。按游戏任务状态区分进行中、已完成和失败，当天任务移除后保留已观察到的结算结果。游戏自动发奖。
- 夏威夷宴会投料后可查看镇长位置，继续品汤对白和结果提示。冬日星盛宴支持继续收礼提示并核对背包增量。

During the Desert Festival, search one Skull Cavern floor for a ladder. Each run lasts up to 12 swings or 60 seconds. Confirm descent separately. In solo play, the bridge tries to open your inventory at a ladder or when danger approaches. **Monsters keep attacking in split-screen.** See the [player guide](PLAYER_GUIDE.md#festivals-and-minigames).

- Preview Calico Egg rewards and track Marlon's challenge through completion or failure. The panel keeps observed results for the day after the game removes the order.
- Find Lewis after contributing to the Luau, follow the tasting and read the result. Continue the Winter Star gift scene and check the observed inventory change.

## 0.6.0-alpha.2 · Windows 预览版 / Preview

- 在[节庆页](星露谷求助.md#节庆和小游戏)查看马龙的两项任务。全队每天选一次，进入骷髅洞穴后能看进度。探索和战斗由玩家操作。
- 沙漠节彩蛋商店和夜市的魔法船、装饰船支持逐行查看和单件购买。夜市沿用金币上限。彩蛋消费默认关闭，可用 `CalicoEggs` 分席设置单笔上限。
- 万灵节支持两种原版迷宫。确认后走到箱旁，开箱另行确认。手动接管、受阻、换场或超时都会停。可以逐页继续部分节庆对白，问题留给玩家选择。

Choose one of Marlon's two daily challenges for the team on the [Festivals tab](PLAYER_GUIDE.md#festivals-and-minigames). Track progress while exploring Skull Cavern yourself.

- Browse and buy one item at a time at the Calico Egg shop and the Magic Shop and Decoration boats. Night Market purchases use existing gold limits. Set a per-player `CalicoEggs` limit to enable egg purchases.
- Walk to the chest in either vanilla Spirit's Eve maze and confirm opening it separately. Manual input, an obstruction, a scene change or the time limit stops movement. Advance supported dialogue pages individually and answer questions in the game.

## 0.6.0-alpha.1 · Windows 预览版 / Preview

在派单台的[节庆页](星露谷求助.md#节庆和小游戏)选择角色。多日活动需要本人先进入已开放的场地。已有存档请先备份，用副本试跑。

- 鳟鱼大赛每次兑换一张金色标签。鱿鱼节按当天实际钓获显示各档进度，摊位发奖后可以逐格收进背包。
- 夜市潜艇支持确认下潜、单竿协助、收鱼和上浮。1000 金船费沿用每席金币上限。同船有队友时由玩家商量升降。美人鱼演出结束后可以逐个演奏贝壳。
- 沙漠节可免费预测竞速、接威利的委托、查看团队最高评级并向吉尔提交。马龙处挑选挑战、矿洞探索和商店付款仍由玩家完成。
- 夏威夷宴会和冬日星盛宴按背包格确认一件物品。月光水母起舞可查看同场玩家，房主能发起镇长对话。万灵节按奇偶年核对迷宫宝箱，玩家走到旁边才能开箱。

Choose a player on the [Festivals tab](PLAYER_GUIDE.md#festivals-and-minigames). Enter the open venue first. Back up your save and test the preview on a copy.

- Exchange one Golden Tag at the Trout Derby. Track daily SquidFest tiers and collect issued prizes one stack at a time.
- Confirm a submarine dive, assist one cast, collect the catch and surface. The 1,000g fare uses the player's gold limit. Shared trips need in-game agreement. Play individual shells after the mermaid show.
- Pick a racer for free, take Willy's request or submit the team's best rating to Gil at the Desert Festival. Choose Marlon's challenge, explore the mines and shop in person.
- Confirm a single Luau ingredient or Winter Star gift. Check attendance and speak to Lewis at the Moonlight Jellies. At Spirit's Eve, walk to the chest for that year's maze to open it.

## 0.5.0 · Windows

[简体中文](#节庆和小游戏) · [English](#festivals-and-minigames)

### 节庆和小游戏

派单台新增「节庆」和「游戏」两页。先在游戏里进入场地或与机器互动，再选 P1 或已启用的助手，查看当前能做的操作。每次只确认一项，得分、奖品和余额都从游戏读取。

- **复活节、花舞节**　助手每次可寻 1～12 枚蛋，面板显示本席计数和剩余时间。相邻玩家可以发起邀舞，邀请和接受都由当事人在游戏里确认。
- **展览会、冰雪节**　可逐件摆放和取回共享展品，查看评审分数和星星币。支持展览会钓鱼、弹弓、力量测试和转盘。冰钓可查看冰洞和预计落点，再确认协助一竿。多人离场时逐席点准备，展览会要先取清展品。
- **街机、飞镖、抓娃娃**　可控制草原之王的移动和射击、祝尼魔赛车的跳跃，或瞄准后投一镖。抓娃娃分横移和纵移两步，入槽后可从领奖栏逐件领取。
- **赌场和消费**　老虎机和 21 点使用齐币，展览会转盘使用星星币。`ClubCoins` 和 `StarTokens` 分席设限，默认均为 0。赢回的代币不会补回额度。金币入场费沿用原有单笔上限。
- **停止操作**　可只停当前席。**F7** 会停止所有席位的小游戏输入，同时撤销原有委托。已出手的动作仍由游戏结算。

### Festivals and minigames

The task panel adds **节庆** (Festivals) and **游戏** (Games). Enter the venue or interact with a machine in the game, then choose P1 or an enabled farmhand. Confirm one action at a time. Scores, prizes and balances come from the game.

- **Egg Festival and Flower Dance.** Ask a farmhand to collect 1–12 eggs per request and check their count and the time left. Players standing next to each other can start a dance invitation. Each player confirms their own choice in the game.
- **Stardew Valley Fair and Festival of Ice.** Place and retrieve Grange Display items one at a time and check the judging score and Star Tokens. Play the fishing and slingshot games, strength test and spinning wheel. For ice fishing, check the nearest hole and the predicted landing tile before confirming a cast. Each player can ready up to leave. Empty the display before leaving the fair.
- **Arcade, darts and crane game.** Move and shoot in Journey of the Prairie King, time jumps in Junimo Kart or aim and throw one dart. Move the claw across, then down. Collect eligible prizes individually from the rewards menu.
- **Casino and spending limits.** Slots and CalicoJack use Qi Coins. The fair wheel uses Star Tokens. Set `ClubCoins` and `StarTokens` separately for each player. Both limits default to zero. Winnings do not replenish them. Gold entry fees follow the existing per-transaction limit.
- **Stopping input.** Stop one player's controls from the panel. **F7** stops minigame input for everyone and also cancels existing requests. The game can still resolve actions already underway.

## 0.4.0 · Windows

[简体中文](#简体中文) · [English](#english)

### 简体中文

Windows 整包提供中英双语的[安装指南](先看这里.md)和[操作手册](星露谷求助.md)。[英文手册](PLAYER_GUIDE.md)保留中文按钮原文，方便对照派单台。

#### 队友和模型

- 房主固定为 P1。现在可以从 P2、P3、P4 中任选一到三名助手，也可以只启用 P4。没有自定义配置时，仍由 P2 的 Codex 和 P3 的 Gemini 帮忙。
- 每名助手可以单独选择 Codex CLI、Gemini（`agy`）或兼容 Chat Completions 的接口。不同角色可以共用模型，P2 和 P4 可以共用一份 Codex 登录。新增[双 Codex 与 Gemini 示例](可选/双Codex与Gemini.json)。
- 在 `farm_seats.json` 里可以分别指定角色名和责任田。新增 `.\install.ps1 -SyncNames`，把名单同步到 StardewBridge，保留已有的单笔预算。模型设置留在控制器一侧。

#### 派单和接力

- 新增 **Shift+Alt+F6** 点名 P4 求助、**Shift+Alt+F5** 指派 P4 照料蟹笼。派单台和命令行按配置列出席位。P4 的建筑升级和住宅改造单笔上限默认为 0 金。
- 给三名助手各指派一只蟹笼，三人可以同时接单。不点名时，求助可以按席位顺序从 P2 转交给 P3，再转给 P4，跳过离线助手。田间接力只交接确认没做完的格子。
- 新角色入场时，如果 StardewMCP 已报告在线但还没给出角色名，其他就绪的助手可以照常接单。角色名明确与配置不符时，控制器会停止操作。

#### 可选的 Host View 1.1.0

- Windows 整包附带 Host View。房主可以点「只看房主」或「显示分屏」，也可以按 **Ctrl+F2** 切换。隐藏画面后助手仍在线，下次启动会沿用上次的选择。

### English

The Windows ZIP includes the [installation guide](INSTALL.md) and [player guide](PLAYER_GUIDE.md) in both English and Simplified Chinese. The English guide translates the task panel labels alongside the Chinese text you see in the game.

#### Farmhands and models

- The host plays as P1. Choose any one to three farmhands from P2, P3 and P4, including P4 alone. Without a custom configuration, P2 still uses Codex and P3 uses Gemini.
- Each farmhand can use Codex CLI, Gemini through `agy`, or a Chat Completions compatible service. Farmhands can share a model. The [three-farmhand example](可选/双Codex与Gemini.json) uses one Codex login for P2 and P4, with Gemini on P3.
- Set each farmhand's character name and plot in `farm_seats.json`. Run `.\install.ps1 -SyncNames` to copy the roster to StardewBridge. This preserves existing spending limits and keeps model settings in the controller.

#### Assignments and handoffs

- Press **Shift+Alt+F6** to call P4 or **Shift+Alt+F5** to assign a crab pot to P4. The task panel and command line show the configured players. P4's spending limit for building upgrades and home renovations defaults to 0g per transaction.
- Three farmhands can work on three different crab pots at once when you assign each pot to a specific farmhand. If you leave a request open to the team, P2 can pass it to P3 and P3 to P4, skipping offline players. When farmhands share fieldwork, they pass on only tiles they know are unfinished.
- If StardewMCP reports a new farmhand online before their name is available, other farmhands can keep taking requests. The controller stops if a reported name conflicts with the roster.

#### Optional Host View 1.1.0

- The Windows package includes Host View. Click **只看房主** (host only) or **显示分屏** (show split-screen), or press **Ctrl+F2**. Farmhands stay connected when you hide their views. Host View remembers your choice the next time you play.
