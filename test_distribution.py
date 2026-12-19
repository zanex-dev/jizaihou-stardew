"""在一次性目录中模拟 0.7.0 打包和升级。测试程序集不含游戏代码。"""
import contextlib
import io
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

import package_release as release


def powershell(script, **variables):
    env = dict(os.environ)
    env.pop("STARDEW_TRIO_CONFIG", None)
    env.update({k: str(v) for k,v in variables.items()})
    return subprocess.run(["pwsh","-NoProfile","-NonInteractive","-Command",script],
                          env=env, capture_output=True,
                          creationflags=subprocess.CREATE_NO_WINDOW, timeout=30)


class Distribution(unittest.TestCase):
    def setUp(self):
        # Windows 的 TEMP 可能是 8.3 短路径，先统一到与 ZIP 条目相同的真实路径。
        tmp = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="trio 测试 "))).resolve()
        self.source = tmp / "src"
        self.source.mkdir()
        (self.source / "可选").mkdir()
        for name in (*release.CONTROLLERS, *release.EXTRAS):
            shutil.copyfile(release.ROOT / name, self.source / name)
        (self.source / "farm_seats.json").write_text("DO_NOT_SHIP", encoding="utf8")
        module = tmp / "fixture" / "StardewBridge"
        module.mkdir(parents=True)
        manifest = dict(UniqueID="ZanexDev.StardewBridge", Version="0.7.0", EntryDll="StardewBridge.dll")
        (module / "manifest.json").write_text(json.dumps(manifest), encoding="utf8")
        compiled = powershell("""
            $opts = [Microsoft.CodeAnalysis.CSharp.CSharpCompilationOptions]::new(
                [Microsoft.CodeAnalysis.OutputKind]::DynamicallyLinkedLibrary)
            $assembly = [Microsoft.CodeAnalysis.CSharp.CSharpCompilation]::Create('StardewBridge',
                [Microsoft.CodeAnalysis.SyntaxTree[]]@(), [Microsoft.CodeAnalysis.MetadataReference[]]@(), $opts)
            $buffer = [IO.MemoryStream]::new()
            if (!$assembly.Emit($buffer).Success) { throw 'empty assembly failed' }
            [IO.File]::WriteAllBytes($env:MODULE, $buffer.ToArray())
        """, MODULE=module/"StardewBridge.dll")
        self.assertEqual(compiled.returncode,0,compiled.stderr)
        host_view = self.source / "HostView"
        host_view.mkdir()
        shutil.copyfile(release.ROOT / "HostView/manifest.json", host_view / "manifest.json")
        (host_view / "HostView.dll").write_bytes(b"MZ-test-host")
        with (patch.multiple(release,ROOT=self.source,DIST=module.parent),
              patch.dict(os.environ,MY_KEY="DO_NOT_SHIP",STARDEW_TRIO_CONFIG=str(self.source/"farm_seats.json")),
              contextlib.redirect_stdout(io.StringIO())):
            release.build(tmp / "out")
        self.bundle = tmp / "out" / release.DOWNLOAD
        self.assertEqual(self.bundle.name, "jizaihou-stardew-0.7.0-Windows.zip")
        checksum = (self.bundle.parent / "SHA256.txt").read_text(encoding="utf8")
        self.assertEqual(checksum, sha256(self.bundle.read_bytes()).hexdigest() + "  " + self.bundle.name + "\n")
        self.install = tmp / release.TITLE
        with ZipFile(self.bundle) as package:
            for key in package.namelist():
                self.assertTrue((tmp / key).resolve().is_relative_to(self.install), key)
            package.extractall(tmp)
        self.game = tmp / "game"
        self.game.mkdir()
        for name in ("Stardew Valley.dll","StardewModdingAPI.dll"):
            (self.game / name).touch()
        self.config = self.game / "Mods" / "StardewBridge" / "config.json"

    def run_install(self, sync, expect_success=True, **env):
        result = powershell("""
            $ErrorActionPreference = 'Stop'
            function Get-EmptyGameProcess { param([string[]]$Name) }
            Set-Alias -Name Get-Process -Value Get-EmptyGameProcess
            & $env:SCRIPT -Game $env:GAME -SyncNames:($env:SYNC -eq 'True')
        """, SCRIPT=self.install/"install.ps1", GAME=self.game, SYNC=sync, **env)
        self.assertEqual(result.returncode==0,expect_success,result.stderr)
        self.assertFalse(list(self.game.glob(".StardewBridge-*")))
        if expect_success:
            self.assertEqual((self.config.parent/"LICENSE").read_bytes(), (self.source/"LICENSE").read_bytes())

    def test_bundle_and_sync_names(self):
        with ZipFile(self.bundle) as package:
            names={k.removeprefix(release.TITLE+"/") for k in package.namelist()}
            self.assertEqual(names,{*release.CONTROLLERS,"farm_seats.example.json","星露谷求助.md",
                                    "install.ps1","StardewBridge/dist/StardewBridge-0.7.0.zip",
                                    "先看这里.md", "INSTALL.md", "PLAYER_GUIDE.md", "MINING.md",
                                    "可选/双Codex与Gemini.json", "LICENSE", "可选/HostView-1.1.0.zip"})
            for guide in ("先看这里.md", "星露谷求助.md", "INSTALL.md", "PLAYER_GUIDE.md", "MINING.md"):
                self.assertEqual((self.install/guide).read_bytes(), (self.source/guide).read_bytes())
            license_bytes = (self.source/"LICENSE").read_bytes()
            self.assertEqual(package.read(release.TITLE+"/LICENSE"), license_bytes)
            for mod, path in (("StardewBridge", "StardewBridge/dist/"+release.MOD),
                              ("HostView", release.HOST_ADDON)):
                with self.subTest(mod=mod), ZipFile(io.BytesIO(package.read(release.TITLE+"/"+path))) as inner:
                    self.assertCountEqual(inner.namelist(), [f"{mod}/{mod}.dll", f"{mod}/manifest.json", f"{mod}/LICENSE"])
                    self.assertEqual(inner.read(f"{mod}/LICENSE"), license_bytes)
            self.assertIn("farm_seats.py",names)
            self.assertFalse(any(b"DO_NOT_SHIP" in package.read(k) for k in package.namelist()))
        controller=(self.install/"farm_crew.py").read_text(encoding="utf8")
        for key in ("SAVE","HOST"):
            self.assertIn(f'{key} = os.environ.get("STARDEW_TRIO_{key}", "")',controller)
        path=self.install/"farm_seats.json"
        example=self.install/"farm_seats.example.json"
        shutil.copyfile(example,path)
        self.run_install(True)
        self.assertEqual(json.loads(self.config.read_text("utf8")),dict(P1=-1,P2=0,P3=0,P4=0,
                         Names={"p2":"Codex","p3":"Gemini","p4":"P4"}))
        custom = self.source/"seats.json"
        seats = {"p4":dict(name="夏禾",backend="openai",model="offline",
                           base_url="http://127.0.0.1:11434/v1",api_key_env="MY_KEY")}
        custom.write_text(json.dumps(dict(seats=seats),ensure_ascii=False),encoding="utf8")
        old=dict(P1=1500,P2=20,P3=10,P4=500,Names={"p2":"old"},
                 ClubCoins={"p1":200,"p2":10}, StarTokens={"p4":5})
        self.config.write_text(json.dumps(old),encoding="utf8")
        self.run_install(True,STARDEW_TRIO_CONFIG=custom,MY_KEY="DO_NOT_SHIP")
        self.assertEqual(json.loads(self.config.read_text("utf8")),dict(old,Names={"p4":"夏禾"}))
        saved=self.game/"_versions"/"StardewBridge_v1"/"config.json"
        self.assertEqual(json.loads(saved.read_text("utf8")),old)

    def test_missing_bridge_license_preserves_previous_install(self):
        self.config.parent.mkdir(parents=True)
        self.config.write_bytes(b'{"P2":500}')
        bridge = self.install/"StardewBridge"/"dist"/release.MOD
        with ZipFile(bridge) as package:
            files = {k: package.read(k) for k in package.namelist() if k != "StardewBridge/LICENSE"}
        for extra in ({}, {"StardewBridge/unexpected.txt": b"wrong file"}):
            with self.subTest(extra=bool(extra)):
                bridge.write_bytes(release.archive(files | extra))
                self.run_install(False, expect_success=False)
                self.assertEqual(self.config.read_bytes(), b'{"P2":500}')
                self.assertFalse((self.game/"_versions").exists())

    def test_default_install_and_invalid_sync(self):
        malformed=self.source/"farm_seats.json"
        self.run_install(False,STARDEW_TRIO_CONFIG=malformed)
        self.assertFalse(self.config.exists())
        old=b'{"P1":-1, "P2":500, "P3":0, "ClubCoins":{"p2":30}, "StarTokens":{"p1":2}}'
        self.config.write_bytes(old)
        self.run_install(False,STARDEW_TRIO_CONFIG=malformed)
        self.assertEqual(self.config.read_bytes(),old)
        self.run_install(True,expect_success=False,STARDEW_TRIO_CONFIG=malformed)
        self.assertEqual(self.config.read_bytes(),old)
        self.assertFalse((self.game/"_versions"/"StardewBridge_v2").exists())


if __name__=="__main__":
    unittest.main()
