param(
    [string]$Game = "${env:ProgramFiles(x86)}\Steam\steamapps\common\Stardew Valley",
    [switch]$SyncNames
)
$ErrorActionPreference = 'Stop'
$root = (Get-Item -LiteralPath $Game -ErrorAction Stop).FullName
$mods = Join-Path $root 'Mods'
$target = Join-Path $mods 'StardewBridge'
$versions = Join-Path $root '_versions'
$bridgeVersion = '0.8.1'
$package = Join-Path $PSScriptRoot "StardewBridge\dist\StardewBridge-$bridgeVersion.zip"

function Assert-StardewStopped {
    foreach ($app in Get-Process -Name 'Stardew Valley','StardewModdingAPI' -ErrorAction SilentlyContinue) {
        if (!$app.Path -or [IO.Path]::GetDirectoryName($app.Path) -eq $root) {
            throw '请先保存并退出星露谷和 SMAPI，再安装模组。'
        }
    }
}

foreach ($file in 'Stardew Valley.dll','StardewModdingAPI.dll') {
    if (!(Test-Path -LiteralPath (Join-Path $root $file) -PathType Leaf)) {
        throw "指定目录缺少 $file，请用 -Game 指定装有 SMAPI 的星露谷目录。"
    }
}
Assert-StardewStopped
foreach ($path in $mods, $target, $versions) {
    if (Test-Path -LiteralPath $path) {
        $item = Get-Item -LiteralPath $path -Force
        if (!$item.PSIsContainer -or ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
            throw "安装位置不是普通目录，请检查 $path"
        }
    }
}

