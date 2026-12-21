$ErrorActionPreference='Stop'
# 用两份原生账本和模拟移动回执核对主屏短消息，不启动游戏。
$cases=@'
using System;
using System.Text.Json;
namespace StardewBridge;

public static class OutingNoteChecks
{
    const string Id="0123456789abcdef0123456789abcdef";
    static readonly int[] Entry={6,4}, Side={6,5}, Origin={1,2}, Other={9,8};
    static JsonElement Tag(string step,string id=Id,string destination="Forest",string guest="p3") =>
        JsonSerializer.SerializeToElement(new {outing=new {id,leader="p2",guest,destination,step}});

    sealed class Pair
    {
        public OutingNote Note=new();
        public JobLedger A=new("farm","session",2,"p2"), B=new("farm","session",2,"p3");
        public JobRequest Start(string step,int[] tile=null,bool track=true,string routine="r",string farmer=null,
                                string place="Forest")
        {
            bool second=step is "join" or "greetB" or "backB";
            string seat=second ? "p3" : "p2";
            var ledger=second ? B : A;
            var map=step.StartsWith("back") ? "Farm" : place;
            var op=step switch {"aside"=>"walk","greetA" or "greetB"=>"emote",_=>"travel"};
            JsonElement? data=step=="lead" ? JsonSerializer.SerializeToElement(new {enterOnly=true}) :
                op=="emote" ? JsonSerializer.SerializeToElement(new {text="hi"}) : null;
            var at=tile ?? (step switch {"lead" or "backA"=>Origin, "backB"=>Other,
                "aside" or "greetA"=>Side, _=>Entry});
            var job=new JobRequest(1,"job","farm","session",2,routine,seat,farmer??(second?"-202":"-201"),0,
                ledger.NextSeq,Guid.NewGuid().ToString("N"),"grant",1000,op,new JobArgs(seat,map,at,data));
            if(ledger.Receive(job,1).status!="accepted" || !ledger.TryStart(job)) throw new Exception("dispatch");
            string verb=step.StartsWith("back")?"return":op=="emote"?"greet":step;
            if(track) Note.Track(ledger,job,Tag(verb,destination:place),10);
            return job;
        }
        public JobReceipt Finish(JobRequest job,bool blocked=false,int[] aside=null)
        {
            var ledger=job.seat=="p2" ? A : B;
            object facts=job.op=="travel" && job.args.data.HasValue ?
                new {map=job.args.map,tile=Origin,actualTile=Entry,stepAside=aside??Side,enterOnly=true,
                     beforeSample=1,afterSample=2,actorConfirmed=true,ready=true} :
                new {map=job.args.map,tile=job.args.tile,beforeSample=1,afterSample=2,actorConfirmed=true,ready=true};
            return blocked ? ledger.Finish(job,"blocked","no_path","unknown",null) :
                ledger.Finish(job,"completed","arrived","done",facts);
        }
        public string Read(bool zh=true,long time=10) => Note.Read(time,zh) ?? "";
        public void Go(params string[] steps)
        {
            foreach(var step in steps) Finish(Start(step));
        }
    }

