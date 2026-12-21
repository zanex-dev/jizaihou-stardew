# 房主语音与 TTS 推荐 · Host voice and TTS recommendations

[简体中文](#简体中文) · [English](#english)

## 简体中文

**先试一句。** 用 Windows 整包的 `install.ps1` 安装，进存档后在房主画面按 **V + 5**。中文会说「诺瓦，晚安。明天见。」这句只播放声音，不会派单，也不会结束这一天。

**声音从哪来？** 作者 zanex-dev 用自己的录音作参考，在 Google Colab 上用 [OpenMOSS-Team 的 MOSS-TTS v1.5（8B）](https://huggingface.co/OpenMOSS-Team/MOSS-TTS-v1.5) 提前合成了中文、英文、日文各 12 句。整包附上 36 条成品 WAV 和台词清单。原始参考录音、模型和合成服务都不在包里。播放只读本地文件，无需 TTS 账号、密钥或联网。

### 听哪一句

默认跟随游戏语言，中文和日文分别用对应语音，其他语言用英文。按住 **V**，用 **L** 切换语种，**M** 静音或恢复，**↑ / ↓** 调音量。初始音量为游戏音效的 65%。设置保存在 `Mods/StardewBridge/Host/settings.json`。

| 按住 V 再按 | 中文台词 | 场景名 |
| --- | --- | --- |
| 1 | 我浇这头，那头交给你啦。 | `share_watering` |
| 2 | 我去买点东西，马上回来。 | `shop_wait` |
| 3 | 路通啦，快过来吧。 | `path_cleared` |
| 4 | 今天辛苦啦，收工吧。 | `wrap_up` |
| 5 | 诺瓦，晚安。明天见。 | `good_night` |

另外七句随同行、钓鱼、求助、蟹笼、鱼饵箱和撤销操作播放。[玩家手册](星露谷求助.md#可选的房主语音)列出了触发条件。正在说话时或距上次开始不足 1.25 秒时，新台词会跳过。

### 换成自己的晚安

「诺瓦」是成品里说出的名字。改农场工名字不会改变音频。想叫自己同伴的名字，只需换一个文件。

1. 退出游戏。把 `Mods/StardewBridge/Host/zh-CN` 备份到 `Mods` 外面。英文和日文分别选 `en-US` 和 `ja-JP`。
2. 录下或提前合成一句晚安，导出为 **24 kHz、单声道、16 位 PCM WAV**，每条最多 512 KiB。用它替换对应语言目录里的 `wav/good_night_01.wav`。
3. 重新进存档，确认语言后按 **V + 5** 试听。想恢复原声，从解压整包的 `Host` 目录复制回同名文件即可。

要另起文件名，把文件放在该语言的 `wav` 子目录，修改 `voice_pack.json` 中已有的 `good_night` 条目。只改 `text` 不会合成新声音。下面是一份只保留晚安的独立清单，其他台词要保留就只改原清单中的那一条。

```json
{
  "language": "zh-CN",
  "clips": [
    { "scene": "good_night", "wav": "wav/night.wav" }
  ]
}
```

每种语言的清单最多 64 KiB、64 条，`language` 必须与文件夹名一致。同一场景有多条时依次轮换。升级时安装器保留本地设置和已有语言的语音包，只补缺少的语种。

### 选哪个 TTS

- 想沿用本包的制作方式，推荐 [MOSS-TTS v1.5](https://huggingface.co/OpenMOSS-Team/MOSS-TTS-v1.5)。可以在游戏外用本人或获准使用的声音作参考，逐句生成、试听后再导出。
- 想用现成音色，推荐 [Azure Speech](https://learn.microsoft.com/en-us/azure/ai-services/speech-service/rest-text-to-speech)。导出格式可选 `riff-24khz-16bit-mono-pcm`。账号和密钥只在外部制作工具中使用。

这两项都只是制作工具推荐。直接用麦克风录一段 WAV 也可以。

## English

**Try a line.** Run `install.ps1` from the Windows bundle, load your farm and press **V + 5** on the host screen. In English you’ll hear “Good night, Nova! See you tomorrow.” It won’t assign a job or end the day.

**Whose voice is it?** The author, zanex-dev, used a recording of their own voice as a reference for [MOSS-TTS v1.5 (8B) by OpenMOSS-Team](https://huggingface.co/OpenMOSS-Team/MOSS-TTS-v1.5) on Google Colab. All 36 lines were synthesized ahead of time, 12 each in Chinese, English and Japanese. The bundle includes finished WAVs and their scripts. The reference recordings and speech model stay separate. Playback is local and needs no TTS account, API key or connection.

### Pick a line

The default follows the game language, using Chinese for Chinese, Japanese for Japanese and English otherwise. Hold **V** and press **L** to cycle languages, **M** to mute or unmute, or **↑ / ↓** to adjust volume. Voice starts at 65% of the game’s effects volume. Preferences live in `Mods/StardewBridge/Host/settings.json`.

| Hold V and press | English line | Scene |
| --- | --- | --- |
| 1 | I’ll water this end. You take the other. | `share_watering` |
| 2 | I’ll be right back. Just grabbing a few things. | `shop_wait` |
| 3 | All clear! You can get through now. | `path_cleared` |
| 4 | Thanks, everyone. Let's call it a day. | `wrap_up` |
| 5 | Good night, Nova! See you tomorrow. | `good_night` |

Seven more lines accompany following, fishing, calls for help, crab pots, the bait chest and cancellations. See the [player guide](PLAYER_GUIDE.md#optional-host-voice) for triggers. A line skips if another is still playing or started less than 1.25 seconds ago.

### Say good night in your own voice

“Nova” is part of the audio. Renaming a farmhand won’t change it. To use your companion’s name, replace one file.

1. Exit the game. Back up `Mods/StardewBridge/Host/en-US` outside `Mods`. Use `zh-CN` for Chinese or `ja-JP` for Japanese.
2. Record or synthesize your line ahead of time. Export **24 kHz mono 16-bit PCM WAV**, at most 512 KiB per clip. Replace `wav/good_night_01.wav` in that language folder.
3. Load your farm, check the language and press **V + 5**. Restore the original from the matching path under `Host` in the extracted Windows bundle.

To use a different filename, save it in the language’s `wav` subfolder and update the existing `good_night` entry in `voice_pack.json`. Changing `text` alone has no effect on playback. This minimal example plays only the good-night line. Edit just that entry to keep the rest.

```json
{
  "language": "en-US",
  "clips": [
    { "scene": "good_night", "wav": "wav/night.wav" }
  ]
}
```

Match `language` to the folder name. Each manifest can hold up to 64 clips in 64 KiB. Multiple clips for one scene rotate in order. Upgrades keep your settings and existing language packs, adding only missing languages.

### Which TTS to use

- To follow the author’s process, try [MOSS-TTS v1.5](https://huggingface.co/OpenMOSS-Team/MOSS-TTS-v1.5) outside the game. Use your own voice or one you have permission to use, then preview each line before exporting.
- For a stock voice, try [Azure Speech](https://learn.microsoft.com/en-us/azure/ai-services/speech-service/rest-text-to-speech) with `riff-24khz-16bit-mono-pcm` output. Keep any credentials in your external production tool.

Both are optional recommendations. A WAV recorded with a microphone works too.