Add-Type -AssemblyName System.IO.Compression.FileSystem
$stage = Join-Path $root ('.StardewBridge-' + [guid]::NewGuid().ToString('N'))
$names = 'manifest.json','StardewBridge.dll','LICENSE'
# 先保留本地设置和语音，再按语言补齐缺少的包，避免混入玩家自制的台词。
function Copy-StardewVoiceFiles([string]$Source, [string]$Destination, [int]$Depth=0, [switch]$Bundled) {
    if (!(Test-Path -LiteralPath $Source -PathType Container)) { return }
    $dir = Get-Item -LiteralPath $Source -Force
    if ($dir.Attributes -band [IO.FileAttributes]::ReparsePoint) { return }
    foreach ($item in Get-ChildItem -LiteralPath $dir.FullName -Force) {
        if ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) { continue }
        $next = Join-Path $Destination $item.Name
        if ($item.PSIsContainer) {
            if (($Depth -eq 0 -and $item.Name -in 'zh-CN','en-US','ja-JP') -or
                ($Depth -eq 1 -and $item.Name -in 'wav','ogg')) {
                if ($Bundled -and $Depth -eq 0 -and (Test-Path -LiteralPath $next)) { continue }
                Copy-StardewVoiceFiles $item.FullName $next ($Depth+1) -Bundled:$Bundled
            }
        } elseif (($Depth -eq 0 -and !$Bundled -and $item.Name -eq 'settings.json') -or
                  ($Depth -eq 1 -and $item.Name -eq 'voice_pack.json') -or
                  ($Depth -eq 2 -and $item.Extension -eq ('.'+$dir.Name))) {
            $null = [IO.Directory]::CreateDirectory($Destination)
            [IO.File]::Copy($item.FullName,$next)
        }
    }
}
$null = [IO.Directory]::CreateDirectory($stage)
try {
    $zip = [IO.Compression.ZipFile]::OpenRead($package)
    try {
        if ($zip.Entries.Count -ne $names.Count) { throw '模组包文件数量不符。' }
        foreach ($name in $names) {
            $entry = $zip.GetEntry("StardewBridge/$name")
            if (!$entry) { throw "模组包缺少 $name" }
            [IO.Compression.ZipFileExtensions]::ExtractToFile($entry, (Join-Path $stage $name))
        }
    } finally {
        $zip.Dispose()
    }
    $info = Get-Content -LiteralPath (Join-Path $stage 'manifest.json') -Raw -Encoding UTF8 | ConvertFrom-Json
    $dll = [Reflection.AssemblyName]::GetAssemblyName((Join-Path $stage 'StardewBridge.dll'))
    if ($info.UniqueID -ne 'ZanexDev.StardewBridge' -or $info.Version -ne $bridgeVersion -or
        $info.EntryDll -ne 'StardewBridge.dll' -or $dll.Name -ne 'StardewBridge') {
        throw '模组标识、版本或程序集不匹配，安装已停止。'
    }

    $config = Join-Path $target 'config.json'
    if ($SyncNames) {
        # 名单与责任田取自同一次配置校验，模型和密钥设置不进入模组。
        $json = python -I -B -X utf8 -c 'import sys, json; sys.path.insert(0, sys.argv[1]); from farm_seats import SEATS, PLOTS; print(json.dumps(dict(Names=SEATS, Plots=PLOTS)))' $PSScriptRoot
        if ($LASTEXITCODE -ne 0 -or !$json) { throw '席位配置无效，未安装。请检查 farm_seats.json 或 STARDEW_TRIO_CONFIG。' }
        $settings = if (Test-Path -LiteralPath $config -PathType Leaf) {
            Get-Content -LiteralPath $config -Raw -Encoding UTF8 | ConvertFrom-Json
        } else {
            [pscustomobject]@{ P1 = -1; P2 = 0; P3 = 0; P4 = 0 }
        }
        if ($settings -isnot [pscustomobject]) { throw '原模组 config.json 需要是一个 JSON 对象。' }
        $fields = $json | ConvertFrom-Json
        $settings | Add-Member -MemberType NoteProperty -Name Names -Value $fields.Names -Force
        $settings | Add-Member -MemberType NoteProperty -Name Plots -Value $fields.Plots -Force
        [IO.File]::WriteAllText((Join-Path $stage 'config.json'), ($settings | ConvertTo-Json -Depth 100))
    } elseif (Test-Path -LiteralPath $config -PathType Leaf) {
        Copy-Item -LiteralPath $config -Destination $stage
    }
    Copy-StardewVoiceFiles (Join-Path $target 'Host') (Join-Path $stage 'Host')
    Copy-StardewVoiceFiles (Join-Path $PSScriptRoot 'Host') (Join-Path $stage 'Host') -Bundled
    Assert-StardewStopped
    $null = [IO.Directory]::CreateDirectory($mods)
    $backup = $null
    if (Test-Path -LiteralPath $target) {
        $null = [IO.Directory]::CreateDirectory($versions)
        $number = 1
        foreach ($folder in Get-ChildItem -LiteralPath $versions -Directory -Force) {
            if ($folder.Name -match '^StardewBridge_v(\d+)$') {
                $number = [Math]::Max($number, 1 + [int]$Matches[1])
            }
        }
        $backup = Join-Path $versions "StardewBridge_v$number"
        [IO.Directory]::Move($target, $backup)
        Write-Output "旧版已保存到 $backup"
    }
    try {
        [IO.Directory]::Move($stage, $target)
    } catch {
        if ($backup -and !(Test-Path -LiteralPath $target)) {
            [IO.Directory]::Move($backup, $target)
        }
        throw
    }
    Write-Output "StardewBridge $bridgeVersion 已安装到 $target"
    Write-Output '请在启动控制器的终端设置 STARDEW_TRIO_SAVE 和 STARDEW_TRIO_HOST，详见星露谷求助.md。'
} finally {
    if (Test-Path -LiteralPath $stage) {
        foreach ($name in ($names + 'config.json')) { [IO.File]::Delete((Join-Path $stage $name)) }
        $hostStage = Join-Path $stage 'Host'
        if (Test-Path -LiteralPath $hostStage) {
            $temp = Get-Item -LiteralPath $stage -Force
            $voices = Get-Item -LiteralPath $hostStage -Force
            if ($temp.Parent.FullName -ne $root -or $temp.Name -notmatch '^\.StardewBridge-[0-9a-f]{32}$' -or
                $temp.LinkType -or $voices.LinkType -or (Resolve-Path -LiteralPath $hostStage).ProviderPath -ne $hostStage) {
                throw '临时语音目录发生变化，保留现场。'
            }
            [IO.Directory]::Delete($hostStage,$true)
        }
        [IO.Directory]::Delete($stage)
    }
}