    public static int Run()
    {
        int count=0;
        void Check(bool ok,string why) { if(!ok) throw new Exception(why); count++; }
        var p=new Pair();
        Check(p.Note.Read(0,true)==null,"empty");
        var first=p.Start("lead",track:false);
        foreach(var row in new[]{default(JsonElement), JsonSerializer.SerializeToElement(new {outing=42}),
            Tag("join"),Tag("lead",guest:"p2"),Tag("lead",destination:"Town"),Tag("lead",guest:"p9"),
            Tag("lead",id:"no"),Tag("lead",id:Id.ToUpperInvariant()),Tag("lead",destination:"Player text")})
        {
            p.Note.Track(p.A,first,row,10);
            Check(p.Read()=="","reject malformed or mismatched tag");
        }
        p.Note.Track(p.B,first,Tag("lead"),10);
        Check(p.Read()=="","unowned command");
        p.Note.Track(p.A,first,Tag("lead"),10);
        Check(p.Read().Contains("森林") && p.Read(false).Contains("P2"),"first departure");
        p.Finish(first);
        p.Go("aside");
        Check(p.Read().Contains("等"),"stepped aside");
        var join=p.Start("join");
        Check(!p.Read().Contains("会合"),"no meeting before guest arrives");
        p.Finish(join);
        Check(p.Read().Contains("会合") && p.Read(false).Contains("met in the forest"),"confirmed meeting");
        Check(p.Note.Read(10,true, s=>s=="p2"?"小禾":"贝贝")=="小禾 和 贝贝 在森林会合","show local names");
        Check(p.Note.Read(10,false,s=>s=="p2"?"Ash":null)==null,"hide when the guest is no longer confirmed");
        p.Go("greetA");
        p.Finish(p.Start("greetB"),true);
        Check(p.Read().Contains("会合"),"optional greeting refusal");
        var guestHome=p.Start("backB");
        Check(p.Read().Contains("P3") && p.Read().Contains("返"),"first return");
        p.Finish(guestHome);
        Check(!p.Read().Contains("都已") && p.Read().Contains("P3"),"one back");
        var hostHome=p.Start("backA");
        Check(p.Read().Contains("P2") && !p.Read().Contains("都已"),"second return pending");
        p.Finish(hostHome);
        Check(p.Read().Contains("都已回到农场") && p.Read(false).Contains("back"),"verified pair back");
        Check(p.Read(time:30000)=="","result expires");
        p.Note.Track(p.A,first,Tag("lead"),30001);
        Check(p.Read(time:30001)=="","late duplicate");
        p=new Pair();
        p.Go("lead","aside","join","backB","backA");
        Check(p.Read().Contains("都已回到农场"),"HUD not open between commands");
        p=new Pair();
        p.Go("lead","backA");
        Check(p.Read().Contains("P2") && !p.Read().Contains("都已"),"guest stayed behind");
        p=new Pair();
        p.Go("lead","aside","join");
        p.Finish(p.Start("backB"),true);
        p.Go("backA");
        Check(!p.Read().Contains("都已"),"blocked guest return");
        p=new Pair();
        p.Go("lead","aside","join","backB");
        var stop=p.Start("backA");
        p.A.Stop(stop,"released");
        p.Finish(stop);
        Check(!p.Read().Contains("都已"),"late evidence after cancellation");
        p=new Pair();
        p.Go("lead");
        p.Finish(p.Start("aside",tile:new[]{5,4}));
        p.Go("join");
        Check(!p.Read().Contains("会合"),"must follow the offered side tile");
        p=new Pair();
        p.Finish(p.Start("lead"),aside:new[]{9,4});
        p.Finish(p.Start("aside",tile:new[]{9,4}));
        p.Go("join");
        Check(!p.Read().Contains("会合"),"side must be adjacent");
        p=new Pair();
        p.Go("lead","aside");
        p.Finish(p.Start("join",tile:Side));
        Check(!p.Read().Contains("会合"),"guest must reach original landing");
        foreach(var which in new[]{"routine","farmer","ticket","unrelated"})
        {
            p=new Pair();
            p.Go("lead","aside");
            join=p.Start("join",routine:which=="routine"?"other":"r",farmer:which=="farmer"?"-201":"-202",
                         track:which!="ticket");
            if(which=="ticket") p.Note.Track(p.B,join,Tag("join",id:new string('a',32)),10);
            if(which=="unrelated") p.Finish(p.Start("aside",track:false));
            p.Finish(join);
            Check(!p.Read().Contains("会合"),"foreign or interrupted "+which);
        }
        p=new Pair();
        p.Go("lead","join");
        Check(!p.Read().Contains("会合"),"leader never yielded");
        p=new Pair();
        first=p.Start("lead");
        Check(p.Read(time:200000)=="","stale moving command");
        p.Note.Track(p.A,first,Tag("lead"),200001);
        Check(p.Read(time:200001)=="","repeated active command cannot refresh");
        p.Note.Track(p.A,first,Tag("lead",id:new string('b',32)),200002);
        Check(p.Read(time:200002)=="","renaming an expired active command cannot refresh it");
        p=new Pair();
        p.Go("lead","aside","join","backB");
        p.Finish(p.Start("backA",tile:Other));
        Check(!p.Read().Contains("都已"),"leader must return to the known departure tile");
        p=new Pair();
        first=p.Start("lead");
        p.A.Finish(first,"completed","arrived","done",new {map="Forest",tile=Origin,enterOnly=true,
            beforeSample=1,afterSample=2,actorConfirmed=true,ready=true});
        Check(!p.Read().Contains("等"),"entry must include the actual landing");
        p=new Pair();
        p.Go("lead","aside","join","backB");
        hostHome=p.Start("backA");
        p.A.Finish(hostHome,"completed","arrived","done",new {map="Farm",tile=Origin,enterOnly=true,actualTile=Other,
            beforeSample=1,afterSample=2,actorConfirmed=true,ready=true});
        Check(!p.Read().Contains("都已"),"a map-only receipt cannot confirm a return to a specific tile");
        foreach(var (where,phrase) in new[]{("BusStop","at the bus stop"),("Town","in town")})
        {
            p=new Pair();
            p.Start("lead",place:where);
            Check(p.Read(false)=="P2 will meet P3 "+phrase,"localized destinations");
        }
        p=new Pair();
        foreach(var step in new[]{"lead","aside","join"}) p.Finish(p.Start(step,place:"Saloon"));
        Check(p.Read()=="P2 和 P3 在酒吧会合" && p.Read(false)=="P2 and P3 met at the saloon","saloon meeting");
        p=new Pair();
        p.Start("lead",place:"SeedShop");
        Check(p.Read()=="","shopping is outside the outing list");
        return count;
    }
}
'@
$trees = foreach ($name in 'JobLedger.cs','OutingNote.cs') {
    [Microsoft.CodeAnalysis.CSharp.CSharpSyntaxTree]::ParseText([IO.File]::ReadAllText((Join-Path $PSScriptRoot $name)))
}
$trees += [Microsoft.CodeAnalysis.CSharp.CSharpSyntaxTree]::ParseText($cases)
$refs = foreach ($name in 'System.Private.CoreLib','netstandard','mscorlib','System.Runtime','System.Collections','System.Text.Json','System.Memory') {
    [Microsoft.CodeAnalysis.MetadataReference]::CreateFromFile((Join-Path $PSHOME "$name.dll"))
}
$opts=[Microsoft.CodeAnalysis.CSharp.CSharpCompilationOptions]::new([Microsoft.CodeAnalysis.OutputKind]::DynamicallyLinkedLibrary)
$build=[Microsoft.CodeAnalysis.CSharp.CSharpCompilation]::Create('OutingNoteChecks',
    [Microsoft.CodeAnalysis.SyntaxTree[]]$trees,[Microsoft.CodeAnalysis.MetadataReference[]]$refs,$opts)
$stream=[IO.MemoryStream]::new()
$result=$build.Emit($stream)
if (!$result.Success) { throw (($result.Diagnostics | Where-Object Severity -eq Error) -join [Environment]::NewLine) }
$checks=[Reflection.Assembly]::Load($stream.ToArray()).GetType('StardewBridge.OutingNoteChecks')
Write-Output "Passed $($checks::Run()) outing note checks."
