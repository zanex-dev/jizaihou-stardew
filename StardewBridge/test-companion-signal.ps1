$ErrorActionPreference='Stop'
# 沿用按键测试里的模拟游戏和真正的 ModEntry，不启动游戏或回环服务。
if (!('HotkeyTest.ModEntry' -as [type])) { & "$PSScriptRoot/smoke.ps1" -HotkeysOnly }
$helper=[StardewModdingAPI.IModHelper]::new()
$mod=[HotkeyTest.ModEntry]::new()
$mod.Entry($helper)
$farm=[StardewValley.Farm]::new()
[StardewValley.Game1]::currentLocation=$farm
$p1=[StardewValley.Game1]::player
$tile=[Microsoft.Xna.Framework.Vector2]::new(21,8)
$soil=[StardewValley.TerrainFeatures.HoeDirt]::new()
$farm.terrainFeatures.Add($tile,$soil)
$can=[StardewValley.Tools.WateringCan]::new()
$p1.CurrentTool=$can
function Get-HostCompanyFrame([scriptblock]$during) {
    $helper.UpdateTicking.Invoke($null,$helper)
    if ($during) { & $during }
    $helper.UpdateTicked.Invoke($null,$helper)
    $helper.OneSecondUpdateTicked.Invoke($null,$null)
    ([HotkeyTest.JrpServer]::Frame | ConvertFrom-Json).company
}
if ((Get-HostCompanyFrame { $soil.Wet=$true }).water) {throw 'Holding the can is not watering'}
$p1.UsingTool=$true
if ((Get-HostCompanyFrame { $can.WaterLeft-- }).water) {throw 'Already wet crop'}
$soil.Wet=$false
if ((Get-HostCompanyFrame { $soil.Wet=$true }).water) {throw 'Unrelated wet soil'}
$soil.Wet=$false
$can.User=[StardewValley.Game1]::new()
if ((Get-HostCompanyFrame { $soil.Wet=$true; $can.WaterLeft-- }).water) {throw 'Other farmer'}
$can.User=$p1
$soil.crop.dead.Value=$true
$soil.Wet=$false
if ((Get-HostCompanyFrame { $soil.Wet=$true; $can.WaterLeft-- }).water) {throw 'Dead crop'}
$soil.crop.dead.Value=$false
$soil.Wet=$false
if ((Get-HostCompanyFrame { $soil.crop=[StardewValley.Crop]::new(); $soil.Wet=$true; $can.WaterLeft-- }).water) {throw 'Replaced crop'}
$soil.Wet=$false
$water=(Get-HostCompanyFrame { $soil.Wet=$true; $can.WaterLeft-- }).water
if ($water.id -cnotmatch '^[a-f0-9]{32}$' -or $water.x -ne 21 -or $water.y -ne 8) {throw 'Real host watering not captured'}
if ($water.plant -cne $soil.crop.Plant) {throw 'Watering must carry the live plant identity'}
$p1.UsingTool=$false
if ((Get-HostCompanyFrame).water.id -ne $water.id) {throw 'Water id changed'}
$company=$mod.GetType().GetField('company','Instance, NonPublic').GetValue($mod)
if ($company.Read([Environment]::TickCount64+10000).water) {throw 'Water signal outlived its window'}
$soil.Wet=$false
$p1.UsingTool=$true
$can.IsBottomless=$true
$second=(Get-HostCompanyFrame { $soil.Wet=$true; $p1.Stamina-- }).water
if (!$second -or $second.id -eq $water.id) {throw 'Bottomless can did not produce a separate signal'}
$p1.UsingTool=$false
$soil.Ready=$true
$parsnips=[StardewValley.Item]::new()
$parsnips.QualifiedItemId='(O)24'
$parsnips.Stack=2
$p1.Items.Add($parsnips)
$plant=$soil.crop
if ((Get-HostCompanyFrame { $soil.crop=$null }).harvest) {throw 'Someone else removed the crop'}
$soil.crop=$plant
if ((Get-HostCompanyFrame { $parsnips.Stack++; $soil.crop=$null }).harvest) {throw 'Missing host farming experience'}
$soil.crop=$plant
if ((Get-HostCompanyFrame { $p1.experiencePoints[0]++; $soil.crop=$null }).harvest) {throw 'Nothing entered the host bag'}
$soil.crop=$plant
$parsnips.QualifiedItemId='(O)258'
if ((Get-HostCompanyFrame { $parsnips.Stack++; $p1.experiencePoints[0]++; $soil.crop=$null }).harvest) {throw 'Different produce'}
$parsnips.QualifiedItemId='(O)24'
$soil.crop=$plant
$pick={ $parsnips.Stack++; $p1.experiencePoints[0]++; $soil.crop=$null }
$can.Scythe=$true
if ((Get-HostCompanyFrame $pick).harvest) {throw 'Scythe must not look like hand picking'}
$can.Scythe=$false
$soil.crop=$plant
if ((Get-HostCompanyFrame { & $pick; $soil.crop=[StardewValley.Crop]::new() }).harvest) {throw 'Changed plant'}
$soil.crop=$plant
$otherTile=[Microsoft.Xna.Framework.Vector2]::new(20,9)
$other=[StardewValley.TerrainFeatures.HoeDirt]::new()
$other.Ready=$true
$farm.terrainFeatures.Add($otherTile,$other)
if ((Get-HostCompanyFrame { & $pick; $other.crop=$null }).harvest) {throw 'Ambiguous simultaneous harvest'}
$null=$farm.terrainFeatures.Remove($otherTile)
$soil.crop=$plant
$harvest=(Get-HostCompanyFrame $pick).harvest
if ($harvest.id -cnotmatch '^[0-9a-f]{32}$' -or $harvest.x -ne 21 -or $harvest.y -ne 8 -or
    $harvest.plant -cne $water.plant) {throw 'Missing host harvest on a known plant'}
