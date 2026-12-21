# Exercise the actual host input handler with a silent test audio device.
$ErrorActionPreference='Stop'
if (!('HotkeyTest.ModEntry' -as [type])) { & "$PSScriptRoot/smoke.ps1" -HotkeysOnly }
$root=[IO.Directory]::CreateTempSubdirectory('farm-voice-').FullName
$mod=[HotkeyTest.ModEntry]::new()
$h=[StardewModdingAPI.IModHelper]::new()
$h.DirectoryPath=$root
$audio=[Microsoft.Xna.Framework.Audio.SoundEffect]
$g=[StardewValley.Game1]
$g::currentLocation=[StardewValley.Farm]::new()
$g::player.UsingTool=$false
$g::game1.IsActiveNoOverlay=$true
[StardewValley.LocalizedContentManager]::CurrentLanguageCode='zh'
$script:checks=0
function Assert-Voice([bool]$ok,[string]$reason) {
    if(!$ok){ throw $reason }
    $script:checks++
}
function Reset-VoiceClock {
    if ($audio::Last) { $audio::Last.Stop() }
    if ($v) { $v.GetType().GetField('lastStart','NonPublic,Instance').SetValue($v, [long]-100000) }
}
function Test-HostLine([string]$line,[string]$key,[string[]]$keys=@()) {
    Reset-VoiceClock
    $before=$audio::Count
    $h.Press($key,[StardewModdingAPI.SButton[]]$keys)
    if(!$line){Assert-Voice ($audio::Count -eq $before) "unexpected line on $key $keys";return}
    Assert-Voice ($audio::Count -eq $before+1 -and $audio::Last.Key -ceq $line) "expected $line on $key, got $($audio::Last.Key)"
}
try {
    foreach ($loc in 'zh-CN','ja-JP','en-US') {
        $dir=[IO.Directory]::CreateDirectory("$root/Host/$loc/wav").FullName
        $clips=foreach ($scene in 'invite_follow','end_follow','call_helper','delegate_crabpot','cancel_task',
            'bait_chest','share_watering','shop_wait','path_cleared','wrap_up','good_night','accept_fishing','bad') {
            [IO.File]::WriteAllText("$dir/$scene.wav",$(if($scene -eq 'bad'){'bad'}else{"$loc/$scene"}))
            @{scene=$scene;wav="wav/$scene.wav"}
        }
        [IO.File]::WriteAllText("$dir/alt.wav","$loc/alt")
        $clips+=@(@{scene="call_helper";wav="wav/alt.wav"},@{scene="call_helper";wav="../en-US/wav/alt.wav"},
            @{scene="call_helper";wav="wav/absent.wav"},@{scene="shop_wait";wav="wav/bad.wav"})
        [IO.File]::WriteAllText("$dir/../voice_pack.json",(@{language=$loc;clips=$clips}|ConvertTo-Json -Depth 6))
    }
    $mod.Entry($h)
    $h.UpdateTicking.Invoke($null,$h)
    $field=$mod.GetType().GetField('voice','NonPublic,Instance')
    Assert-Voice ($null -ne $field) 'Bridge has no host voice on a configured farm'
    $v=$field.GetValue($mod)
    Test-HostLine '' F4 @('LeftControl','LeftShift')
    Test-HostLine 'zh-CN/invite_follow' F4
    Assert-Voice ([math]::Abs($audio::Last.Volume-.325) -lt .001) 'voice ignored game volume'
    $h.Press('F6')
    Assert-Voice ($audio::Count -eq 1) 'overlapping speech'
    $audio::Last.Stop()
    $h.Press('F6')
    Assert-Voice ($audio::Count -eq 1) 'cooldown did not hold'
    Test-HostLine 'zh-CN/end_follow' F4
    $company=$mod.GetType().GetField('company','NonPublic,Instance').GetValue($mod)
    $routine=([HotkeyTest.JrpServer]::Frame | ConvertFrom-Json).routine.id
    $session=[HotkeyTest.Actions]::Session
    $note=Join-Path ([IO.Path]::GetTempPath()) "stardew-trio-$session-$routine.advice"
    try {
        [IO.File]::WriteAllText($note,'p2 rain')
        $book=$mod.GetType().GetField('ledgers','NonPublic,Instance').GetValue($mod)
        Assert-Voice ($company.Advice($routine,$true,$book) -match '钓鱼') 'missing rain notice'
        Test-HostLine 'zh-CN/accept_fishing' F4
        Test-HostLine 'zh-CN/end_follow' F4
        Test-HostLine 'zh-CN/invite_follow' F4
        Test-HostLine 'zh-CN/end_follow' F4
        [IO.File]::WriteAllText($note,'p3 rain')
        $null=$company.Advice($routine,$true,$book)
        Test-HostLine 'zh-CN/invite_follow' F4 @('LeftShift')
        Test-HostLine 'zh-CN/end_follow' F4
    } finally { [IO.File]::Delete($note) }
    Test-HostLine 'zh-CN/call_helper' F6
    Test-HostLine 'zh-CN/alt' F6
    Test-HostLine 'zh-CN/call_helper' F6
    Test-HostLine '' F6 @('LeftControl','LeftShift')
    Test-HostLine '' F5 @('LeftAlt')
    $g::timeOfDay=2300
    Test-HostLine '' F5
    $g::timeOfDay=930
    Test-HostLine 'zh-CN/delegate_crabpot' F5
    Test-HostLine 'zh-CN/bait_chest' F9
    Test-HostLine '' F9
    Test-HostLine '' F9 @('LeftShift')
    Test-HostLine 'zh-CN/cancel_task' F7
    $h.UpdateTicking.Invoke($null,$h)
    Test-HostLine 'zh-CN/alt' F6
    $i=0
    foreach ($scene in 'share_watering','shop_wait','path_cleared','wrap_up','good_night') {
        $i++
        Test-HostLine "zh-CN/$scene" "D$i" @('V')
        Assert-Voice $h.Suppressed 'manual line also changed tool slot'
    }
    $h.Press('M','V')
    Assert-Voice ($audio::Last.State -eq 'Stopped') 'muting did not stop playback'
    Test-HostLine '' F6
    $h.Press('M','V')
    $h.Press('L','V')
    Test-HostLine 'en-US/good_night' D5 @('V')
    $h.Press('Up','V')
    Test-HostLine 'en-US/good_night' D5 @('V')
    Assert-Voice ([math]::Abs($audio::Last.Volume-.375) -lt .001) 'volume change'
    $h.Press('L','V')
    Test-HostLine 'ja-JP/good_night' D5 @('V')
    $g::game1.IsActiveNoOverlay=$false
    $h.UpdateTicking.Invoke($null,$h)
    Assert-Voice ($audio::Last.State -eq 'Stopped') 'lost focus kept playing'
    Test-HostLine '' F6
    $g::game1.IsActiveNoOverlay=$true
    $h.UpdateTicking.Invoke($null,$h)
    $g::IsChatting=$true
    Test-HostLine '' D5 @('V')
    Assert-Voice (!$h.Suppressed) 'typing captured'
    $g::IsChatting=$false
    $h.AlreadyHandled=$true
    Test-HostLine '' F6
    $h.AlreadyHandled=$false
    $g::options.soundVolumeLevel=0
    Test-HostLine '' F6
    $g::options.soundVolumeLevel=.5
    Test-HostLine 'ja-JP/shop_wait' D2 @('V')
    $h.ReturnedToTitle.Invoke($null,$null)
    Assert-Voice ($audio::Live -eq 0 -and $audio::Last.State -eq 'Stopped') 'retained sound after title'
    $h.UpdateTicking.Invoke($null,$h)
    Test-HostLine 'ja-JP/good_night' D5 @('V')
    $h.ReturnedToTitle.Invoke($null,$null)
    [IO.File]::WriteAllText("$root/Host/ja-JP/voice_pack.json",'{')
    $h.UpdateTicking.Invoke($null,$h)
    Test-HostLine '' F6
    Assert-Voice (([HotkeyTest.JrpServer]::Frame|ConvertFrom-Json).help.id.Length -gt 0) 'bad pack blocked a normal request'
    Test-HostLine '' D5 @('V')
    Assert-Voice (!$h.Suppressed) 'missing voice bank captured the toolbar key'
    $h.ReturnedToTitle.Invoke($null,$null)
    Write-Output "$checks host voice checks passed"
} finally {
    if ((Split-Path $root -Leaf) -like 'farm-voice-*' -and (Split-Path $root -Parent) -eq [IO.Path]::TrimEndingDirectorySeparator([IO.Path]::GetTempPath())) {
        [IO.Directory]::Delete($root,$true)
    }
}
