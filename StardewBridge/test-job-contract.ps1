param(
    [Parameter(Mandatory)][string]$Requests,
    [Parameter(Mandatory)][string]$Receipts
)
$ErrorActionPreference = 'Stop'

# 编译本仓账本，模拟执行器的观测。回执及其逐格列表一律由账本生成。
$driver = @'
public static class JobContract
{
    private sealed record Inputs(JobRequest[] jobs, JobRequest peer, JobRequest harvest, JobRequest walk);
    private const long Now=1000000;

    private static JobLedger Ledger(JobRequest cmd) =>
        new(cmd.save,cmd.session,cmd.day,cmd.seat,nextSeq:cmd.seq);

    private static JobRequest Cancel(JobRequest cmd) => cmd with {
        kind="cancel", request="20000000000000000000000000000007", target=cmd.request,
        grant=null, op=null, args=null
    };

    private static object Wet(JobRequest cmd) => new {
        map="Farm", tile=cmd.args.tile, beforeSample=41, afterSample=42,
        dryBefore=true, attempted=true, actorConfirmed=true, wetAfter=true
    };

    private static JobReceipt Start(JobLedger ledger, JobRequest cmd)
    {
        var accepted=ledger.Receive(cmd,Now);
        if (!ledger.TryStart(cmd)) throw new Exception($"Start failed: {cmd.request} {accepted.reason}");
        return accepted;
    }

    private static JobReceipt RunOne(JobRequest cmd, object facts, string status="completed", string outcome="done")
    {
        var ledger=Ledger(cmd);
        Start(ledger,cmd);
        return ledger.Finish(cmd,status,"observation",outcome,facts);
    }

    public static string Run(string requests)
    {
        var input=JsonSerializer.Deserialize<Inputs>(requests);
        var jobs=input.jobs;
        var copies=JsonSerializer.Deserialize<Inputs>(requests).jobs;
        var a=jobs[0];
        var b=jobs[1];
        var ledger=Ledger(a);
        var accepted=new List<JobReceipt>();
        var running=new List<JobReceipt>();
        var redelivered=new List<JobReceipt>();
        for (int i=0; i<jobs.Length; i++)
        {
            var cmd=jobs[i];
            var tile=cmd.args.tile;
            accepted.Add(Start(ledger,cmd));
            running.Add(ledger.ActiveReceipt);
            switch (i)
            {
                case 0:
                    ledger.Finish(cmd,"completed","watered","done",Wet(cmd));
                    break;
                case 1:
                    ledger.Finish(cmd,"completed","already_wet","skipped",
                        new {map="Farm",tile,beforeSample=43,dryBefore=false,attempted=false});
                    break;
                case 2:
                    ledger.Finish(cmd,"interrupted","effect_unconfirmed","unknown",
                        new {map="Farm",tile,beforeSample=44,dryBefore=true,attempted=true});
                    break;
                case 3:
                    ledger.Finish(cmd,"blocked","out_of_energy","remaining",
                        new {map="Farm",tile,beforeSample=45,dryBefore=true,attempted=false});
                    break;
            }
            redelivered.Add(ledger.Receive(copies[i],Now));
            if (ledger.TryStart(copies[i])) throw new Exception("Duplicate execution");
        }

        var first=Ledger(a);
        first.Receive(a,Now);
        var beforeStart=first.Receive(Cancel(a),Now);
        if (first.TryStart(a)) throw new Exception("Started after cancellation");
        var neverStartedLate=first.Finish(a,"completed","watered","done",Wet(a));
        var neverStartedReplay=first.Receive(copies[0],Now);

        var second=Ledger(a);
        Start(second,a);
        var stopped=second.Receive(Cancel(a),Now);
        Start(second,b);
        var late=second.Finish(a,"completed","watered","done",Wet(a));
        var lateReplay=second.Receive(copies[0],Now);

        // 给同格的 p3 一份完整的直接观测，再分别试缺后验、重发缓存和误用 p3 的后验。
        var target=jobs[2];
        var other=input.peer;
        var fresh=new {map="Farm",tile=other.args.tile,other.seat,other.farmer,beforeSample=44,afterSample=46,
                       attempted=true,dryBefore=true,wetAfter=true,actorConfirmed=true};
        var missing=RunOne(target,new {map="Farm",tile=target.args.tile,beforeSample=44,attempted=true,
                                       dryBefore=true,actorConfirmed=true});
        var stale=RunOne(target,new {map="Farm",tile=target.args.tile,beforeSample=44,afterSample=44,
                                     attempted=true,dryBefore=true,wetAfter=true,actorConfirmed=true});
        var harvest=RunOne(input.harvest,new {map="Farm",tile=input.harvest.args.tile,beforeSample=54,afterSample=55,
            attempted=true,actorConfirmed=true,readyBefore=true,readyAfter=false,itemId="(O)258",itemDelta=3});
        var arrived=RunOne(input.walk,new {map="Farm",tile=input.walk.args.tile,beforeSample=56,afterSample=57,
                                           actorConfirmed=true});
        var interrupted=RunOne(input.walk,new {map="Farm",tile=new[]{7,9},beforeSample=56,afterSample=57,
                                               actorConfirmed=true},"interrupted","unknown");
        return JsonSerializer.Serialize(new {
            accepted, running, batch=ledger.Receipts, redelivered, expired=Ledger(a).Receive(a,a.expires),
            beforeStart, neverStartedLate, neverStartedReplay, stopped, late, lateReplay, following=second.ActiveReceipt,
            missing, stale, peer=RunOne(other,fresh), foreign=RunOne(target,fresh), harvest, arrived, interrupted
        });
    }
}
'@
$source = [IO.File]::ReadAllText((Join-Path $PSScriptRoot 'JobLedger.cs'))
Add-Type -TypeDefinition ($source + [Environment]::NewLine + $driver)
$json = [StardewBridge.JobContract]::Run([IO.File]::ReadAllText($Requests))
[IO.File]::WriteAllText($Receipts, $json)
