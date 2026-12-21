param([string]$Game = "${env:ProgramFiles(x86)}\Steam\steamapps\common\Stardew Valley")
$ErrorActionPreference='Stop'

# 复用原有按键、确认、换场、单次出货和抢占反例。显示文字统一改掉后仍须得到相同事实。
$scratch=Join-Path ([IO.Path]::GetTempPath()) ("button-receipts-"+[guid]::NewGuid().ToString("N"))
[void][IO.Directory]::CreateDirectory($scratch)
$files='test-budget.ps1','Budget.cs','Seats.cs','Actions.cs','Casino.cs','Admission.cs'
try {
    foreach($name in $files) {
        $src=[IO.File]::ReadAllText((Join-Path $PSScriptRoot $name))
        if($name -eq 'Actions.cs') {
            $src=$src.Replace('需要玩家确认','Consent required').Replace('已停止本席输入，原生游戏会继续','User stopped this input')
        }
        if($name -eq 'test-budget.ps1') {
            if(!$src.Contains('old stop cannot cancel another walk')) {throw 'Missing stale cancellation test'}
            $src=$src.Replace('same display','Any translated text')
        }
        [IO.File]::WriteAllText((Join-Path $scratch $name),$src)
    }
    pwsh -NoProfile -File "$scratch/test-budget.ps1" -Game $Game
    if ($LASTEXITCODE) {throw 'Action dispatch failed after translating display text'}
} finally {
    foreach($name in $files) {
        $file=Join-Path $scratch $name
        if(Test-Path -LiteralPath $file){Remove-Item -LiteralPath $file}
    }
    [IO.Directory]::Delete($scratch)
}

# 原版菜单与实物校验由 test-shipping 运行。数量只能出自验证之后的成功分支。
$ship=[IO.File]::ReadAllText("$PSScriptRoot/Shipping.cs")
$trip=[IO.File]::ReadAllText("$PSScriptRoot/Excursion.cs")
$ok=$ship.IndexOf('Report("completed","shipped"')
if($ship.IndexOf('!s.Verified(') -lt 0 -or $ok -lt $ship.IndexOf('!s.Verified(') -or
    ($ship.Substring($ok) -notmatch ',s\.quantity\);')) {throw 'Shipment quantity lacks a verified delivery'}
foreach($pair in '"blocked","no_path"','"started","walking"','"completed","arrived"','"unknown","unverified"'){
    if(!$ship.Contains($pair)){ throw "Missing shipping result $pair" }
}
foreach($pair in '"submitted","answer_sent"','"blocked","fare_changed"','"completed","pick_selected"'){
    if(!$trip.Contains($pair)){ throw "Missing travel result $pair" }
}
'Translated button results, shipping phases, trip phases and targeted cancellation passed.'
