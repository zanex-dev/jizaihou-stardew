$ErrorActionPreference = 'Stop'
# 直接使用桥接账本。模拟副屏接单、主屏按时间读取提示，全程不启动游戏。
$cases = @'
using System;
using System.Text.Json;
namespace StardewBridge;

public static class HelpFeedbackChecks
{
    public static int Run()
    {
        int count=0;
        void Check(bool ok,string why) { if(!ok) throw new Exception(why); count++; }
        const string id="123", name="Alex";
        var ledger=new JobLedger("farm","session",1,"p2");
        var row=JsonSerializer.SerializeToElement(new {helpId=id});
        HelpFeedback New(string to=null)=>new(id,to,"Town",6,4);
        JobRequest Start(string op="walk",int x=5,string map="Town",string ticket=null)
        {
            var args=new JobArgs("p2",map,new[]{x,4},ticket==null ? null :
                JsonSerializer.SerializeToElement(new {ticket,text="hi"}));
            var cmd=new JobRequest(1,"job","farm","session",1,"r","p2","-201",0,ledger.NextSeq,
                Guid.NewGuid().ToString("N"),"grant",1000,op,args);
            if(ledger.Receive(cmd,1).status!="accepted" || !ledger.TryStart(cmd)) throw new Exception("dispatch");
            return cmd;
        }
        void Arrive(JobRequest cmd, int x=5) => ledger.Finish(cmd,"completed","arrived","done",
            new {map="Town",tile=new[]{x,4},beforeSample=1,afterSample=2,actorConfirmed=true,ready=true,emote="hi"});
        Check(HelpFeedback.Request(name,true).Contains(name) && HelpFeedback.Request(null,false).Contains("help"),
              "the initial request follows the game language");
        var trip=New();
        var travel=Start("travel");
        trip.Track(ledger,travel,row,name);
        Check(trip.OnTheWay(ledger,"-201") && !trip.OnTheWay(ledger,"-202"),"HUD only shows the assigned helper");
        Check(trip.Poll(0,false)=="Alex is on the way.", "one moving notice");
        Check(trip.Poll(10,false)==null, "no duplicate while walking");
        ledger.Finish(travel,"blocked","no_path","unknown",null);
        Check(!trip.OnTheWay(ledger,"-201"),"HUD does not describe a stopped trip as moving");
        Check(trip.Poll(150,false)==null && trip.Poll(1200,false)==null, "allow another stand after warp");
        var walk=Start("walk",7);
        trip.Track(ledger,walk,row,name);
        Check(trip.Poll(1350,false)==null, "no duplicate on reroute");
        Arrive(walk,7);
        Check(!trip.OnTheWay(ledger,"-201"),"completed approach is no longer on the way");
        Check(trip.Poll(1650,false)=="Alex reached the meeting spot.", "arrived at the new stand");
        Check(trip.Poll(1800,false)==null, "no repeated arrival");
        var hello=Start("emote",7,ticket:id);
        trip.Track(ledger,hello,row,name);
        Arrive(hello,7);
        Check(trip.Poll(2000,false)==null, "a greeting after arrival is not another arrival");
        var nearby=New("p2");
        hello=Start("emote",ticket:id);
        nearby.Track(ledger,hello,JsonSerializer.SerializeToElement(new {}),name);
        Check(nearby.Poll(0,true)==null, "no walking message while already nearby");
        Arrive(hello);
        Check(nearby.Poll(100,true)=="Alex 已到求助点。", "greeting at the spot");
        foreach(var (to,op,x,map,tag,ticket) in new (string,string,int,string,string,string)[] {
            ("p3","walk",5,"Town",id,null), (null,"travel",8,"Town",id,null),
            (null,"walk",5,"Farm",id,null), (null,"walk",5,"Town",null,null),
            (null,"walk",5,"Town","old",null), (null,"say",5,"Town",id,id),
            (null,"emote",5,"Town",id,"pot") })
        {
            var ignore=New(to);
            var job=Start(op,x,map,ticket);
            ignore.Track(ledger,job,JsonSerializer.SerializeToElement(new {helpId=tag}),name);
            Check(ignore.Poll(0,true)==null && ignore.Seat==null,"ignore unrelated work");
            ledger.Stop(job,"cancel");
        }
        var blocked=New();
        walk=Start();
        blocked.Track(ledger,walk,row,name);
        ledger.Finish(walk,"blocked","no_path","unknown",null);
        Check(blocked.Poll(0,true)==null && blocked.Poll(3000,true).Contains("受阻"),"confirmed stalled route");
        Check(blocked.Poll(4000,true)==null,"blocked once");
        var stale=New();
        walk=Start();
        stale.Track(ledger,walk,row,name);
        Arrive(walk,9);
        Check(stale.Poll(0,true).Contains("未确认"),"wrong tile cannot produce arrival");
        var cancelled=New();
        walk=Start();
        cancelled.Track(ledger,walk,row,name);
        ledger.Stop(walk,"cancelled");
        Arrive(walk);
        Check(cancelled.Poll(200,true).Contains("中断"),"late evidence cannot replace a cancellation");
        return count;
    }
}
'@
$file = Join-Path ([IO.Path]::GetTempPath()) ("help-feedback-" + [Guid]::NewGuid().ToString("N") + ".cs")
try {
    [IO.File]::WriteAllText($file, $cases)
    Add-Type -Path @($file, "$PSScriptRoot/JobLedger.cs", "$PSScriptRoot/HelpFeedback.cs")
    $count = [StardewBridge.HelpFeedbackChecks]::Run()
    "Passed $count help feedback checks."
} finally {
    Remove-Item -LiteralPath $file
}