if ((Get-HostCompanyFrame).harvest.id -ne $harvest.id -or
    $company.Read([Environment]::TickCount64+10000).harvest) {throw 'Harvest observation must be brief and stable'}
[StardewValley.Game1]::currentLocation=[StardewValley.GameLocation]::new()
$absent=Get-HostCompanyFrame
if ($absent.water -or $absent.harvest) {throw 'Signal followed player outside Farm'}
[StardewValley.Game1]::currentLocation=$farm
$returned=Get-HostCompanyFrame
if ($returned.water -or $returned.harvest) {throw 'Old signal returned with player'}
$p1.UsingTool=$true
$rod=[StardewValley.Tools.FishingRod]::new()
$p1.CurrentTool=$rod
$rod.isTimingCast=$true
if ((Get-HostCompanyFrame).cast) {throw 'Charging is not fishing'}
$rod.isTimingCast=$false
$rod.castedButBobberStillInAir=$true
if ((Get-HostCompanyFrame).cast) {throw 'Airborne bobber'}
$rod.castedButBobberStillInAir=$false
$rod.isFishing=$true
$cast=(Get-HostCompanyFrame).cast
if ($cast.id -cnotmatch '^[a-f0-9]{32}$' -or (Get-HostCompanyFrame).cast.id -ne $cast.id) {throw 'Fishing id unstable'}
$rod.isFishing=$false
$rod.isReeling=$true
if ((Get-HostCompanyFrame).cast.id -ne $cast.id) {throw 'Reeling changed active cast'}
$rod.isReeling=$false
$rod.fishCaught=$true
if ((Get-HostCompanyFrame).cast) {throw 'Catch did not end cast'}
$rod.fishCaught=$false
$rod.isFishing=$true
$next=(Get-HostCompanyFrame).cast
if (!$next -or $next.id -eq $cast.id) {throw 'No separate cast'}
$helper.Press('F7')
if (([HotkeyTest.JrpServer]::Frame | ConvertFrom-Json).company.cast) {throw 'F7 left active cast'}
if ((Get-HostCompanyFrame).cast) {throw 'Same cast reissued after F7'}
$p1.UsingTool=$false
$p1.CurrentTool=$null
$helper.Press('F4','LeftShift')
$p1.UsingTool=$true
$p1.CanMove=$false
[StardewModdingAPI.Context]::IsPlayerFree=$false
$helper.Press('F4','RightControl')
if ($helper.Suppressed) {throw 'Tool use allowed changing the companion'}
$helper.Press('F4','LeftAlt')
if ($helper.Suppressed) {throw 'Tool use intercepted Alt+F4'}
$helper.Press('F4')
if (!$helper.Suppressed -or (Get-HostCompanyFrame).follow -or !$p1.UsingTool) {throw 'Cannot withdraw F4 while using a tool'}
$helper.Press('F4')
if ($helper.Suppressed) {throw 'Tool use allowed a new request'}
$p1.UsingTool=$false
$p1.CanMove=$true
[StardewModdingAPI.Context]::IsPlayerFree=$true

