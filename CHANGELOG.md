# 更新日志 · Changelog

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
