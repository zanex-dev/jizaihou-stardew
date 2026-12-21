$ErrorActionPreference='Stop'
# 沿用真实 ModEntry 和 PotOrder。模拟鱼饵箱等待锁期间插入 F6，不启动游戏或回环服务。
if (!('HotkeyTest.ModEntry' -as [type])) { & "$PSScriptRoot/smoke.ps1" -HotkeysOnly }
$helper=[StardewModdingAPI.IModHelper]::new()
$mod=[HotkeyTest.ModEntry]::new()
$mod.Entry($helper)
$feedback=$mod.GetType().GetField('feedback','Instance, NonPublic')
$valid=$mod.GetType().GetMethod('Ticket',[Reflection.BindingFlags]'Instance, NonPublic')
function Set-PotTestScreen([bool]$guest) {
    [StardewModdingAPI.Context]::IsMainPlayer=!$guest
    [StardewModdingAPI.Context]::ScreenId=if($guest){2}else{0}
    [StardewValley.Game1]::player.Name=if($guest){'Gemini'}else{'Host'}
    [StardewValley.Game1]::player.UniqueMultiplayerID=if($guest){-301}else{1}
}
function Read-PotTestFrame { [HotkeyTest.JrpServer]::Frame | ConvertFrom-Json }
$helper.Tile=[ValueTuple[float,float]]::new(19,9)
$helper.Press('F9')
$helper.Tile=[ValueTuple[float,float]]::new(21,8)
$helper.Press('F6','LeftShift')
$call=(Read-PotTestFrame).help
$notice=$feedback.GetValue($mod)
$helper.Press('F5')
$first=(Read-PotTestFrame).orders[0].ticket
$helper.Press('F5','LeftControl','LeftShift')
$helper.Press('F5','LeftControl')
$frame=Read-PotTestFrame
$pot=$frame.orders[0].ticket
if (!$notice -or $feedback.GetValue($mod) -ne $notice -or $frame.help.id -ne $call.id -or
    !$frame.orders[0].daily -or $pot.id -eq $first.id -or $pot.to -ne 'p3' -or
    $valid.Invoke($mod,@($first.id,'p3')) -or !$valid.Invoke($mod,@($call.id,'p2')) -or !$valid.Invoke($mod,@($pot.id,'p3'))) {
    throw 'Reassigning a daily pot changed help feedback or ticket validity'
}
$marker=Join-Path ([IO.Path]::GetTempPath()) "stardew-trio-$($pot.id)-p3.ready"
[IO.File]::Open($marker,[IO.FileMode]::CreateNew).Dispose()
try {
    [HotkeyTest.CrabPots]::NeedsBait=$true
    $before=[HotkeyTest.CrabPots]::Calls
    Set-PotTestScreen $true
    $mod.GetApi().Bind('p3')
    $helper.OneSecondUpdateTicked.Invoke($null,$null)
    Set-PotTestScreen $false
    $helper.Press('F6')
    $waiting=Read-PotTestFrame
    if (!$waiting.orders[0].pending -or !$waiting.orders[0].daily -or $waiting.help.id -eq $call.id -or
        $valid.Invoke($mod,@($call.id,'p2')) -or $waiting.orders[0].ticket.id -ne $pot.id) {throw 'F6 lost pending supply'}
    Set-PotTestScreen $true
    [HotkeyTest.BaitChest]::Pending.Invoke()
    $helper.OneSecondUpdateTicked.Invoke($null,$null)
    Set-PotTestScreen $false
    $helper.OneSecondUpdateTicked.Invoke($null,$null)
    $done=Read-PotTestFrame
    if ($done.orders[0].pending -or $done.orders[0].receipt.text -ne '指定笼 21,8ok' -or
        $done.potReceipt.id -ne $pot.id -or $done.help.id -ne $waiting.help.id -or
        [HotkeyTest.CrabPots]::Calls -ne $before+1) {throw 'Pending bait supply cancelled, repeated or misreported'}
} finally {
    Set-PotTestScreen $false
    [HotkeyTest.CrabPots]::NeedsBait=$false
    Remove-Item -LiteralPath $marker
}
$notice=$feedback.GetValue($mod)
$helper.Press('F9','LeftShift')
if ((Read-PotTestFrame).orders[0].ticket.id -ne $pot.id) {throw 'Bait reserve changed pot order'}
$helper.Tile=[ValueTuple[float,float]]::new(19,9)
$helper.Press('F9')
$unbound=Read-PotTestFrame
if ($unbound.orders.Count -or $unbound.baitChest -or $unbound.potReceipt -or $unbound.help.id -ne $waiting.help.id -or
    $valid.Invoke($mod,@($pot.id,'p3')) -or $feedback.GetValue($mod) -ne $notice) {throw 'Bait chest touched help or kept pot grant'}
$helper.Tile=[ValueTuple[float,float]]::new(21,8)
$helper.Press('F5')
$helper.Press('F7','LeftShift')
$tended=Read-PotTestFrame
if ($tended.orders.Count -or $tended.help.id -ne $waiting.help.id -or $feedback.GetValue($mod) -ne $notice) {
    throw 'Manual tending cleared help'
}
# 替换鱼饵箱时旧单必须失效。即使稍后取得锁也不能凭原票再次补饵。
$helper.Tile=[ValueTuple[float,float]]::new(19,9)
$helper.Press('F9')
$helper.Tile=[ValueTuple[float,float]]::new(21,8)
$helper.Press('F5','LeftControl')
$old=$mod.GetType().GetField('orders','Instance, NonPublic').GetValue($mod)[0]
$marker=Join-Path ([IO.Path]::GetTempPath()) "stardew-trio-$($old.Ticket.id)-p3.ready"
[IO.File]::Open($marker,[IO.FileMode]::CreateNew).Dispose()
try {
    [HotkeyTest.CrabPots]::NeedsBait=$true
    Set-PotTestScreen $true
    $helper.OneSecondUpdateTicked.Invoke($null,$null)
    Set-PotTestScreen $false
    $helper.Tile=[ValueTuple[float,float]]::new(21,9)
    $helper.Press('F9')
    Set-PotTestScreen $true
    [HotkeyTest.BaitChest]::Pending.Invoke()
    Set-PotTestScreen $false
    $helper.OneSecondUpdateTicked.Invoke($null,$null)
    $replaced=Read-PotTestFrame
    if (!$old.Cancelled -or $old.Receipt.text -ne '指定笼 21,8cancelled' -or !$replaced.baitChest -or
        $replaced.orders.Count -or $replaced.help.id -ne $waiting.help.id -or $feedback.GetValue($mod) -ne $notice) {
        throw 'Replacing a chest revived an old grant or cleared unrelated help'
    }
} finally {
    Set-PotTestScreen $false
    [HotkeyTest.CrabPots]::NeedsBait=$false
    Remove-Item -LiteralPath $marker
}
Write-Output 'Concurrent help, daily pots, pending bait and targeted cancellation passed.'
