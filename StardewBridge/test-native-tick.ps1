$ErrorActionPreference='Stop'
$root=Join-Path ([IO.Path]::GetTempPath()) ('native-tick-'+[guid]::NewGuid().ToString('N'))
[void][IO.Directory]::CreateDirectory($root)
try {
    $source=[IO.File]::ReadAllText((Join-Path $PSScriptRoot 'ModEntry.cs'))
    $start=$source.IndexOf('internal sealed class NativeWork')
    if($start -lt 0){ throw 'No per-screen native dispatcher for the game loop' }
    $work='using System; using System.Collections.Generic; using System.Text.Json; using System.IO; namespace StardewBridge; ' + $source.Substring($start)
    [IO.File]::WriteAllText("$root/Work.cs",$work)
    $cases=@'
using System;
using System.Collections.Generic;
using System.Text.Json;
using System.IO;
namespace StardewBridge;

internal sealed class SeatBinding { public bool Bound=true; }
internal class SeatWalk : IJobAction {
    public static int Inputs, Held;
    public static bool Fault;
    public string Status {get;protected set;}="running";
    public string Reason {get;protected set;}="moving";
    public object Evidence {get;protected set;}
    public (int X,int Y)? NextTile => (1,2);
    public SeatWalk(SeatBinding b,JobLedger l,JobRequest cmd,long sample,long deadline,Func<int,int,bool> reserved=null){}
    public void Stop(){ ReleaseFrame(); if(Status=="running") Status="cancelled"; }
    public virtual void ReleaseFrame()=>Held=0;
    public string Tick(long sample,long now){
        Inputs++; Held++;
        if(Fault)throw new InvalidOperationException("input fault");
        return Status;
    }
}
internal class FieldWork:SeatWalk,IJobAction {
    public string Outcome {get;private set;}="unknown";
    public FieldWork(SeatBinding b,JobLedger l,JobRequest cmd,long sample,long deadline,int[] plot, Func<int,int,bool> reserved=null)
        :base(b,l,cmd,sample,deadline,reserved){}
    public override void ReleaseFrame(){
        base.ReleaseFrame();
        if(Status=="running"){
            Status="completed"; Reason="watered"; Outcome="done";
            Evidence=new { map="Farm",tile=new[]{3,7},beforeSample=1,afterSample=2,actorConfirmed=true };
        }
    }
}

public static class FrameCases {
    static int checks;
    static void Check(bool ok,string name){if(!ok)throw new Exception(name);checks++;}
    public static int Run(string path){
        var manual=new Dictionary<string,int>();
        var ledger=new JobLedger("save","session",0,"p2");
        var binding=new SeatBinding();
        NativeWork Start()=>new(binding,new JobInbox(ledger,"p2","-12",new[]{1,1,7,7}),manual,
            (cmd,s,d,row)=>cmd.op switch {
                "walk" or "travel" or "bedtime"=>new SeatWalk(binding,ledger,cmd,s,d),
                "water"=>new FieldWork(binding,ledger,cmd,s,d,new[]{1,1,7,7}),
                _=>null
            });
        var work=Start();
        long sample=0;
        void Step(JsonElement? row=null,bool enabled=true,bool free=true,bool buttons=false,int day=0,string round="r"){
            work.Tick(row,++sample,1000,sample*16,round,day,"Farm",enabled,free,buttons);
        }
        JsonElement Send(string op="walk",object team=null,string target=null){
            string id=Guid.NewGuid().ToString("N");
            string grant=target!=null ? "" : work.Inbox.Grants[op];
            return JsonSerializer.SerializeToElement(new{v=1,kind=target==null?"job":"cancel",seat="p2",farmer="-12",
                seq=ledger.NextSeq,request=id,op,session="session",save="save",day=0,routine="r",
                manual=manual.GetValueOrDefault("p2"),grant,expires=7000,args=new{map="Farm",owner="p2",tile=new[]{3,7}},team,target});
        }
        void Begin(object team=null){
            Step(); Step(Send(team:team)); Step();
            Check(ledger.ActiveReceipt?.status=="running" && SeatWalk.Held==1,"one input per frame");
            work.ReleaseFrame();Check(SeatWalk.Held==0,"release after tick");
        }
        Step();
        File.WriteAllText(path,"{\"id\":\"button\"}");
        Check(NativeWork.Take(path)==null && File.Exists(path),"leave buttons to original confirmation");
        File.WriteAllText(path,new string('x',8193));
        Check(NativeWork.Take(path)==null && !File.Exists(path),"bounded mailbox");
        File.WriteAllText(path,Send().GetRawText());
        Step(NativeWork.Take(path),buttons:true);
        Check(ledger.Active==null && ledger.Receipts[^1].reason=="button_busy" && !File.Exists(path),"busy legacy input");
        Begin();
        int n=SeatWalk.Inputs;
        Step(Send(target:ledger.Active.request)); Step();
        Check(SeatWalk.Inputs==n && !work.Busy,"cancel before next key");
        foreach(var why in new[]{"f7","paused","focus","day","title","routine","disconnect","manual"}){
            Begin(); n=SeatWalk.Inputs;
            var replay=ledger.Active;
            if(why=="day") Step(day:1);
            else if(why=="routine") Step(round:"changed");
            else if(why=="focus" || why=="paused") Step(enabled:false);
            else if(why=="manual") {manual["p2"]=manual.GetValueOrDefault("p2")+1;Step();}
            else if(why=="disconnect"){binding.Bound=false;Step();binding=new();work=Start();}
            else work.Stop(why);
            Step(); Step(JsonSerializer.SerializeToElement(replay));
            Check(!work.Busy && SeatWalk.Inputs==n && ledger.Find(replay.request).status=="cancelled",why+" stays stopped");
        }
        Begin(new{p2=manual["p2"],p3=0});
        manual["p4"]=1;Step();work.ReleaseFrame();
        Check(work.Busy,"unrelated team survives");
        n=SeatWalk.Inputs;manual["p3"]=1;Step();
        Check(!work.Busy && SeatWalk.Inputs==n,"team takeover");
        Step();Step(Send(team:new{p2=manual["p2"],p3=0}));Step();
        Check(!work.Busy && SeatWalk.Inputs==n,"late team grant");
        Step();Step(Send("water"));Step();work.ReleaseFrame();work.Stop("f7");
        Check(!work.Busy && ledger.Receipts[^1].done.Length==1,"effect observed before stop is kept");
        Step();Step(Send());SeatWalk.Fault=true;
        try{Step();throw new Exception("expected fault");}catch(InvalidOperationException){}
        SeatWalk.Fault=false;
        Check(!work.Busy && SeatWalk.Held==0,"exception releases input");
        Step();Step(Send("sow"));Step();
        Check(!work.Busy && ledger.Receipts[^1].reason=="unavailable","never fall through to another action");
        Step();Step(Send("travel"));
        work.Tick(null,++sample,1000,sample*16,"r",0,"Town",true,false,false);
        Check(work.Busy,"travel retains the request across maps");
        work.ReleaseFrame();
        work.Tick(null,++sample,1000,sample*16,"r",0,"Town",true,false,false,sleep:true);
        Check(!work.Busy && SeatWalk.Held==0,"host bedtime interrupts route");
        return checks;
    }
}
'@
    [IO.File]::WriteAllText("$root/Cases.cs",$cases)
    Add-Type -Path @("$root/Work.cs","$root/Cases.cs","$PSScriptRoot/IJobAction.cs","$PSScriptRoot/JobLedger.cs","$PSScriptRoot/JobInbox.cs")
    $count=[StardewBridge.FrameCases]::Run("$root/test.action")
    "Passed $count per-screen dispatch checks."
} finally {
    foreach ($name in 'test.action','Work.cs','Cases.cs') {
        $file=Join-Path $root $name
        if(Test-Path -LiteralPath $file){Remove-Item -LiteralPath $file}
    }
    [IO.Directory]::Delete($root)
}
