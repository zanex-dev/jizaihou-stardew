# 星露谷协作

[English](README.md) · [自在法主仓](https://github.com/zanex-dev/jizaihou)

星露谷协作（`jizaihou-stardew`）是自在法的配套插件，独立维护。在一台 Windows 电脑上，你可以当《星露谷物语》的房主（P1），和 1～3 名 AI 农场工一起玩。你能点名让队友收蟹笼，也能给他们划好田地，安排他们接力浇水、收菜。

**[下载 Windows 整包](https://github.com/zanex-dev/jizaihou-stardew/releases/download/v0.5.0/jizaihou-stardew-0.5.0-Windows.zip)** · [校验文件](https://github.com/zanex-dev/jizaihou-stardew/releases/download/v0.5.0/SHA256.txt) · [v0.5.0 发布页](https://github.com/zanex-dev/jizaihou-stardew/releases/tag/v0.5.0)

发布页显示的 `星露谷协作-0.5.0-Windows.zip` 下载后文件名为 `jizaihou-stardew-0.5.0-Windows.zip`。玩家只需这个整包，GitHub 自动生成的源码包中没有编译好的模组。

派单台新增[节庆和游戏](星露谷求助.md#节庆和小游戏)两页。可以邀请队友共舞、合用展台、参加冰钓，也能玩街机、投飞镖、抓娃娃。得分和奖励由游戏结算。齐币与星星币默认都不能通过派单台下注。

[安装指南](先看这里.md) · [按键和操作手册](星露谷求助.md) · [0.5.0 发布说明](docs/releases/0.5.0.md) · [更新日志](CHANGELOG.md)

整包也附有[英文安装指南](INSTALL.md)和[英文操作手册](PLAYER_GUIDE.md)。派单台和模组提示仍显示中文，英文手册列出了常用按钮的中英对照。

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

社区模组 **StardewMCP** 提供本地分屏，让农场工能各自寻路、查背包、干农活。本项目的 **StardewBridge** 在游戏里处理房主按键、菜单和操作结果。Python 控制器通过**自在法**读取游戏状态、分派委托、传递队友的答复。[安装指南](先看这里.md#安装)里有 StardewMCP 和自在法的项目链接。

| 玩法 | 需要准备的内容 |
| --- | --- |
| 房主自己放笼、收渔获、指定鱼饵箱 | Windows 版游戏、SMAPI 和整包里的 StardewBridge |
| 在游戏外查看工单、确认建筑或工坊操作 | 再装 Python 3.15 和自在法，派单台还需要 `tkinter` |
| 用单次命令让队友浇水、收菜、存取物品或集合 | 在控制器环境里加装 StardewMCP，启用本地分屏。这些命令不用模型 |
| 用按键叫 AI 队友过来或托管蟹笼 | 在本地分屏的基础上，为助手配置已登录的 CLI 或兼容 Chat Completions 的服务 |
| 隐藏助手画面 | 需要 StardewMCP 和整包里可选的 Host View 1.1.0 |

## 快速上手

### 先试房主按键

1. 先备份存档，用副本试跑。升级前按 **Ctrl+C** 停止旧监听，保存并退出游戏。确保游戏已装好 SMAPI。
2. 完整解压 Windows 整包，在含 `install.ps1` 的目录打开 PowerShell。默认 Steam 路径运行 `.\install.ps1`，其他位置用 `.\install.ps1 -Game (Read-Host "游戏目录")`。脚本只安装 StardewBridge。要改角色名或加 P4，可以先按下节配好名单，安装时加 `-SyncNames`。
3. 用 SMAPI 启动并进入农场。**先选箱再派单，指定、更换或解除鱼饵箱都会清空委托。** 站到普通木箱或石箱旁，指着箱子按 **F9**，看到「已指定鱼饵箱，给房主留 2 份」就装好了。指着同一个箱子再按一次可解除授权。

房主在工具栏选中蟹笼，指向相邻的水面按 **Alt+F5** 放笼。自己放的笼用 **Shift+F7** 收取、补饵。完整操作见[房主按键](星露谷求助.md#房主按键)。

### 带队友进农场

1. 按[安装指南](先看这里.md#安装)准备 Python、自在法和 StardewMCP。保持 `SplitScreen = true`，给每名农场工准备一间小屋，启用对应席位。游戏和脚本用同一 Windows 账户运行。
2. 默认 P2 叫 `Codex`，用 Codex CLI，P3 叫 `Gemini`，用 `agy`。只带一人、增加 P4 或换模型时，把[席位示例](farm_seats.example.json)或[双 Codex 与 Gemini 示例](可选/双Codex与Gemini.json)复制到 `install.ps1` 旁，改名为 `farm_seats.json`。只留要用的席位，按[配置说明](星露谷求助.md#选助手和模型)填写游戏角色名和可用模型。角色名要各不相同，模型可以共用。
3. 增加 P4 或改角色名时，退出游戏后运行 `.\install.ps1 -SyncNames`。非默认路径同样加 `-Game` 参数。脚本会在安装模组时同步名单，不会创建角色或分屏。
4. 进入农场，在整包目录运行下面两条查询。用 `host` 输出里的 `save` 和 `pots.player` 填写存档文件夹名和房主角色名，保留存档名末尾的数字。用 `farm` 核对已入场的助手。

```powershell
python -X utf8 farm_help.py host
python -X utf8 farm_help.py farm
$env:STARDEW_TRIO_SAVE = Read-Host "存档文件夹名"
$env:STARDEW_TRIO_HOST = Read-Host "房主角色名"
```

在同一窗口运行 `python -X utf8 farm_help.py assist`。只想让队友答话，可以把 `assist` 换成 `listen`。等至少一名助手就绪、游戏解除暂停且终端显示「求助模式已启动」后，再发第一单。

- **F6 会清空旧委托，包括每日巡收。** 想叫人过来，在农场空地按 **F6**，给接单的队友让出位置。`assist` 模式下，接单的队友会尝试走到你按键时所在的格子。
- 想请人收蟹笼，站在岸边，指向相邻的笼按 **F5**。助手只照料自己的笼或无主笼。给 **F5** 或 **F6** 加 **Shift** 点名 P2，加 **Ctrl** 点名 P3，加 **Shift+Alt** 点名 P4。
- **F7** 撤销全部委托，同时停止所有席位的小游戏输入。已交给游戏的动作可能继续。按 **Ctrl+C** 停止监听，等进程退出后再运行[单次农活命令](星露谷求助.md#在-powershell-里操作)。

只用派单台时，运行上面的 `host` 查询并设置两个环境变量，再运行 `python -X utf8 farm_panel.py`。另开窗口时需要在新窗口重新设置这两个变量。用法见[派单台](星露谷求助.md#派单台怎么用)。

### 只看房主

退出游戏，把整包内 `可选\HostView-1.1.0.zip` 里的 `HostView` 文件夹解压到游戏的 `Mods`。默认只看房主。等助手入场，关掉菜单和聊天框，点「显示分屏」或按 **Ctrl+F2** 切换。隐藏画面时助手仍在线。遇到需要当事人选择的对话，先恢复分屏。

## 支持范围

- 实测环境为 Windows、游戏 1.6.15、SMAPI 4.5.2、StardewMCP 0.8.0、Python 3.15 和自在法 0.10.0。验证范围是本机分屏，未测试互联网联机。节庆和小游戏用存档副本测试，部分场地和菜单提前开好。
- 三席实测中，P2 和 P4 共用一份 Codex 登录，P3 用 Gemini。首次查询时 Gemini 报错，重试后三席都查到了自己的背包。兼容 API 仅用本机模拟服务验证过。
- 启用模型后，游戏状态、聊天和任务可能发给所选服务。API 密钥用环境变量传入，`api_key_env` 只填变量名。
- 超时或结果不明时，先核对游戏里的变化，再决定是否重发。排查步骤见[收工、断线与停用](星露谷求助.md#收工断线与停用)。反馈问题时请提供版本、席位组合和复现步骤，隐去存档名、角色名和密钥。

## 从源码开发

[StardewBridge](StardewBridge/) 和 [Host View](HostView/) 是两个 SMAPI 模组。[stardew_plugin.py](stardew_plugin.py) 向自在法注册游戏命令。[farm_help.py](farm_help.py) 处理求助和转交，[farm_tasks.py](farm_tasks.py) 处理单次农活，[farm_panel.py](farm_panel.py) 是派单台入口。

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

打包脚本默认在 `dist\0.5.0` 生成 `jizaihou-stardew-0.5.0-Windows.zip` 和 `SHA256.txt`。试装时先解压这个 ZIP，再从解压目录运行 `install.ps1`。安装脚本要用的模组压缩包在整包内部。

<!-- license-std:start block="readme-license-zh" -->
## 许可证

- **许可协议**：[`PolyForm-Noncommercial-1.0.0`](LICENSE)（非商业源码可见许可；[官方原文](https://polyformproject.org/licenses/noncommercial/1.0.0)）。超出 Permitted Purpose 的使用须事先取得 [`zanex-dev`](https://github.com/zanex-dev) 书面授权。

**外部贡献**：欢迎通过 Issue 交流与反馈；在未事先签署允许 `zanex-dev` 进行商业双许可的书面贡献者授权协议前，本仓库暂不合并外部代码 PR，也不直接采纳通过 Issue、Discussion 或其他渠道提交的外部可版权代码/文档补丁（无书面协议时仅可基于事实性问题反馈独立实现）。
<!-- license-std:end -->