# 模拟已确认副屏的真实账本，直接观察主屏 HUD 和 Host View，不向游戏投递作业。
$api=$mod.GetApi()
[StardewModdingAPI.Context]::ScreenId=1
[StardewModdingAPI.Context]::IsMainPlayer=$false
$p1.Name='Codex'
$p1.UniqueMultiplayerID=-201
$api.Bind('p2')
$helper.UpdateTicking.Invoke($null,$helper)
$workers=$mod.GetType().GetField('workers','Instance, NonPublic').GetValue($mod)
$ledger=$workers['p2'].Inbox.Ledger
[StardewModdingAPI.Context]::ScreenId=0
[StardewModdingAPI.Context]::IsMainPlayer=$true
$p1.Name='Host'
$p1.UniqueMultiplayerID=1
$journal=Join-Path ([IO.Path]::GetTempPath()) "stardew-trio-$([HotkeyTest.Actions]::Session).journal"
try {
    [IO.File]::WriteAllText($journal,"0 follow -201 0")
    if (($api.GetFarmJournal() -join ',') -ne '0 follow p2 -') {throw 'Journal not wired to the active bridge session'}
    [StardewValley.Game1]::HostPaused=$true
    if ($null -ne $api.GetFarmJournal()) {throw 'Paused bridge exposes journal'}
} finally {
    [StardewValley.Game1]::HostPaused=$false
    [IO.File]::Delete($journal)
}
$assembly=[HotkeyTest.ModEntry].Assembly
function Start-CompanionCheck($op='walk',$map='Farm',$farmer='-201') {
    $a=@{owner='p2';map=$map;tile=@(21,8)}
    if($op -eq 'fish'){$a.data=@{amount=1}}
    $row=@{v=1;kind='job';save='test-farm';session=[HotkeyTest.Actions]::Session;day=[StardewValley.Game1]::Date.TotalDays
        routine='r';seat='p2';farmer=$farmer;manual=0;seq=$ledger.NextSeq;request=[guid]::NewGuid().ToString('N')
        grant='grant';expires=1000;op=$op;args=$a} | ConvertTo-Json -Compress -Depth 5
    $cmd=[System.Text.Json.JsonSerializer]::Deserialize($row,$assembly.GetType('HotkeyTest.JobRequest'))
    if ($ledger.Receive($cmd,1).status -ne 'accepted' -or !$ledger.TryStart($cmd)) {throw 'Failed to start test job'}
    $cmd
}
function Watch-CompanionCheck($cmd,$step,$id=$ticket) {
    $row=@{follow=@{id=$id;step=$step};team=@{p2=0}} | ConvertTo-Json -Compress
    $company.Track($ledger,$cmd,[System.Text.Json.JsonDocument]::Parse($row).RootElement)
}
$helper.Press('F4','LeftControl')
$ticket=(Get-HostCompanyFrame).follow.id
$seek=Start-CompanionCheck
Watch-CompanionCheck $seek 'seek'
if ($api.ReadActivity($false) -ne 'Walking · Farm') {throw 'Wrong seat named in F4'}
if ($api.ReadStatus($false)[1] -ne 'walk') {throw 'Wrong-seat request affected status'}
$helper.Press('F4','LeftShift')
$ticket=(Get-HostCompanyFrame).follow.id
[StardewValley.Game1]::Message=$null
$marker=Join-Path ([IO.Path]::GetTempPath()) "stardew-trio-$ticket.follow"
try {
    [IO.File]::WriteAllText($marker,'arbitrary')
    if ($company.Poll($true)) {throw 'Unrecognized reason leaked to screen'}
    [IO.File]::WriteAllText($marker,'limit')
    $helper.UpdateTicked.Invoke($null,$helper)
    if ([StardewValley.Game1]::Message -notmatch '次数' -or $company.Poll($true)) {throw 'Missing or repeated F4 limit'}
    [IO.File]::WriteAllText($marker,'busy')
    if ($company.Poll($false) -notmatch 'free') {throw 'Missing new F4 reason in English'}
    [IO.File]::WriteAllText($marker,'map')
    $helper.Press('F4')
    if ($company.Poll($false)) {throw 'F4 withdrawal kept an old notice'}
    $helper.Press('F4','LeftShift')
    if ($company.Poll($false)) {throw 'F4 followed a stale reason'}
    $ticket=(Get-HostCompanyFrame).follow.id
    [StardewValley.Game1]::Message=$null
} finally {
    [IO.File]::Delete($marker)
}
Watch-CompanionCheck $seek 'seek' ('f'*32)
Watch-CompanionCheck $seek 'return'
Watch-CompanionCheck $seek 'fish'
$helper.UpdateTicked.Invoke($null,$helper)
if ([StardewValley.Game1]::Message -or $api.ReadActivity($false) -ne 'Walking · Farm') {throw 'Unmatched walk shown as following'}
Watch-CompanionCheck $seek 'seek'
$helper.UpdateTicked.Invoke($null,$helper)
if ([StardewValley.Game1]::Message -notmatch 'Codex.*同行' -or $api.ReadActivity($false) -notmatch 'Following') {throw 'Missing follow notice or activity'}
$following=$api.ReadStatus($true)
if ($following.Count -ne 4 -or $following[0] -ne 'p2' -or $following[1] -ne 'follow' -or
    $following[3] -ne $api.ReadActivity($true)) {throw 'Follow status contract'}
