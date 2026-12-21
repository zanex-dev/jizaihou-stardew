# Jizaihou for Stardew Valley

**[简体中文](README_ZH.md)** · [Install](INSTALL.md) · [Player guide](PLAYER_GUIDE.md) · [Voice & TTS](HOST_VOICE.md#english) · [0.8.1 notes](docs/releases/0.8.1.md#english) · [Changelog](CHANGELOG.md)

**[Download for Windows · 0.8.1](https://github.com/zanex-dev/jizaihou-stardew/releases/download/v0.8.1/jizaihou-stardew-0.8.1-Windows.zip)** · [SHA-256](https://github.com/zanex-dev/jizaihou-stardew/releases/download/v0.8.1/SHA256.txt) · [First morning](#your-first-morning) · [Upgrade](docs/releases/0.8.1.md#upgrading)

**That’s you fishing in the top left.** While you wait for a bite, one farmhand waters the crops, another picks vegetables and a third clears branches.

This fan-made Windows mod lets you play alongside **one to three computer-controlled farmhands** on a single PC. They join through Stardew Valley’s local split-screen. Everyday farm work runs locally without a model account.

[![Four simultaneous views of one farm. The host fishes while three farmhands water, harvest and clear branches.](docs/moments/four-on-the-farm.jpg)](docs/moments/little-moments.mp4)

<p align="center">
  <a href="docs/moments/little-moments.mp4"><strong>▶ Little Moments on the Farm</strong></a> · 45s · Silent MP4
  <br>
  <em>Staged gameplay with scripted host input, simulated crop growth and journal dates. No model calls.</em>
</p>

## From the first watering to the last good night

<p align="center">
  <img width="32%" src="docs/moments/the-same-row.jpg" alt="A smile as two farmers meet in a row of crops">
  <img width="32%" src="docs/moments/rainy-afternoon.jpg" alt="Two fishing lines in a pond on a rainy afternoon">
  <img width="32%" src="docs/moments/good-night.jpg" alt="The host on the porch while three farmhands sleep in their cabins">
</p>

**Meet in the middle.** Start watering at one end of a row on a farmhand’s plot. They can take the other end. When you harvest together days later, the [farm journal](INSTALL.md#optional-host-view) can show both days on the same page. Keep the save loaded between watering and harvest so the game can track those crops.

**Bring a fishing buddy.** Press **F4** to invite an idle farmhand along. With [fishing together](PLAYER_GUIDE.md#water-together-and-take-a-walk) enabled, they can cast beside you. The next time it rains, they might invite you first.

**Stay out a little longer.** If you’re still awake when the last farmhand gets into bed, they can say good night. You decide when to turn in.

## Your first morning

You’ll need Stardew Valley for Windows, SMAPI, PowerShell 7 and Python 3.15 with tkinter. Follow [Windows setup](INSTALL.md#install-stardewbridge) to install [Jizaihou 0.10.0](https://github.com/zanex-dev/jizaihou/tree/v0.10.0). Use a copy of your save with a cabin and an existing character for each farmhand.

1. **Install the bridge.** Close the game and extract the [Windows ZIP](https://github.com/zanex-dev/jizaihou-stardew/releases/download/v0.8.1/jizaihou-stardew-0.8.1-Windows.zip). In `星露谷协作-0.8.1`, save [the example](farm_seats.example.json) as `farm_seats.json`. Keep just `p2` for the first day and check the character name and plot. Run this command in that folder and enter the path to the game with SMAPI installed.

   ```powershell
   pwsh -NoProfile -File .\install.ps1 -Game (Read-Host "Game directory") -SyncNames
   ```

2. **Bring in a farmhand.** Launch through SMAPI and load the copy as host. Run `jz_join` in the SMAPI console. For an available P2 character (可申请), type `jz_join p2 CHARACTER_ID` with the full number shown, including any minus sign. Switch back to the game within 15 seconds and wait for confirmation (已确认). [Joining and recovery](INSTALL.md#join-and-recover)
3. **Plan a day.** [Verify the save and host](INSTALL.md#verify-the-controller), then run `python -X utf8 farm_panel.py` in the same terminal. In **农活** (Farm work), select P2, one day and a seed budget of 0g. Under **协作** (Cooperation), enable **一起浇水和 F4 同行（本地）** to water together and take walks.
4. **Try a row.** Click **预览农活** (Preview), check the plot, then **确认农活** (Confirm). Switch back to the game within seven seconds. Water the end of a continuous row of dry crops on that plot. Your helper needs water, energy and a clear path.

**F6** calls a helper to the spot where you stood. **F7** stops further orders and returns control of the other screens to you. Completed actions still count, and monsters can still attack. [Shortcuts](PLAYER_GUIDE.md#host-shortcuts) · [Chinese button labels](PLAYER_GUIDE.md#reading-the-chinese-labels) · [Troubleshooting](PLAYER_GUIDE.md#troubleshooting-and-shutdown)

## Choose what to install

| What you want | What you need |
| --- | --- |
| Host shortcuts | Stardew Valley for Windows, SMAPI and **StardewBridge 0.8.1**. No StardewMCP or separate control server. |
| Scheduled farm work and the task panel | Add Python 3.15 with tkinter and [Jizaihou](https://github.com/zanex-dev/jizaihou). The panel is in Chinese. |
| A full screen for the host | Add **[Host View 1.2.0](INSTALL.md#optional-host-view)**. Toggle split-screen with **Ctrl+F2**, check on the crew with **Ctrl+F3** and open the journal with **Ctrl+J**. |
| [Local voice lines](PLAYER_GUIDE.md#optional-host-voice) | The Windows ZIP includes 36 lines in Chinese, English and Japanese. Press **V + 5** to say good night. [Replace a line or make your own](HOST_VOICE.md#english). Playback works offline. |
| [Model conversations and decisions](PLAYER_GUIDE.md#farmhands-and-models) | Opt in per helper with a supported CLI or a Chat Completions endpoint. The provider may receive game state, chat and tasks, and may charge for requests. |

You can also [plan for Community Center bundles](PLAYER_GUIDE.md#autonomous-schedules-and-shared-goals), [send a helper to Skull Cavern](PLAYER_GUIDE.md#skull-cavern-round-trip) or [play festival games](PLAYER_GUIDE.md#festivals-and-minigames). Spending starts at zero. [Check the limits](PLAYER_GUIDE.md#spending-limits) before authorizing purchases.

## Build and test

[StardewBridge](StardewBridge/) checks who owns each screen and runs actions. The [controller](farm_gateway.py) reads local JRP snapshots on `127.0.0.1:8771` and submits jobs separately for each farmhand. The [ledger](farm_ledger.py) records outcomes so an uncertain action won’t be repeated automatically.

- [Build both mods and package for Windows](INSTALL.md#build-from-source) with PowerShell 7. Building leaves the game installation alone.
- Run `python -B -X utf8 -m unittest discover -s . -p "test_*.py"` from the repository root with Jizaihou available. The installer tests use temporary folders.
- [Test coverage](PLAYER_GUIDE.md#verification-scope) is for local split-screen. Internet multiplayer is untested. For [bug reports](https://github.com/zanex-dev/jizaihou-stardew/issues), include your build, player count and steps to reproduce. Omit save names, IDs and credentials.

[![Windows CI](https://github.com/zanex-dev/jizaihou-stardew/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/zanex-dev/jizaihou-stardew/actions/workflows/ci.yml)

<!-- license-std:start block="readme-license-en" -->
## License

- **License**: [`PolyForm-Noncommercial-1.0.0`](LICENSE) (Noncommercial Source-Available; [official text](https://polyformproject.org/licenses/noncommercial/1.0.0)). Uses outside its Permitted Purpose require prior written authorization from [`zanex-dev`](https://github.com/zanex-dev).

**External Contributions**: Feedback and bug reports via Issues are welcome. Without a prior written contributor license agreement granting `zanex-dev` commercial dual-licensing rights, external code pull requests are not merged and external copyrightable patches or contributions submitted via Issues, Discussions, or other channels are not incorporated (factual feedback may be independently re-implemented).
<!-- license-std:end -->
