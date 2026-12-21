$ErrorActionPreference = 'Stop'
# 账本不加载游戏。与 T06 一样，用 PowerShell 自带的 Roslyn 在内存里运行。
$checks = @'

public static class LedgerChecks
{
    private const string Session = "0123456789abcdef0123456789abcdef";
    private static int checks;
    private static void Check(bool ok, string name)
    {
        if (!ok) throw new Exception(name);
        checks++;
    }

    private static JobRequest Water(int seq, string seat="p2") =>
        new(1, "job", "fixture", Session, 0, "round-example", seat, seat=="p2" ? "202" : "-9100200300400500600",
            0, seq, "1"+seq.ToString("D31"), "job-grant-example", 1007000, "water",
            new JobArgs(seat, "Farm", new[]{seq-4,7}));

    private static JobRequest Cancel(JobRequest job) => job with
    {
        kind="cancel", request="2"+job.request.Substring(1), target=job.request, op=null, grant=null, args=null
    };

    private static object Wet(JobRequest job) => new {
        map="Farm", tile=job.args.tile, beforeSample=41, afterSample=42,
        dryBefore=true, attempted=true, actorConfirmed=true, wetAfter=true
    };

    private sealed class Driver
    {
        public long Now=1000000;
        public int Calls;
        public readonly JobLedger Ledger;
        public Driver(string seat="p2", int limit=8, int day=0) =>
            Ledger=new JobLedger("fixture",Session,day,seat,limit,7);

        public JobReceipt Send(JobRequest cmd, string refusal=null) => Ledger.Receive(cmd,Now,refusal);
        public void Frame(JobRequest cmd)
        {
            if (Ledger.TryStart(cmd)) Calls++;
        }
        public void Show(string step, JobReceipt result)
        {
            string owner=Ledger.Active is { } current && Ledger.Owns(current) ? current.seq.ToString() : "-";
            Console.WriteLine($"{step}: {result.seat} seq={result.seq} calls={Calls} owner={owner} " +
                $"nextSeq={Ledger.NextSeq} {result.status}/{result.reason} done={result.done.Length} " +
                $"skipped={result.skipped.Length} unknown={result.unknown.Length} remaining={result.remaining.Length}");
        }
    }

