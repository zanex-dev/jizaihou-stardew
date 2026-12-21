$ErrorActionPreference = 'Stop'
$sources = @((Join-Path $PSScriptRoot 'JobLedger.cs'), (Join-Path $PSScriptRoot 'JobInbox.cs'))
$checks = @'
using System;
using System.Text.Json;

namespace StardewBridge;
public static class InboxTests
{
    public static int Run()
    {
        int checks=0;
        void Check(bool ok, string name) { if(!ok) throw new Exception(name); checks++; }
        var ledger=new JobLedger("test","session",0,"p2");
        var box=new JobInbox(ledger,"p2","-202",new[]{3,7,38,37});
        long now=50000;
        box.Refresh("r",0,"Farm",now,true);
        JobRequest Job() => new JobRequest(1,"job","test","session",0,"r","p2","-202",0,ledger.NextSeq,
            Guid.NewGuid().ToString("N"),box.Grants["water"],now+7000,"water",new JobArgs("p2","Farm",new[]{3,7}));
        JobReceipt Send(JobRequest cmd,bool busy=false) =>
            box.Receive(JsonSerializer.SerializeToElement(cmd),now,busy);
        Check(!JobInbox.IsJob(JsonSerializer.SerializeToElement(new {id="foo",confirmed=true})),"ordinary button");
        Check(JobInbox.IsJob(JsonSerializer.SerializeToElement(new {kind="bad",id="foo"})),"mixed shape cannot use button");
        Check(Send(Job() with {expires=now}).reason=="expired","past deadline");
        Check(Send(Job() with {day=1}).status=="rejected","wrong day");
        Check(Send(Job() with {seat="p3"}).status=="rejected","wrong seat");
        Check(Send(Job() with {farmer="303"}).status=="rejected","replacement");
        Check(Send(Job() with {routine="old"}).status=="rejected","F7");
        Check(Send(Job() with {manual=1}).status=="rejected","manual");
        Check(Send(Job() with {grant=null}).status=="rejected","no permission");
        Check(Send(Job() with {op="harvest"}).status=="rejected","wrong grant");
        Check(Send(Job() with {args=new JobArgs("p3","Farm",new[]{3,7})}).status=="rejected","forged handoff");
        Check(Send(Job() with {args=new JobArgs("p2","Farm",new[]{39,7})}).status=="rejected","outside plot");
        Check(Send(Job() with {args=new JobArgs("p2","Town",new[]{3,7})}).status=="rejected","map changed");
        Check(Send(Job(),true).status=="rejected","button active");
        Check(ledger.Active==null,"no game action");
        var a=Job();
        Check(Send(a).status=="accepted" && ledger.TryStart(a),"start");
        Check(Send(a).status=="running" && !ledger.TryStart(a),"duplicate");
        var stop=a with {kind="cancel",request=Guid.NewGuid().ToString("N"),target=a.request,grant=null,args=null,op=null};
        Check(Send(stop,true).status=="cancelled" && !ledger.Owns(a),"cancel during busy");
        var b=Job();
        Check(Send(b).status=="accepted" && ledger.TryStart(b),"start B");
        Send(stop,true);
        Check(ledger.Owns(b),"late cancel cannot cancel B");
        ledger.Stop(b,"test");
        var stale=Job();
        box.Refresh("r",0,"Farm",now,false);
        box.Refresh("r",0,"Farm",now+1,true);
        Check(Send(stale).status=="rejected","focus lost then restored");
        var old=Job();
        now+=31000;
        Check(Send(old with { expires=now+7000 }).status=="rejected","old grant with new deadline");
        box.Refresh("r",0,"Farm",now,true);
        var bad=JsonSerializer.Serialize(Job()).Replace("\"day\":0,","");
        using var parsed=JsonDocument.Parse(bad);
        Check(box.Receive(parsed.RootElement,now,false)==null && ledger.Active==null,"missing day is not day zero");
        var noPlot=new JobInbox(ledger,"p2","-202",null);
        noPlot.Refresh("r",0,"Farm",now,true);
        Check(noPlot.Grants.ContainsKey("walk") && !noPlot.Grants.ContainsKey("water"),"no plot");
        box.Refresh("r",0,"Farm",now,true);
        var cross = Job() with {op="travel", grant=box.Grants["travel"],args=new JobArgs("p2","Town",new[]{4,9})};
        Check(Send(cross).status=="accepted","explicit travel destination");
        ledger.Stop(cross,"stop");
        JobRequest Entry(object data) => Job() with {op="travel",grant=box.Grants["travel"],
            args=new JobArgs("p2","Town",new[]{3,7},JsonSerializer.SerializeToElement(data))};
        foreach(var data in new object[]{new{},new{enterOnly=false},new{enterOnly=1},new{enterOnly=true,x=1}}) {
            Check(Send(Entry(data)).status=="rejected" && ledger.Active==null,"invalid entry payload");
        }
        var extra=Entry(new{enterOnly=true}).args.data;
        Check(Send(Job() with {args=new JobArgs("p2","Farm",new[]{3,7},extra)}).status=="rejected",
            "only travel accepts enterOnly");
        var entry=Entry(new{enterOnly=true});
        Check(Send(entry).status=="accepted","enter public map without specifying destination tile");
        ledger.Stop(entry,"stop");
        box.Refresh("r",0,"Farm",now,true,sleep:true);
        Check(box.Grants.Count==1 && box.Grants.ContainsKey("bedtime"),"only sleep");
        box.Refresh("r",0,"Farm",now,true,close:true);
        Check(box.Grants.Count==1 && box.Grants.ContainsKey("close_menu"),"only close the verified menu");
        box.Refresh("r",0,"Farm",now,true);
        Check(!box.Grants.ContainsKey("buy") && box.Grants.ContainsKey("sow"),"shop actions withheld on farm");
        var access=Job() with {op="sow", grant=box.Grants["sow"],args=new JobArgs("p2","Farm",new[]{39,7})};
        Check(Send(access).status=="rejected","planting off plot");
        var origin=Job();
        var relay=origin with {seat="p3",farmer="303",args=new JobArgs("p2","Farm",origin.args.tile,previous:origin.grant)};
        Check(box.CanRelay(relay,null,now),"unattempted, owner token still live");
        Check(Send(origin).status=="accepted" && ledger.TryStart(origin),"original farmer starts");
        Check(!box.CanRelay(relay,ledger.ActiveReceipt,now),"active action never handed over");
        var left=ledger.Finish(origin,"blocked","low","remaining",
            new {map="Farm",tile=origin.args.tile,attempted=false,beforeSample=4,dryBefore=true});
        Check(!box.CanRelay(relay,left,now),"initial grant cannot replace remaining receipt");
        relay=relay with {args=new JobArgs("p2","Farm",origin.args.tile,previous:origin.request)};
        Check(box.CanRelay(relay,left,now),"same day, unattempted");
        Check(!box.CanRelay(relay with {day=1},left,now) && !box.CanRelay(relay with {op="harvest"},left,now),
            "no cross-day or cross-action relay");
        box.Refresh("r",1,"Farm",now,true);
        Check(!box.CanRelay(relay,left,now),"owner took over");
        var shared=JsonSerializer.SerializeToElement(new { team=new {p2=0,p3=1},
            plan=new {id=Guid.NewGuid().ToString("N"),day=0,days=2,gold=100,visits=2,gifts=1} });
        var plan=RoundPlan.Read(origin,shared);
        Check(plan!=null && plan.gold==100 && plan==RoundPlan.Read(origin with {day=1},shared),"one plan across days");
        Check(RoundPlan.Read(origin with {day=2},shared)==null &&
            RoundPlan.Read(origin with {seat="p4"},shared)==null,"wrong day or team");
        var rights=new VisitAllowance(plan);
        Check(rights.Claim(0,true) && !rights.Claim(0,false) && !rights.Claim(1,true) && rights.Claim(1,false),
            "one shared visit a day and no second gift");
        Check(!rights.Claim(1,false),"no credit returned after a visit");
        return checks;
    }
}
'@
$tempFile = Join-Path ([IO.Path]::GetTempPath()) ("stardew-check-" + [guid]::NewGuid().ToString('N') + ".cs")
try {
    [IO.File]::WriteAllText($tempFile, $checks)
    Add-Type -Path ($sources + @($tempFile))
    Write-Output "$([StardewBridge.InboxTests]::Run()) checks passed."
} finally {
    [IO.File]::Delete($tempFile)
}
