"""用已构建的模组生成 Windows 整包和校验文件，不读取实测目录或本地运行文件。"""
import argparse
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
import tempfile
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED


ROOT = Path(__file__).resolve().parent
DIST = ROOT / "StardewBridge" / "dist"
VERSION = "0.8.1"
MOD = f"StardewBridge-{VERSION}.zip"
HOST_VERSION = "1.2.0"
HOST_ADDON = f"可选/HostView-{HOST_VERSION}.zip"
EXTRAS = ("先看这里.md", "星露谷求助.md", "INSTALL.md", "PLAYER_GUIDE.md", "MINING.md", "HOST_VOICE.md",
          "install.ps1", "farm_seats.example.json", "可选/双Codex与Gemini.json", "LICENSE")
TITLE = f"星露谷协作-{VERSION}"
# GitHub 会从附件文件名中去掉中文，校验清单需要使用实际下载名。包内目录保留中文。
DOWNLOAD = f"jizaihou-stardew-{VERSION}-Windows.zip"
CONTROLLERS = (
    "farm_actions.py", "farm_arrival.py", "farm_crew.py", "farm_daily.py", "farm_expedition.py", "farm_growing.py",
    "farm_gateway.py", "farm_receipts.py", "farm_life.py", "farm_goals.py", "farm_autonomy.py", "farm_story.py",
    "farm_outfit.py", "farm_outing.py", "farm_schedule.py", "farm_help.py", "farm_ledger.py",
    "farm_follow.py", "farm_together.py", "farm_memories.py", "farm_advice.py", "farm_journal.py",
    "farm_events.py", "farm_reunion.py",
    "farm_models.py", "farm_night.py", "farm_panel.py", "farm_permissions.py",
    "farm_pot_order.py", "farm_seats.py", "farm_supplies.py", "farm_tasks.py", "stardew_plugin.py",
)


def controller(name):
    data = (ROOT / name).read_bytes()
    if name == "farm_crew.py":
        text = data.decode("utf-8-sig")
        for key in ("SAVE", "HOST"):
            prefix = f'{key} = os.environ.get("STARDEW_TRIO_{key}", '
            pattern = rf'(?m)^{re.escape(prefix)}"[^"\r\n]*"\)(?=\r?$)'
            text, count = re.subn(pattern, prefix + '"")', text)
            if count != 1:
                raise ValueError(f"{name} 中的 {key} 配置已变化，请检查分发默认值")
        data = text.encode("utf8")
    compile(data, name, "exec")
    return data


def archive(files):
    buffer = BytesIO()
    with ZipFile(buffer, "w") as package:
        for name, data in sorted(files.items()):
            entry = ZipInfo(name)  # 固定时间戳，避免构建时间改变压缩包内容。
            entry.create_system = 0
            entry.external_attr = 0x20
            package.writestr(entry, data, compress_type=ZIP_DEFLATED, compresslevel=9)
    with ZipFile(buffer) as package:
        if package.namelist() != sorted(files) or any(package.read(k) != v for k, v in files.items()):
            raise ValueError("压缩包内容校验失败")
    return buffer.getvalue()


def mod_archive(folder, name, unique_id, version, license_bytes):
    files = {f"{name}/{item}": (folder / item).read_bytes() for item in ("manifest.json", f"{name}.dll")}
    files[f"{name}/LICENSE"] = license_bytes
    info = json.loads(files[f"{name}/manifest.json"].decode("utf-8-sig"))
    if (info.get("Version") != version or info.get("UniqueID") != unique_id
            or info.get("EntryDll") != f"{name}.dll" or not files[f"{name}/{name}.dll"].startswith(b"MZ")):
        raise ValueError(f"请先构建对应版本的 {name} {version}")
    return archive(files)


def host_voices(source):
    # 只取发行清单中逐条核过的成品。绝不遍历音频目录，也不读取本机的语音设置。
    files = {}
    for language in ("zh-CN", "en-US", "ja-JP"):
        pack = json.loads((ROOT / "voices" / f"{language}.json").read_text(encoding="utf8"))
        clips = pack["clips"]
        if pack["language"] != language or len(clips) != 12 or len({c["scene"] for c in clips}) != 12:
            raise ValueError(f"{language} 需要对应 12 个房主语音场景")
        for clip in clips:
            name = clip["wav"]
            if not re.fullmatch(r"wav/[a-z0-9_]+\.wav", name):
                raise ValueError(f"无效的语音文件名 {name}")
            data = (source / language / name).read_bytes()
            if not 0 < len(data) <= 524288 or sha256(data).hexdigest() != clip.pop("sha256"):
                raise ValueError(f"{language}/{name} 与发行清单不符")
            files[f"Host/{language}/{name}"] = data
        files[f"Host/{language}/voice_pack.json"] = (json.dumps(pack, ensure_ascii=False, indent=2) + "\n").encode("utf8")
    return files


def build(output, voices):
    files = {name: controller(name) for name in CONTROLLERS}
    files.update({name: (ROOT / name).read_bytes() for name in EXTRAS})
    if voices is not None:
        files.update(host_voices(voices))
    files[f"StardewBridge/dist/{MOD}"] = mod_archive(
        DIST / "StardewBridge", "StardewBridge", "ZanexDev.StardewBridge", VERSION, files["LICENSE"])
    files[HOST_ADDON] = mod_archive(
        ROOT / "HostView", "HostView", "StardewTrio.HostView", HOST_VERSION, files["LICENSE"])
    bundle = archive({f"{TITLE}/{name}": data for name, data in files.items()})
    checksum = f"{sha256(bundle).hexdigest()}  {DOWNLOAD}\n"
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output) as tmp:
        for name, data in ((DOWNLOAD, bundle), ("SHA256.txt", checksum.encode("utf8"))):
            staged = Path(tmp) / name
            staged.write_bytes(data)
            staged.replace(output / name)
    print(output / DOWNLOAD, checksum.strip())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="打包并逐项校验星露谷协作日常版，输出 SHA-256")
    parser.add_argument("--output", type=Path, default=ROOT / "dist" / VERSION, help="默认输出到 dist 下的版本目录")
    audio = parser.add_mutually_exclusive_group(required=True)
    audio.add_argument("--voices", type=Path, help="官方 Windows 整包解压后的 Host 目录，只收录清单匹配的成品")
    audio.add_argument("--no-voices", action="store_true", help="本地从源码构建，不带预制房主语音")
    args = parser.parse_args()
    build(args.output, args.voices)
