# 先构建两个模组。离线读取已编译的接口，把控制器的模拟原单交给真实账本和动态提示，不启动游戏。
$ErrorActionPreference='Stop'
$root=Split-Path -Parent $PSScriptRoot
$bridge = [Reflection.Assembly]::LoadFrom((Join-Path $PSScriptRoot 'dist/StardewBridge/StardewBridge.dll'))
$hostView = [Reflection.Assembly]::LoadFrom((Join-Path $root 'HostView/HostView.dll'))
$api=$bridge.GetType('StardewBridge.LocalJoin',$true)
foreach ($interface in 'ISeatApi','ICrewApi','ICrewStatusApi','ICrewJournalApi') {
    foreach ($m in $hostView.GetType("StardewTrio.HostView.$interface",$true).GetMethods()) {
        if ($api.GetMethod($m.Name).ToString() -ne $m.ToString()) {throw "Host View API mismatch: $m"}
    }
}
Push-Location -LiteralPath $root
try {
$trace = @'
import json
from test_farm_cooperation import Cooperation
case=Cooperation('test_outing_meet_then_verify_each_return_and_leave_one_report')
result=case.run()
assert result.wasSuccessful(), (result.errors,result.failures)
receipts={r["request"]:r for s in case.rows.values() for r in s["receipts"]}
for job in case.jobs:
    print(json.dumps([job,receipts[job["request"]]["evidence"]]))
'@ | python -B -X utf8 -
if ($LASTEXITCODE -or $trace.Count -ne 7) {throw 'Missing offline outing trace'}
} finally { Pop-Location }
$note=[Activator]::CreateInstance($bridge.GetType('StardewBridge.OutingNote',$true))
$books=@{}
$clock=0L
$names=[Func[string,string]]{param($seat) if($seat -eq 'p2'){'Ash'}else{'Ember'}}
$phases='在森林等','在森林等','在森林会合','在森林会合','在森林会合','Ember 已回到农场','都已回到农场'
$index=0
foreach ($line in $trace) {
    $payload=[Text.Json.JsonDocument]::Parse([string]$line)
    $row=$payload.RootElement[0]
    $job=[Text.Json.JsonSerializer]::Deserialize($row.GetRawText(),$bridge.GetType('StardewBridge.JobRequest',$true),[Text.Json.JsonSerializerOptions]::Default)
    if (!$books[$job.seat]) {
        $books[$job.seat]=[Activator]::CreateInstance($bridge.GetType('StardewBridge.JobLedger',$true),
             [object[]]@($job.save,$job.session,$job.day,$job.seat,32,1L))
    }
    $book=$books[$job.seat]
    if ($book.Receive($job,1000000L,[NullString]::Value).status -ne 'accepted' -or !$book.TryStart($job)) {
        throw "Not accepted: $($job.seat) $($job.op)"
    }
    $clock+=100L
    $note.Track($book,$job,$row,$clock)
    $before=$note.Read($clock,$false,$names)
    $receipt=$book.Finish($job,'completed','done','done',$payload.RootElement[1])
    if ($receipt.status -ne 'completed') {throw "Receipt mismatch: $($job.op)"}
    $after=$note.Read($clock+1L,$true,$names)
    if (!$before -or !$after -or !$after.Contains($phases[$index])) {throw "Unexpected HUD update: $($job.op) $after"}
    $index++
    "$($job.seat) $($job.op) $before   ->   $after"
    $payload.Dispose()
}
if ($after -notmatch '都已回到农场' -or $note.Read($clock+2L,$false,$names) -notmatch 'are back on the farm') {throw 'Return mismatch'}
