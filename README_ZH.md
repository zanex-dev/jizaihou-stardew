# 星露谷协作

**[English](README.md)** · [安装指南](先看这里.md) · [玩家手册](星露谷求助.md) · [语音与 TTS](HOST_VOICE.md#简体中文) · [0.8.1 说明](docs/releases/0.8.1.md#简体中文) · [更新日志](CHANGELOG.md)

**[下载 Windows 整包 · 0.8.1](https://github.com/zanex-dev/jizaihou-stardew/releases/download/v0.8.1/jizaihou-stardew-0.8.1-Windows.zip)** · [SHA-256](https://github.com/zanex-dev/jizaihou-stardew/releases/download/v0.8.1/SHA256.txt) · [第一次玩](#第一个早晨) · [从旧版升级](docs/releases/0.8.1.md#升级)

**左上角钓鱼的那个是你。** 你还在等鱼咬钩，右上角的队友已经浇上了水，左下角在收菜，右下角在清树枝。

这是一个《星露谷物语》玩家自制模组。你当房主，**一到三名电脑队友**通过游戏自带的本地分屏加入农场。一台 Windows 电脑就能玩，日常农活在本机安排，无需模型账号。

[![同一座农场的四个同步视角。房主在池边钓鱼，三名队友分别浇水、收菜和清树枝。](docs/moments/four-on-the-farm.jpg)](docs/moments/little-moments.mp4)

<p align="center">
  <a href="docs/moments/little-moments.mp4"><strong>▶ 农场里的小事</strong></a> · 45 秒 · 无声 MP4
  <br>
  <em>实机演示，场景预设，房主按键由脚本模拟。作物生长和日记日期经过调整，拍摄时未调用模型。</em>
</p>

## 从浇第一格地，到说最后一声晚安

<p align="center">
  <img width="32%" src="docs/moments/the-same-row.jpg" alt="两人在一垄庄稼中间碰头，队友头上冒出了笑脸">
  <img width="32%" src="docs/moments/rainy-afternoon.jpg" alt="雨天的池塘边，两个人并肩垂钓">
  <img width="32%" src="docs/moments/good-night.jpg" alt="三名队友各自回屋睡下，房主还站在门廊上">
</p>

**你浇这头，我浇那头。** 在队友的责任田里，从一垄庄稼的尽头开始浇水，队友会试着从另一头浇过来。中途不重新读档，等你们一起收了这垄菜，翻开[农场日记](先看这里.md#只看房主)，还能看到当初一起浇水的那天。

**又下雨了，去钓鱼吗？** 按 **F4** 邀一位空闲队友同行。开了[同行跟钓](星露谷求助.md#一起浇水和同行)，你的浮漂落水后，身边的队友也能下一竿。下次碰上下雨，说不定先来约你的是他。

**你在门廊上多站了一会儿。** 最后一个钻进被窝的队友，发现你还醒着，会跟你道声晚安。什么时候结束这一天，仍由你决定。

## 第一个早晨

准备好 Windows 版游戏、SMAPI、PowerShell 7 和带 tkinter 的 Python 3.15。按[安装指南](先看这里.md#安装)装好[自在法 0.10.0](https://github.com/zanex-dev/jizaihou/tree/v0.10.0)。备份存档，用副本试玩。每位助手都需要一间小屋和一个已建好的角色。

1. **安装桥接。** 退出游戏，解压[整包](https://github.com/zanex-dev/jizaihou-stardew/releases/download/v0.8.1/jizaihou-stardew-0.8.1-Windows.zip)。在 `星露谷协作-0.8.1` 里把[席位示例](farm_seats.example.json)另存为 `farm_seats.json`，第一天只保留 `p2`，填好角色名和责任田。在这个目录运行下面的命令，输入装有 SMAPI 的游戏目录。

   ```powershell
   pwsh -NoProfile -File .\install.ps1 -Game (Read-Host "游戏目录") -SyncNames
   ```

2. **叫队友进来。** 用 SMAPI 启动，以房主身份读档。在 SMAPI 控制台运行 `jz_join`。找到 P2 对应的「可申请」角色，输入 `jz_join p2 角色ID`，把末尾换成刚看到的完整数字，负号也要保留。15 秒内切回游戏，等到「已确认」。[已有副屏或入场失败](先看这里.md#入场和恢复)
3. **约好一起浇水。** [核对存档和房主](先看这里.md#核对控制器)后，在同一终端运行 `python -X utf8 farm_panel.py`。在「农活」选 P2，填 1 天，买种预算留 0 金。展开「协作」，勾选「一起浇水和 F4 同行（本地）」。
4. **挑一垄试试。** 点「预览农活」核对地块，点「确认农活」后在 7 秒内切回游戏。找队友地里一排连着的干作物，从尽头浇第一格。记得给队友留条路，也看看他的水壶和体力够不够。

**F6** 把队友叫到你发出求助的地方。**F7** 停止派单，把副屏交回手动控制。已完成的动作不会回滚，矿里的怪物也不会停手。[房主按键](星露谷求助.md#房主按键) · [派单台](星露谷求助.md#派单台怎么用) · [中断后继续](星露谷求助.md#中断后继续日程)

## 按玩法选装

| 想怎么玩 | 需要什么 |
| --- | --- |
| 只用房主按键 | Windows 版《星露谷物语》、SMAPI 和 **StardewBridge 0.8.1**。无需 StardewMCP 或独立控制服务。 |
| 给队友安排农活 | 再装带 tkinter 的 Python 3.15 和[自在法](https://github.com/zanex-dev/jizaihou)，用中文派单台预览和确认。 |
| 自己用整块屏幕 | 加装 **[Host View 1.2.0](先看这里.md#只看房主)**。**Ctrl+F2** 切换分屏，**Ctrl+F3** 看队友近况，**Ctrl+J** 翻日记。 |
| [播放房主语音](星露谷求助.md#可选的房主语音) | 整包附中、英、日三语共 36 句。按 **V + 5** 道晚安，可以[换成自己的声音](HOST_VOICE.md#简体中文)。播放无需联网。 |
| [让模型聊天或参与决策](星露谷求助.md#选助手和模型) | 按席位配置 CLI 或兼容 Chat Completions 的接口。游戏状态、聊天和任务可能发给所选服务，也可能产生费用。 |

还可以一起[为社区中心备料](星露谷求助.md#自主生活与长期协作)、[去骷髅洞穴](星露谷求助.md#骷髅洞穴往返)或[参加节庆小游戏](星露谷求助.md#节庆和小游戏)。助手的消费额度默认是零，买东西前先看[金币上限](星露谷求助.md#金币单笔上限)。

## 从源码开发

[StardewBridge](StardewBridge/) 核对角色和副屏，执行游戏动作。[控制器](farm_gateway.py)通过本机 `127.0.0.1:8771` 读取 JRP 快照，另按席位投递任务。[日程账本](farm_ledger.py)记录结果，尚未核实的动作不会自动重发。

- 用 PowerShell 7 [编译两个模组并打包](先看这里.md#从源码构建)。构建不会改动已安装的游戏。
- 在能导入自在法的环境里，从仓库根目录运行 `python -B -X utf8 -m unittest discover -s . -p "test_*.py"`。安装测试使用临时目录。
- [实测范围](星露谷求助.md#验证范围)是本机分屏，尚未验证互联网联机。[反馈问题](https://github.com/zanex-dev/jizaihou-stardew/issues)时，请写明构建来源、席位组合和复现步骤，隐去存档名、角色 ID 和凭据。

[![Windows CI](https://github.com/zanex-dev/jizaihou-stardew/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/zanex-dev/jizaihou-stardew/actions/workflows/ci.yml)

<!-- license-std:start block="readme-license-zh" -->
## 许可证

- **许可协议**：[`PolyForm-Noncommercial-1.0.0`](LICENSE)（非商业源码可见许可；[官方原文](https://polyformproject.org/licenses/noncommercial/1.0.0)）。超出 Permitted Purpose 的使用须事先取得 [`zanex-dev`](https://github.com/zanex-dev) 书面授权。

**外部贡献**：欢迎通过 Issue 交流与反馈；在未事先签署允许 `zanex-dev` 进行商业双许可的书面贡献者授权协议前，本仓库暂不合并外部代码 PR，也不直接采纳通过 Issue、Discussion 或其他渠道提交的外部可版权代码/文档补丁（无书面协议时仅可基于事实性问题反馈独立实现）。
<!-- license-std:end -->