    public static int Run()
    {
        var a=Water(7);
        var b=Water(8);
        var stop=Cancel(a);
        var d=new Driver();
        var accepted=d.Send(a);
        Check(accepted.status=="accepted" && !d.Ledger.Owns(a),"accept without input");
        d.Show("01 accepted A",accepted);
        var cancelled=d.Send(stop,"busy");
        d.Frame(a);
        Check(cancelled.status=="cancelled" && cancelled.unknown.Length==1 && d.Calls==0,"stop first");
        Check(d.Send(a)==cancelled && d.Send(stop)==cancelled,"repeat stopped A");
        d.Frame(a);
        d.Ledger.Finish(a,"completed","watered","done",Wet(a));
        Check(d.Calls==0 && d.Ledger.Find(a.request).done.Length==0,"never started, no late credit");
        d.Show("02 cancel before start, redeliver A",d.Ledger.Find(a.request));

        // 同样的 A、B 另起一次实验，先让 A 真正进入执行器。
        d=new Driver(limit:2);
        var other=new Driver("p3");
        var c=Water(7,"p3");
        other.Send(c);
        other.Frame(c);
        d.Send(a);
        d.Frame(a);
        var copy=JsonSerializer.Deserialize<JobRequest>(JsonSerializer.Serialize(a));
        var pending=d.Send(copy);
        d.Frame(copy);
        Check(pending.status=="running" && d.Calls==1 && d.Ledger.Owns(a),"redelivery starts once");
        var wrong=a with {args=b.args};
        Check(d.Send(wrong).reason=="request_conflict" && !d.Ledger.Owns(wrong),"changed tile");
        Check(d.Send(a with {seq=8}).reason=="request_conflict","request precedes sequence checks");
        Check(d.Send(stop with {session="old"}).status=="rejected" &&
              d.Send(stop with {seat="p3"}).status=="rejected" && d.Ledger.Owns(a),"foreign cancellation");
        d.Show("03 run A twice, reject changed tile",pending);
        var stopped=d.Send(stop);
        Check(stopped.status=="cancelled" && !d.Ledger.Owns(a) && stopped.unknown.Length==1,"release A");
        d.Show("04 cancel running A",stopped);
        d.Send(b);
        d.Frame(b);
        d.Show("05 start B",d.Ledger.Find(b.request));
        Check(d.Ledger.Finish(a,"completed","cached","done",
            new {map="Farm",beforeSample=41,afterSample=41,actorConfirmed=true})==stopped,"same sample is not new evidence");
        Check(d.Ledger.Finish(a,"completed","other_actor","done",
            new {map="Farm",beforeSample=41,afterSample=42,actorConfirmed=true,farmer=c.farmer})==stopped,
            "other actor cannot confirm A");
        Check(d.Ledger.Finish(a,"completed","other_target","done",Wet(b))==stopped,"other target cannot confirm A");
        var late=d.Ledger.Finish(a,"completed","watered","done",Wet(a));
        Check(late.status=="cancelled" && late.done.Length==1 && late.unknown.Length==0,"late proof for A");
        Check(stopped.done.Length==0 && stopped.unknown.Length==1,"previous publication frozen");
        d.Ledger.Finish(a,"completed","watered","done",Wet(a));
        d.Ledger.Finish(a,"interrupted","late","unknown",null);
        d.Send(stop);
        d.Send(stop with {request="another-cancel"});
        d.Ledger.Stop(a,"old_screen");
        Check(d.Ledger.Find(a.request)==late && d.Ledger.Owns(b) && d.Calls==2,"A cannot finish B");
        Check(other.Calls==1 && other.Ledger.Owns(c),"other seat stays active");
        Check(other.Ledger.ActiveReceipt.farmer=="-9100200300400500600","negative Int64 farmer retained as text");
        d.Show("06 late A twice, old cancel A",late);
        other.Show("07 parallel seat",other.Ledger.Find(c.request));

        d.Now=a.expires+1;
        Check(d.Send(b).status=="running" && d.Ledger.Owns(b),"receive deadline is not an execution timer");
        d.Ledger.Finish(b,"completed","watered","done",Wet(b));
        var expired=d.Send(Water(9));
        Check(expired.reason=="expired" && d.Ledger.Receipts.Length==2 && d.Ledger.Find(a.request)==null,"eviction");
        d.Now=1000000;
        Check(d.Send(Water(9))==expired && !d.Ledger.TryStart(Water(9)),"clock rollback cannot revive expired job");
        var replay=d.Send(a);
        d.Frame(a);
        d.Ledger.Finish(a,"completed","watered","done",Wet(a));
        Check(replay.reason=="old_seq" && d.Ledger.NextSeq==10 && d.Calls==2,"evicted sequence stays spent");
        d.Show("08 evicted A",replay);
        var tomorrow=new Driver(day:1);
        var oldDay=tomorrow.Send(a);
        tomorrow.Frame(a);
        Check(oldDay.status=="rejected" && tomorrow.Calls==0,"changed day");
        tomorrow.Show("09 previous day A",oldDay);

        d=new Driver();
        var early=b with {request="future"};
        Check(d.Send(early).reason=="out_of_order" && d.Ledger.NextSeq==7,"cannot jump sequence");
        Check(d.Send(a with {session="different"}).status=="rejected","new session");
        Check(d.Send(a with {seat="p1"}).status=="rejected","no host control");
        d.Send(a);
        d.Frame(a);
        Check(d.Send(early).reason=="out_of_order" && d.Ledger.NextSeq==8,"early request stays rejected");
        var busy=d.Send(b);
        Check(busy.reason=="busy" && d.Ledger.Owns(a),"same seat busy");
        d.Ledger.Stop(a,"manual");
        Check(d.Send(b)==busy && !d.Ledger.TryStart(b),"busy job cannot restart");
        Check(d.Send(Water(9),"grant_changed").reason=="grant_changed","current authorization");
        Check(d.Send(Water(10) with {op="unsupported"}).status=="rejected","unknown op");

        d=new Driver();
        d.Send(a);
        d.Frame(a);
        Check(d.Ledger.Finish(a,"completed","text_only","done",new {text="watered"}).status=="unknown",
            "no proof, no completion");
        d.Send(b);
        d.Frame(b);
        Check(d.Ledger.Finish(b,"interrupted","missing_after","remaining",
            new {map="Farm",beforeSample=43,dryBefore=true,attempted=true}).unknown.Length==1,
            "attempted action cannot be relayed");
        var walk=Water(9) with {op="walk"};
        d.Send(walk);
        d.Frame(walk);
        var arrival=d.Ledger.Finish(walk,"completed","arrived","done",
            new {map="Farm",tile=walk.args.tile,beforeSample=45,afterSample=46,actorConfirmed=true});
        Check(arrival.status=="completed" && arrival.done.Length==0 && arrival.unknown.Length==0,
            "arrival is not a field tile");

        d=new Driver();
        var rows=new JobReceipt[4];
        for (int i=0; i<4; i++)
        {
            var job=Water(i+7);
            d.Send(job);
            d.Frame(job);
            var tile=job.args.tile;
            rows[i]=i switch {
                0 => d.Ledger.Finish(job,"completed","watered","done",Wet(job)),
                1 => d.Ledger.Finish(job,"completed","already_wet","skipped",
                    new {map="Farm",tile,beforeSample=43,dryBefore=false,attempted=false}),
                2 => d.Ledger.Finish(job,"interrupted","effect_unconfirmed","unknown",
                    new {map="Farm",tile,beforeSample=44,dryBefore=true,attempted=true}),
                _ => d.Ledger.Finish(job,"blocked","out_of_energy","remaining",
                    new {map="Farm",tile,beforeSample=45,dryBefore=true,attempted=false})
            };
            var row=rows[i];
            Check(row.done.Length+row.skipped.Length+row.remaining.Length+row.unknown.Length==1,"one bucket per tile");
            Check(d.Send(job)==row && d.Ledger.Active==null,"terminal receipt stable");
            d.Show($"tile [{tile[0]},7]",row);
        }
        Check(rows[0].done[0][0]==3 && rows[1].skipped[0][0]==4 &&
              rows[2].unknown[0][0]==5 && rows[3].remaining[0][0]==6,"four distinct facts");
        Check(d.Ledger.Receipts.Length==4 && d.Calls==4,"four single-tile requests");
        var grow=Water(11) with {op="sow",args=new JobArgs("p2","Farm",new[]{7,7},
            JsonSerializer.SerializeToElement(new {slot=2,stamp="seed",seedId="472"}))};
        var sowCopy=JsonSerializer.Deserialize<JobRequest>(JsonSerializer.Serialize(grow));
        Check(grow==sowCopy && d.Send(grow).status=="accepted","value identity for typed arguments");
        Check(d.Send(sowCopy).status=="accepted" && d.Ledger.TryStart(sowCopy),"one invocation");
        Check(d.Send(grow with {args=new JobArgs("p2","Farm",new[]{7,7})}).reason=="request_conflict","cannot change slot metadata");
        Check(d.Ledger.Finish(grow,"blocked","out_of_energy","remaining",
            new {map="Farm",beforeSample=7,attempted=false}).remaining.Length==1,"sow participates in tile accounting");
        return checks;
    }
}
'@
$source = [IO.File]::ReadAllText((Join-Path $PSScriptRoot 'JobLedger.cs'))
Add-Type -TypeDefinition ($source + [Environment]::NewLine + $checks)
Write-Output "$([StardewBridge.LedgerChecks]::Run()) ledger checks passed."
