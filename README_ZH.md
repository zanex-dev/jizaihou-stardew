# 星露谷协作

[![最新发布](https://img.shields.io/github/v/release/zanex-dev/jizaihou-stardew?label=release&color=1f7a58)](https://github.com/zanex-dev/jizaihou-stardew/releases/latest)
[![附件下载量](https://img.shields.io/github/downloads/zanex-dev/jizaihou-stardew/total?label=asset%20downloads&color=28689a)](https://github.com/zanex-dev/jizaihou-stardew/releases)
[![Windows CI](https://github.com/zanex-dev/jizaihou-stardew/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/zanex-dev/jizaihou-stardew/actions/workflows/ci.yml)
[![Windows · SMAPI 4.5.2](https://img.shields.io/badge/Windows-SMAPI%204.5.2-386294)](先看这里.md)
[![PolyForm 非商业许可 1.0.0](https://img.shields.io/badge/license-PolyForm%20Noncommercial-79499b)](LICENSE)

**[English](README.md)** · [安装指南](先看这里.md) · [玩家手册](星露谷求助.md) · [0.7.0 说明](docs/releases/0.7.0.md#简体中文) · [更新日志](CHANGELOG.md)

在一台 Windows 电脑上开一座《星露谷物语》农场。你当房主，带一到三名电脑队友。你去钓鱼的时候，可以让一人照料田地、一人进镇送礼，另一人搭巴士去骷髅洞穴。**日常分工在本地运行，无需模型账号。**

**[下载 Windows 整包 0.7.0](https://github.com/zanex-dev/jizaihou-stardew/releases/download/v0.7.0/jizaihou-stardew-0.7.0-Windows.zip)** · [SHA256.txt](https://github.com/zanex-dev/jizaihou-stardew/releases/download/v0.7.0/SHA256.txt) · [发布页 v0.7.0](https://github.com/zanex-dev/jizaihou-stardew/releases/tag/v0.7.0)

下载 `jizaihou-stardew-0.7.0-Windows.zip`，完整解压到新目录。先备份存档，用副本试跑。GitHub 自动生成的源码包不含编译好的模组。

![同一局四人分屏。房主在屋里，右上的矿工在巴士站，左下的助手在皮埃尔店里，右下的助手已经收了菜。](docs/screenshots/farm-day.png)

*0.7.0 四人分屏实录。右上赶车，左下走访，右下留在农场。*

## 三个人，三天，一笔买种钱

在 [农活 → 自主生活](星露谷求助.md#自主生活与长期协作) 选「社区中心」，勾选「在空锄地播种」，再选「补种收集包」。先给助手划好责任田，买种预算留在 0，预览后再确认。

- **只补缺的作物。** 助手会查看已开放的收集包、所选助手的背包和田里的活株。两个人各带两粒花椰菜种子，收集包缺一株，实测三天合计只用了一粒。杂草毁苗后仍可能补种。
- **出货前先留材料。** 收集包还缺的普通材料会按品种保留，日程中的送礼也会避开。需要星级的物品和最后交付由你处理。
- **钱按整轮算。** 如果给三个人安排三天、买种共批 120 金，第一天用掉 80，后两天合计还剩 40。每个人的单笔上限也生效。默认不买种、不买车票。
- **早上看分工，晚上看结果。** 可以选种植、牧养、矿工、社交或机动，也可以一起为铜工具、鸡舍和首次扩建备料。助手不会替你熔炼、捐赠或开工。

## 哪种玩法适合你？

| 想做什么 | 从哪里开始 |
| --- | --- |
| 自己给农场工下指令，查看背包、移动或操作箱子 | [StardewMCP 0.8.0](https://github.com/duckxy166/stardew-ai-agent/blob/v0.8.0/docs/features.md) 提供这些基础操作和本机分屏。本插件的助手依赖它。 |
| 用聊天约定明天的事，给伙伴划责任田、设每日消费上限 | [Game Sidekick 的《星露谷物语 AI 好伙伴》](https://github.com/dy0000/game-sidekick/blob/main/docs/stardew-coop-guide.md) 提供这类玩法。 |
| 自己当房主，让几个人一起准备同一份材料 | 星露谷协作把多人日程、收集包留货和整轮预算放在一个派单台。你能先看计划，再分别允许买种、送礼和出行。 |

## 还能一起做什么？

| 派单台入口 | 一次确认能做什么 |
|---|---|
| [农活](星露谷求助.md#日常农活) | 安排一至三名助手照料责任田 1–28 天。先采收、浇水，再按需补水、用普通当季种子播种。补水、播种、跨田接力和摸室外畜禽默认关闭。勾选播种后可填整轮买种上限 0–9999 金，所有已选助手共用，换日不重置。默认 0 金只用现有种子。另可逐项授权锄地、出货、走访、送礼和短程下矿。 |
| [出行](星露谷求助.md#骷髅洞穴往返) | 派一名助手尝试搭巴士往返、进骷髅洞穴并回家。票价上限 0–500 金，默认只搭免费车。可选首层迎战、短程或长程。按需进食、存取物资箱、长程放梯均默认关闭。见[出行手册](MINING.md)。多人同层掩护在[节庆页](星露谷求助.md#骷髅洞穴)逐席确认。 |
| [游戏](星露谷求助.md#街机整局挑战) | 《草原之王》和《祝尼魔赛车》可选整局挑战，每次最多 108000 帧，按每秒 60 帧约 30 分钟。前者可使用局内道具和街机币升级，后者按所选模式尝试起跳。可能提前失败，结束后不重开。 |

买种和巴士车票另受[本席金币单笔上限](星露谷求助.md#金币单笔上限)约束，助手默认不能花金币。派单台默认在本地排活，可另选让模型建议优先项。助手会尝试回屋，过夜由房主决定。**分屏停手后怪物仍会攻击，受阻时请立即接管。**

[节庆和游戏](星露谷求助.md#节庆和小游戏)还支持邀请队友共舞、合用展台、参加冰钓、投飞镖和抓娃娃。得分和奖励由游戏结算。齐币与星星币默认都不能通过派单台下注。

整包也附有[英文安装指南](INSTALL.md)和[英文操作手册](PLAYER_GUIDE.md)。派单台和模组提示仍显示中文，英文手册列出了常用按钮的中英对照。

| 0.7.0 · 补种花椰菜 | 0.6.0 · 农活与两台街机同场 |
| --- | --- |
| ![左下的助手举起花椰菜种子。](docs/screenshots/one-seed.png) | ![右上在田里，左下打草原之王，右下开矿车。](docs/screenshots/arcade.png) |

## 两只蟹笼，三份鱼饵

如果箱子里只有 3 份普通鱼饵，你还想留 2 份钓鱼，可以先用 **F9** 指定鱼饵箱，再请两名队友各收一只蟹笼。箱子和笼子要在同一张地图上。

实测时，两名队友都没带饵。他们从小屋赶到岸边，各收了一只小龙虾。先到的人从箱里拿了 1 份补饵，后到的人只收了渔获。派单台上有两条回执，第二条写着「箱余 2，保留 2」。

| 你想做的事 | 怎么操作 |
| --- | --- |
| 接着浇完剩下的地 | 用单次命令发起接力。下一位只接手确认没浇的格子，结果不明的先留给你核对。 |
| 留 5 个金星防风草做献祭 | 出货时指定品质、数量和保留量。背包有 6 个时能卖 1 个，剩 5 个再按同样要求出货就会停下。 |
| 升级两座同名鸡舍中的一座 | 在罗宾处打开建筑菜单，按位置选鸡舍，核对工期、金额和材料，确认后开工。助手通过插件升级建筑或改造住宅的单笔上限默认为 0 金。 |
| 把小龙虾递给房主 | 两个角色站到相邻格，在派单台选择物品和收件人。收件人在游戏里点了接受，物品才会转手。 |

## 需要装哪些东西

社区模组 [StardewMCP](https://github.com/duckxy166/stardew-ai-agent) 提供本地分屏，让农场工能各自寻路、查背包、干农活。本项目的 **StardewBridge** 在游戏里处理房主按键、菜单和操作结果。Python 控制器通过[自在法](https://github.com/zanex-dev/jizaihou)读取游戏状态、分派委托、传递队友的答复。[安装指南](先看这里.md#安装)里有 StardewMCP 和自在法的项目链接。

| 玩法 | 需要准备的内容 |
| --- | --- |
| 房主自己放笼、收渔获、指定鱼饵箱 | Windows 版游戏、SMAPI 和整包里的 StardewBridge |
| 在游戏外查看工单、确认建筑或工坊操作 | 再装 Python 3.15 和自在法，派单台还需要 `tkinter` |
| 安排日常农活、骷髅洞穴往返，或用单次命令让队友浇水、收菜、存取物品或集合 | 在控制器环境里加装 StardewMCP，启用本地分屏。这些功能可以不用模型 |
| 用按键叫 AI 队友过来或托管蟹笼 | 在本地分屏的基础上，为助手配置已登录的 CLI 或兼容 Chat Completions 的服务 |
| 隐藏助手画面 | 需要 StardewMCP 和整包里可选的 Host View 1.1.0 |

## 快速上手

### 先试房主按键

1. 先备份存档，用副本试跑。升级前按 **Ctrl+C** 停止旧监听，保存并退出游戏。确保游戏已装好 SMAPI。
2. 完整解压 Windows 整包，在含 `install.ps1` 的目录打开 PowerShell。默认 Steam 路径运行 `.\install.ps1`，其他位置用 `.\install.ps1 -Game (Read-Host "游戏目录")`。脚本只安装 StardewBridge。要改角色名或加 P4，可以先按下节配好名单，安装时加 `-SyncNames`。
3. 用 SMAPI 启动并进入农场。**先选箱再派单，指定、更换或解除鱼饵箱都会清空委托。** 站到普通木箱或石箱旁，指着箱子按 **F9**，看到「已指定鱼饵箱，给房主留 2 份」就装好了。指着同一个箱子再按一次可解除授权。

房主在工具栏选中蟹笼，指向相邻的水面按 **Alt+F5** 放笼。自己放的笼用 **Shift+F7** 收取、补饵。完整操作见[房主按键](星露谷求助.md#房主按键)。

### 带队友进农场

1. 按[安装指南](先看这里.md#安装)准备 Python、自在法和 StardewMCP。从源码安装自在法时，在自在法仓库根目录运行 `python -m pip install -e . --no-deps`，用 `python -c "import jizaihou, tkinter"` 核对环境。保持 `SplitScreen = true`，给每名农场工准备一间小屋，启用对应席位。游戏和脚本用同一 Windows 账户运行。
2. 默认 P2 叫 `Codex`，用 Codex CLI，P3 叫 `Gemini`，用 `agy`。只带一人、增加 P4 或换模型时，把[席位示例](farm_seats.example.json)或[双 Codex 与 Gemini 示例](可选/双Codex与Gemini.json)复制到 `install.ps1` 旁，改名为 `farm_seats.json`。只留要用的席位，按[配置说明](星露谷求助.md#选助手和模型)填写游戏角色名和可用模型。角色名要各不相同，模型可以共用。
3. 增加 P4 或改角色名时，退出游戏后运行 `.\install.ps1 -SyncNames`。非默认路径同样加 `-Game` 参数。脚本会在安装模组时同步名单，不会创建角色或分屏。
4. 进入农场，在整包目录运行下面两条查询。用 `host` 输出里的 `save` 和 `pots.player` 填写存档文件夹名和房主角色名，保留存档名末尾的数字。用 `farm` 核对已入场的助手。

```powershell
python -X utf8 farm_help.py host
python -X utf8 farm_help.py farm
$env:STARDEW_TRIO_SAVE = Read-Host "存档文件夹名"
$env:STARDEW_TRIO_HOST = Read-Host "房主角色名"
```

### 房主按键

在同一窗口运行 `python -X utf8 farm_help.py assist`。只想让队友答话，可以把 `assist` 换成 `listen`。等至少一名助手就绪、游戏解除暂停且终端显示「求助模式已启动」后，再发第一单。

- **F6 会清空旧委托，包括每日巡收。** 想叫人过来，在农场空地按 **F6**，给接单的队友让出位置。`assist` 模式下，接单的队友会尝试走到你按键时所在的格子。
- 想请人收蟹笼，站在岸边，指向相邻的笼按 **F5**。助手只照料自己的笼或无主笼。给 **F5** 或 **F6** 加 **Shift** 点名 P2，加 **Ctrl** 点名 P3，加 **Shift+Alt** 点名 P4。
- **Ctrl+Shift+F5** 切换所指蟹笼的每日巡收。**Ctrl+F7** 只撤销这只蟹笼的委托。
- **F7** 撤销全部委托、日常农活和出行，同时停止所有席位的小游戏与矿洞输入。已交给游戏的动作可能继续。按 **Ctrl+C** 停止监听，等进程退出后再运行[单次农活命令](星露谷求助.md#在-powershell-里操作)。

只用派单台时，运行上面的 `host` 查询并设置两个环境变量，再运行 `python -X utf8 farm_panel.py`。另开窗口时需要在新窗口重新设置这两个变量。用法见[派单台](星露谷求助.md#派单台怎么用)。

用「农活」或「出行」前先停止监听，一次运行一种。让助手在农场或自己的小屋空闲，先预览，再确认，7 秒内切回游戏。点「停止农活」或「停止出行」可停止后续任务。失焦、手动接管或关闭面板也会停止。出行只管当天，农活在核对新日期后继续，直到安排的天数用完。

### 只看房主

退出游戏，把整包内 `可选\HostView-1.1.0.zip` 里的 `HostView` 文件夹解压到游戏的 `Mods`。默认只看房主。等助手入场，关掉菜单和聊天框，点「显示分屏」或按 **Ctrl+F2** 切换。隐藏画面时助手仍在线。遇到需要当事人选择的对话，先恢复分屏。

## 支持范围

- 实测环境为 Windows、游戏 1.6.15、SMAPI 4.5.2、StardewMCP 0.8.0、Python 3.15 和自在法 0.10.0。验证范围是本机分屏，未测试互联网联机。节庆和小游戏用存档副本测试，部分场地和菜单提前开好。骷髅洞穴试过单人、三人和四人分屏。三个助手同时下矿时，可以单独停 P4，P2、P3 继续。
- **0.7.0 自主生活**在实验农场副本跑了 3 个加速游戏日。四人合计补种 1 格、浇水 3 格、采收 5 格。另一次采购中，预算 79 金时没买，改为 80 金后买了一包花椰菜种子并回田播种。还未测到成熟和献祭。
- **0.6.0 基础日程**的四人分屏在副本里从春 5 日运行到夏 4 日，夏 5 日自动停止。实验脚本加快时钟，模拟房主就寝和夏 3 日四席确认无选项提示。另一次基础日程实测连续跑了三个农场日。预置作物、控制时钟并模拟房主同意就寝，检查了雨天重排、缺水接力、无路可走、两只鸡的归属和 P4 接管。模型优先项使用模拟回复验证。
- 另一次四人出行测试中，P2 搭车进洞，第 3 层背包满后提前返程，晚上 10 点回床等房主。
- 三名助手同时查询背包时，P2 和 P4 共用一份 Codex 登录，P3 用 Gemini。首次查询时 Gemini 报错，重试后三席都查到了自己的背包。兼容 API 仅用本机模拟服务验证过。
- 启用模型后，游戏状态、聊天和任务可能发给所选服务。API 密钥用环境变量传入，`api_key_env` 只填变量名。
- 超时或结果不明时，先核对游戏里的变化，再决定是否重发。排查步骤见[收工、断线与停用](星露谷求助.md#收工断线与停用)。反馈问题时请提供版本、席位组合和复现步骤，隐去存档名、角色名和密钥。

## 从源码开发

[StardewBridge](StardewBridge/) 和 [Host View](HostView/) 是两个 SMAPI 模组。[stardew_plugin.py](stardew_plugin.py) 向自在法注册游戏命令。[farm_help.py](farm_help.py) 处理求助和转交，[farm_tasks.py](farm_tasks.py) 处理单次农活，[farm_panel.py](farm_panel.py) 是派单台入口。[farm_schedule.py](farm_schedule.py) 按田况分工，[farm_daily.py](farm_daily.py) 负责逐日执行，[farm_growing.py](farm_growing.py) 安排补水、播种和买种，[farm_autonomy.py](farm_autonomy.py) 核对共同目标和分工，[farm_story.py](farm_story.py) 汇总本轮记录，[farm_expedition.py](farm_expedition.py) 协调骷髅洞穴往返。

在 Windows 上准备 PowerShell 7（`pwsh`）、Python 3.15、`tkinter` 和可导入的 `jizaihou`。在仓库根目录运行离线测试，分发测试会在临时目录模拟安装。

```powershell
python -B -X utf8 -m unittest discover -s . -p "test_*.py"
```

构建整包需要本机游戏和 SMAPI 的程序集。Host View 还会读取游戏目录下的 `Mods\StardewMCP\StardewMCP.dll`。源码不带 DLL，请依次构建两个模组，再运行[打包脚本](package_release.py)。

```powershell
$game = Read-Host "已装 SMAPI 和 StardewMCP 的游戏目录"
pwsh -NoProfile -File .\StardewBridge\build.ps1 -Game $game
pwsh -NoProfile -File .\HostView\build.ps1 -Game $game
python -B -X utf8 package_release.py
```

使用默认 Steam 路径时，第一条编译命令可以简写为 `pwsh -NoProfile -File .\StardewBridge\build.ps1`。

打包脚本默认在 `dist\0.7.0` 生成 `jizaihou-stardew-0.7.0-Windows.zip` 和 `SHA256.txt`。试装时先解压这个 ZIP，再从解压目录运行 `install.ps1`。安装脚本要用的模组压缩包在整包内部。

<!-- license-std:start block="readme-license-zh" -->
## 许可证

- **许可协议**：[`PolyForm-Noncommercial-1.0.0`](LICENSE)（非商业源码可见许可；[官方原文](https://polyformproject.org/licenses/noncommercial/1.0.0)）。超出 Permitted Purpose 的使用须事先取得 [`zanex-dev`](https://github.com/zanex-dev) 书面授权。

**外部贡献**：欢迎通过 Issue 交流与反馈；在未事先签署允许 `zanex-dev` 进行商业双许可的书面贡献者授权协议前，本仓库暂不合并外部代码 PR，也不直接采纳通过 Issue、Discussion 或其他渠道提交的外部可版权代码/文档补丁（无书面协议时仅可基于事实性问题反馈独立实现）。
<!-- license-std:end -->
