$ErrorActionPreference='Stop'
# 真实账本和显示逻辑，离线模拟原单及执行器回执。
$cases=@'
using System;
using System.Text.Json;
namespace StardewBridge;

public static class CrewActivityChecks
{
    public static int Run()
    {
        int checks=0;
        void Check(bool ok,string reason) { if (!ok) throw new Exception(reason); checks++; }
        const string me="-201", other="-205";
        var ledger=new JobLedger("farm","session",4,"p2",historyLimit:2);
        JobRequest Order(string op, string actor=me, string map="Farm")
        {
            var args=new JobArgs("p2",map,new[]{5,7},op=="sow" ?
                JsonSerializer.SerializeToElement(new {seedId="472",slot=1,stamp="actual"}) : null);
            return new JobRequest(1,"job","farm","session",4,"round","p2",actor,0,ledger.NextSeq,
                Guid.NewGuid().ToString("N"),"permit",1000,op,args);
        }
        JobRequest Start(string op, string actor=me, string map="Farm")
        {
            var cmd=Order(op,actor,map);
            if (ledger.Receive(cmd,1).status!="accepted" || !ledger.TryStart(cmd)) throw new Exception("dispatch");
            return cmd;
        }
        string Show(bool zh=false,string actor=me,string map="Farm")=>CrewActivity.Describe(ledger,actor,map,zh);
        string[] Status(bool zh=false,string actor=me,string role=null,string hint=null)=>
            CrewActivity.Status("p2",ledger,actor,"Farm",zh,role,hint);
        object Wet(JobRequest cmd,bool wet=true,string who=me)=>new {map="Farm",tile=cmd.args.tile,
            beforeSample=4,afterSample=5,farmer=who,actorConfirmed=true,attempted=true,dryBefore=true,wetAfter=wet};
        object Crop(int delta)=>new {map="Farm",tile=new[]{5,7},beforeSample=6,afterSample=7,
            actorConfirmed=true,attempted=true,readyBefore=true,readyAfter=false,itemId="(O)24",itemDelta=delta};
        object Seed(string stamp)=>new {map="Farm",tile=new[]{5,7},beforeSample=8,afterSample=9,
            actorConfirmed=true,attempted=true,seedId="472",itemId="(O)472",slot=1,stamp,
            occupiedBefore=false,cropBefore=(string)null,cropAfter="472",itemDelta=-1,stackBefore=2,stackAfter=1};
        void Done(JobRequest cmd,object facts)=>ledger.Finish(cmd,"completed","test","done",facts);

        Check(Show()=="Farm" && Show(true)=="农场","initial location");
        const string home="FarmHouse79ba7c5b-6d72-4ad0-9871-0744d6cd5014";
        Check(Show(true,map:home)=="小屋" && Show(map:home)=="Cabin" && Show(map:"FarmHouse")=="Farmhouse" &&
              Show(map:"FarmHousePrivate")=="Location unknown","native cabin names, without exposing location IDs");
        Check(Status()[1]=="idle" && Status()[3]=="Farm" && Status(actor:null)==null,"idle status");
        foreach(var (code,kind) in new[]{("water","empty"),("energy","tired"),("bag","full"),("gate","blocked"),
            ("path","blocked"),("door","wait"),("secret","idle")})
        {
            var zh=Status(true,hint:code);
            var en=Status(hint:code);
            Check(en.Length==4 && en[0]=="p2" && en[1]==kind && zh[1]==kind && zh[2].Length is >=2 and <=3 &&
                en[2].Length is >0 and <=8 && en[3]!=zh[3] && !en[3].Contains("secret"),"localized hint "+code);
        }
        foreach(var (op,kind) in new[]{("water","water"),("harvest","harvest"),("sow","sow"),("fish","fish"),
            ("travel","walk"),("walk","walk"),("feed","work"),("refill","work")})
        {
            var job=Start(op);
            var status=Status(hint:"bag");
            Check(status[1]==kind && status[3]==Show() && Status(true)[3]==Show(true) &&
                Status(actor:other)[1]=="idle","live job wins over advice "+op);
            if(op=="walk") foreach(var role in new[]{"follow","return","help"})
                Check(Status(role:role)[1]==role && Status(role:role)[3]!=Show(),"bound "+role);
            ledger.Stop(job,"check");
        }
        Check(Show(actor:null)==null && Show(actor:"")==null,"no unbound activity");
        var first=Start("water");
        Check(Show().Contains("Watering") && Show(true).Contains("浇水"),"live activity in both languages");
        Check(Show(actor:other)=="Farm","do not leak a previous actor's work");
        Done(first,Wet(first));
        Check(Show()=="Farm · 1 watered" && Show(true)=="农场 · 已浇 1 格","credit on completion only");
        Check(Status()[1]=="done" && Status()[2]=="Watered" && Status()[3]=="Farm · 1 watered" && Status(actor:other)[1]=="idle" &&
              Status(hint:"energy")[1]=="tired","verified credit, specific actor, fresh advice first");
        Done(first,Wet(first));
        ledger.Receive(first,1);
        Check(ledger.FieldCounts(me)==(1,0,0),"terminal replay is not another tile");
        var skipped=Start("water");
        ledger.Finish(skipped,"completed","already_wet","skipped",
            new {map="Farm",tile=skipped.args.tile,beforeSample=1,dryBefore=false,attempted=false});
        var cancelled=Start("water");
        ledger.Stop(cancelled,"manual");
        Done(cancelled,Wet(cancelled));
        Check(ledger.Find(cancelled.request).status=="cancelled" && ledger.FieldCounts(me)==(1,0,0),
              "neither a skip nor late cancellation counts");
        Check(ledger.Receive(first,1).reason=="old_seq","original has left the history");
        Done(first,Wet(first));
        Check(ledger.FieldCounts(me)==(1,0,0),"totals survive receipt eviction and stale replay");
        var blocked=Start("harvest");
        ledger.Finish(blocked,"blocked","full","remaining",new {map="Farm",beforeSample=10,attempted=false});
        var falseWater=Start("water");
        Done(falseWater,Wet(falseWater,false));
        var wrongActor=Start("water");
        Done(wrongActor,Wet(wrongActor,who:other));
        Done(Start("harvest"),Crop(0));
        Done(Start("sow"),Seed("different"));
        Check(ledger.FieldCounts(me)==(1,0,0),"blocked, foreign and unsupported effects do not count");
        Done(Start("harvest"),Crop(3));
        Check(ledger.FieldCounts(me)==(1,1,0),"multi-drop harvest is one tile");
        Done(Start("sow"),Seed("actual"));
        Check(ledger.FieldCounts(me)==(1,1,1) && Show(true).Contains("播"),"three verified kinds");
        Check(Status(true)[2]=="进度" && Status()[3]==Show(),"mixed progress does not claim the whole field is done");
        var unknown=Start("water");
        ledger.Finish(unknown,"unknown","unclear","unknown",null);
        Check(ledger.FieldCounts(me)==(1,1,1),"await evidence");
        var peer=Start("water",other);
        Done(unknown,Wet(unknown));
        Done(unknown,Wet(unknown));
        Check(ledger.Owns(peer) && ledger.FieldCounts(me)==(2,1,1),"late completion once and no interference");
        Done(peer,Wet(peer,who:other));
        Check(ledger.FieldCounts(other)==(1,0,0) && ledger.FieldCounts(me)==(2,1,1),"separate farmers");
        Check(Show(actor:other)=="Farm · 1 watered","switching back keeps that farmer's totals");
        Check(new JobLedger("farm","session2",5,"p2").FieldCounts(me)==(0,0,0),"new day starts empty");
        Check(Show(map:"Cabin_secret").Contains("Cabin") && !Show(map:"Cabin_secret").Contains("secret"),
              "do not expose map identity");
        Check(!Show(map:"private_place").Contains("private_place") && Show(map:"Town").Length<=32,"short idle display");
        var trip=Start("travel",map:"Forest");
        Check(Show().Contains("Forest") && Show(true).Contains("森林"),"use actual destination");
        ledger.Stop(trip,"manual");
        var unknownTrip=Start("travel",map:"mod-private-123");
        Check(!Show().Contains("mod-private") && !Show(true).Contains("123"),"unknown destination stays private");
        ledger.Stop(unknownTrip,"manual");
        var rejected=Order("player-supplied-text");
        Check(ledger.Receive(rejected,1).status=="rejected" && !Show().Contains(rejected.op),"no raw op");
        return checks;
    }
}
'@
$file=Join-Path ([IO.Path]::GetTempPath()) ("crew-activity-"+[Guid]::NewGuid().ToString("N")+".cs")
try {
    [IO.File]::WriteAllText($file,$cases)
    Add-Type -Path @($file, "$PSScriptRoot/JobLedger.cs", "$PSScriptRoot/CrewActivity.cs")
    $count=[StardewBridge.CrewActivityChecks]::Run()
    "Passed $count crew activity checks."
} finally {
    Remove-Item -LiteralPath $file
}
