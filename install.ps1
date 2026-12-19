param(
    [string]$Game = "${env:ProgramFiles(x86)}\Steam\steamapps\common\Stardew Valley",
    [switch]$SyncNames
)
$ErrorActionPreference = 'Stop'
$root = (Get-Item -LiteralPath $Game -ErrorAction Stop).FullName
$mods = Join-Path $root 'Mods'
$target = Join-Path $mods 'StardewBridge'
$versions = Join-Path $root '_versions'
$package = Join-Path $PSScriptRoot 'StardewBridge\dist\StardewBridge-0.7.0.zip'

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
    if ($info.UniqueID -ne 'ZanexDev.StardewBridge' -or $info.Version -ne '0.7.0' -or
        $info.EntryDll -ne 'StardewBridge.dll' -or $dll.Name -ne 'StardewBridge') {
        throw '模组标识、版本或程序集不匹配，安装已停止。'
    }

    $config = Join-Path $target 'config.json'
    if ($SyncNames) {
        # 与控制器共用同一份配置校验，只把席位和角色名交给模组。
        $json = python -I -B -X utf8 -c 'import sys, json; sys.path.insert(0, sys.argv[1]); from farm_seats import SEATS; print(json.dumps(SEATS))' $PSScriptRoot
        if ($LASTEXITCODE -ne 0 -or !$json) { throw '席位配置无效，未安装。请检查 farm_seats.json 或 STARDEW_TRIO_CONFIG。' }
        $settings = if (Test-Path -LiteralPath $config -PathType Leaf) {
            Get-Content -LiteralPath $config -Raw -Encoding UTF8 | ConvertFrom-Json
        } else {
            [pscustomobject]@{ P1 = -1; P2 = 0; P3 = 0; P4 = 0 }
        }
        if ($settings -isnot [pscustomobject]) { throw '原模组 config.json 需要是一个 JSON 对象。' }
        $settings | Add-Member -MemberType NoteProperty -Name Names -Value ($json | ConvertFrom-Json) -Force
        [IO.File]::WriteAllText((Join-Path $stage 'config.json'), ($settings | ConvertTo-Json -Depth 100))
    } elseif (Test-Path -LiteralPath $config -PathType Leaf) {
        Copy-Item -LiteralPath $config -Destination $stage
    }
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
    Write-Output "StardewBridge 0.7.0 已安装到 $target"
    Write-Output '请在启动控制器的终端设置 STARDEW_TRIO_SAVE 和 STARDEW_TRIO_HOST，详见星露谷求助.md。'
} finally {
    if (Test-Path -LiteralPath $stage) {
        foreach ($name in ($names + 'config.json')) { [IO.File]::Delete((Join-Path $stage $name)) }
        [IO.Directory]::Delete($stage)
    }
}