$following[1]='changed'
if ($api.ReadStatus($true)[1] -ne 'follow') {throw 'Caller changed host status'}
[StardewValley.Game1]::Message=$null
$null=$ledger.Stop($seek,'cancelled')
$fish=Start-CompanionCheck 'fish'
if ($api.ReadActivity($true) -ne '钓鱼 · 农场') {throw 'Unrelated fish mislabeled'}
Watch-CompanionCheck $fish 'fish'
$helper.UpdateTicked.Invoke($null,$helper)
if ([StardewValley.Game1]::Message -or $api.ReadActivity($true) -notmatch '一起钓鱼') {throw 'Duplicate notice or missing fish label'}
if ($api.ReadStatus($false)[1] -ne 'fish' -or $api.ReadStatus($false)[3] -notmatch 'with you') {throw 'Follow fishing status'}
$helper.Press('F4')
if ($api.ReadActivity($true) -match '一起钓鱼') {throw 'Cancelled follow still visible'}
$null=$ledger.Stop($fish,'cancelled')
$back=Start-CompanionCheck 'travel'
Watch-CompanionCheck $back 'return'
if ($api.ReadActivity($false) -notmatch 'Returning') {throw 'Missing return after withdrawal'}
if ($api.ReadStatus($false)[1] -ne 'return') {throw 'Follow return status'}
$null=$ledger.Finish($back,'blocked','no_path','unknown',$null)
$neighbor=Start-CompanionCheck
Watch-CompanionCheck $neighbor 'return'
if ($api.ReadActivity($true) -notmatch '正回农场') {throw 'Alternative return lost F4 activity'}
$null=$ledger.Stop($neighbor,'cancelled')
if ($api.ReadActivity($false) -match 'Returning') {throw 'Return persisted after termination'}
$stray=Start-CompanionCheck
Watch-CompanionCheck $stray 'return'
if ($api.ReadActivity($false) -match 'Returning') {throw 'Cancelled return attached to another walk'}
$null=$ledger.Stop($stray,'cancelled')
$helper.Press('F4')
$ticket=(Get-HostCompanyFrame).follow.id
[StardewValley.LocalizedContentManager]::CurrentLanguageCode='en'
$seek=Start-CompanionCheck 'travel' 'Town'
Watch-CompanionCheck $seek 'seek'
$helper.UpdateTicked.Invoke($null,$helper)
if ([StardewValley.Game1]::Message -notmatch 'Codex.*join') {throw 'Missing English follow notice'}
$null=$ledger.Stop($seek,'cancelled')
$other=Start-CompanionCheck 'walk' 'Farm' '-202'
Watch-CompanionCheck $other 'seek'
if ($company.Role($ledger,'-202')) {throw 'F4 changed farmer identity'}
$null=$ledger.Stop($other,'cancelled')
[StardewValley.LocalizedContentManager]::CurrentLanguageCode='zh'
$helper.Press('F4')
$helper.Press('F4')
$ticket=(Get-HostCompanyFrame).follow.id
$cancelled=Start-CompanionCheck
Watch-CompanionCheck $cancelled 'seek'
$null=$ledger.Stop($cancelled,'cancelled')
[StardewValley.Game1]::Message=$null
$helper.UpdateTicked.Invoke($null,$helper)
if ([StardewValley.Game1]::Message -or $api.ReadActivity($true) -match '跟随') {throw 'Cancelled job announced'}
$ordinary=Start-CompanionCheck
$helper.UpdateTicked.Invoke($null,$helper)
if ([StardewValley.Game1]::Message -or $api.ReadActivity($false) -ne 'Walking · Farm') {throw 'Reused stale follow tag'}
$null=$ledger.Stop($ordinary,'cancelled')
$helper.Press('F6','LeftShift')
$helpId=([HotkeyTest.JrpServer]::Frame | ConvertFrom-Json).help.id
$feedback=$mod.GetType().GetField('feedback','Instance, NonPublic').GetValue($mod)
$assist=Start-CompanionCheck
$feedback.Track($ledger,$assist,[System.Text.Json.JsonDocument]::Parse((@{helpId=$helpId} | ConvertTo-Json)).RootElement,'Codex')
if ($api.ReadStatus($true)[1] -ne 'help' -or $api.ReadStatus($false)[3] -ne 'Coming to help') {throw 'Missing F6 help status'}
$null=$ledger.Stop($assist,'cancelled')
$helper.Press('F6')
if ($api.ReadStatus($false)[1] -ne 'idle') {throw 'F6 status persisted past cancellation'}
$session=[HotkeyTest.Actions]::Session
$routine=([HotkeyTest.JrpServer]::Frame | ConvertFrom-Json).routine.id
if (!$routine) {throw 'No routine for host advice'}
$tip=Join-Path ([IO.Path]::GetTempPath()) "stardew-trio-$session-$routine.advice"
try {
    [IO.File]::WriteAllText($tip,'p2 water')
    $helper.UpdateTicked.Invoke($null,$helper)
    if ([StardewValley.Game1]::Message -notmatch 'Codex.*水壶') {throw 'No host advice for the empty can'}
    if ($api.ReadStatus($true)[1] -ne 'empty' -or $api.ReadStatus($true)[3] -match 'Codex') {throw 'Missing or named empty can status'}
    [StardewValley.Game1]::Message=$null
    $helper.UpdateTicked.Invoke($null,$helper)
    if ([StardewValley.Game1]::Message) {throw 'Repeated the same advice'}
    [IO.File]::WriteAllText($tip,'p2 energy')
    if ($api.ReadStatus($false)[1] -ne 'empty') {throw 'HUD read a live marker instead of the cached advice'}
    $helper.UpdateTicked.Invoke($null,$helper)
    if ($api.ReadStatus($false)[1] -ne 'tired') {throw 'Updated advice missing'}
    $newJob=Start-CompanionCheck 'water'
    if ($api.ReadStatus($true)[1] -ne 'water') {throw 'Old advice obscured a new job'}
    $null=$ledger.Stop($newJob,'cancelled')
    $helper.UpdateTicked.Invoke($null,$helper)
    if ($api.ReadStatus($false)[1] -ne 'idle') {throw 'Old advice revived after a new job'}
    foreach ($code in 'gate','path') {
        [IO.File]::WriteAllText($tip,"p2 $code")
        $helper.UpdateTicked.Invoke($null,$helper)
        if ($api.ReadStatus($true)[1] -ne 'blocked') {throw 'Missing blocked hint before recovery'}
        [StardewValley.LocalizedContentManager]::CurrentLanguageCode=if($code -eq 'gate'){'zh'}else{'en'}
        [IO.File]::WriteAllText($tip,"p2 ${code}_ok")
        $helper.UpdateTicked.Invoke($null,$helper)
        $expected=if($code -eq 'gate'){'Codex.*路通了'}else{'Codex.*field.*again'}
        if ([StardewValley.Game1]::Message -notmatch $expected -or $api.ReadStatus($true)[1] -ne 'idle' -or
            $company.RecentAdvice($ledger,'Farm')) {throw 'Recovery must be a reply only, without a lingering alert'}
        [StardewValley.Game1]::Message=$null
        $helper.UpdateTicked.Invoke($null,$helper)
        if ([StardewValley.Game1]::Message) {throw 'Recovery repeated'}
    }
    foreach($story in @(@('ripe','能收了','ready'),@('rain','钓鱼.*F4','Fish.*F4'),
                        @('picked','浇水那天','watered'),@('welcome','欢迎回来','Welcome back'),
                        @('night','晚安','Good night'))) {
        foreach($lang in 'zh','en') {
            [StardewValley.LocalizedContentManager]::CurrentLanguageCode=$lang
            [IO.File]::WriteAllText($tip,'p2 path')
            $helper.UpdateTicked.Invoke($null,$helper)
            if ($api.ReadStatus($true)[1] -ne 'blocked') {throw 'No preceding path notice'}
            [IO.File]::WriteAllText($tip,"p2 $($story[0])")
            $helper.UpdateTicked.Invoke($null,$helper)
            $expected=if ($lang -eq 'zh') {$story[1]} else {$story[2]}
            if ([StardewValley.Game1]::Message -notmatch "Codex.*$expected" -or
                $api.ReadStatus($true)[1] -ne 'idle' -or $company.RecentAdvice($ledger,'Farm')) {
                throw "Story line misrepresented as blocked or untranslated: $($story[0]) $lang"
            }
            [StardewValley.Game1]::Message=$null
            $helper.UpdateTicked.Invoke($null,$helper)
            if ([StardewValley.Game1]::Message) {throw 'Story repeated'}
        }
    }
    [StardewValley.LocalizedContentManager]::CurrentLanguageCode='zh'
    [IO.File]::WriteAllText($tip,'p2 gate_ok')
    [IO.File]::SetLastWriteTimeUtc($tip,[DateTime]::UtcNow.AddMinutes(-1))
    $helper.UpdateTicked.Invoke($null,$helper)
    if ([StardewValley.Game1]::Message) {throw 'Expired recovery shown'}
    [StardewValley.Game1]::Message=$null
    foreach($bad in @('p1 energy','p2 anything','p2 water more','p2 gate_ok more','p2 door',('p2 door '+('1'*32)))) {
        [IO.File]::WriteAllText($tip,$bad)
        $helper.UpdateTicked.Invoke($null,$helper)
        if ([StardewValley.Game1]::Message) {throw "Unrecognized advice reached the HUD $bad"}
    }
    [IO.File]::WriteAllText($tip,'p2 bag')
    [IO.File]::SetLastWriteTimeUtc($tip,[DateTime]::UtcNow.AddMinutes(-1))
    $helper.UpdateTicked.Invoke($null,$helper)
    if ([StardewValley.Game1]::Message -or $api.ReadStatus($false)[1] -ne 'idle') {throw 'Advice outlived its farm reading'}
    [StardewValley.LocalizedContentManager]::CurrentLanguageCode='en'
    [StardewValley.Game1]::currentLocation.NameOrUniqueName='FarmHouse'
    [IO.File]::WriteAllText($tip,"p2 door $ticket")
    $helper.UpdateTicked.Invoke($null,$helper)
    if ([StardewValley.Game1]::Message -notmatch 'Codex.*outside') {throw 'No English wait at the door'}
    if ($api.ReadStatus($true)[1] -ne 'wait' -or $api.ReadStatus($false)[3] -match '90|Codex') {throw 'Wrong door wait status'}
    $helper.Press('F4')
    if ($api.ReadStatus($false)[1] -eq 'wait') {throw 'Withdrawing F4 retained door status'}
    $helper.Press('F4','LeftShift')
    $ticket=(Get-HostCompanyFrame).follow.id
    [IO.File]::WriteAllText($tip,"p2 door $ticket")
    $helper.UpdateTicked.Invoke($null,$helper)
    if ($api.ReadStatus($true)[1] -ne 'wait') {throw 'New ticket did not match'}
    [StardewValley.Game1]::currentLocation.NameOrUniqueName='Farm'
    $helper.UpdateTicked.Invoke($null,$helper)
    [StardewValley.Game1]::currentLocation.NameOrUniqueName='FarmHouse'
    if ($api.ReadStatus($true)[1] -eq 'wait') {throw 'Returned to stale doorway status'}
    [StardewValley.Game1]::currentLocation.NameOrUniqueName='Farm'
    $helper.Press('F4')
    $helper.Press('F4','LeftShift')
    $ticket=(Get-HostCompanyFrame).follow.id
    [StardewValley.Game1]::currentLocation.NameOrUniqueName='FishShop'
    [IO.File]::WriteAllText($tip,"p2 door $ticket")
    $helper.UpdateTicked.Invoke($null,$helper)
    if ($api.ReadStatus($true)[1] -eq 'wait') {throw 'A farmhand on Farm cannot wait outside FishShop'}
    [StardewValley.Game1]::currentLocation.NameOrUniqueName='Farm'
    [IO.File]::WriteAllText($tip,'p2 energy')
    $helper.Press('F7')
    [StardewValley.Game1]::Message=$null
    $helper.UpdateTicked.Invoke($null,$helper)
    if ([StardewValley.Game1]::Message -or $null -ne $api.ReadStatus($true)) {throw 'Advice survived F7'}
} finally {
    [IO.File]::Delete($tip)
    [StardewValley.LocalizedContentManager]::CurrentLanguageCode='zh'
}
$helper.Press('F9','LeftControl','RightShift')
$helper.Press('F4','RightControl')
if ($helper.Suppressed -or (Get-HostCompanyFrame).follow) {throw 'Paused request accepted or retained'}
Write-Output 'Host company signals passed.'
