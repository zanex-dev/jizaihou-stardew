using System;
using System.Collections.Generic;
using System.Text.Json;

namespace StardewBridge;

// 单格参数按值比较。调用方持有的数组和已经发布的快照都不能改动账本里的目标。
internal sealed record JobArgs
{
    public string owner { get; }
    public string map { get; }
    private readonly int x, y;
    private readonly string payload;
    public string previous { get; }
    public JsonElement? data => payload==null ? null : JsonSerializer.Deserialize<JsonElement>(payload);
    public T Read<T>() where T:class => payload==null ? null : JsonSerializer.Deserialize<T>(payload);
    public int[] tile => new[] { x, y };

    public JobArgs(string owner, string map, int[] tile, JsonElement? data=null, string previous=null)
    {
        if (tile is not { Length: 2 }) throw new JsonException("Expected one [x,y] tile");
        this.owner=owner;
        this.map=map;
        if (data.HasValue && data.Value.ValueKind!=JsonValueKind.Object) throw new JsonException("Expected job options");
        payload=data.HasValue ? JsonSerializer.Serialize(data.Value) : null;
        this.previous=previous;
        x=tile[0];
        y=tile[1];
    }
}

internal sealed record JobRequest(int v, string kind, string save, string session, int day, string routine,
    string seat, string farmer, int manual, long seq, string request, string grant, long expires,
    string op, JobArgs args, string target=null);

internal sealed class JobReceipt
{
    internal JobRequest Command { get; }
    internal JobRequest Cancellation { get; }
    internal bool Started { get; }
    internal string Outcome { get; }
    public string outcome => Outcome;
    public string request => Command.request;
    public string save => Command.save;
    public string session => Command.session;
    public string routine => Command.routine;
    public string seat => Command.seat;
    public string farmer => Command.farmer;
    public int manual => Command.manual;
    public int day => Command.day;
    public long seq => Command.seq;
    public string op => Command.op;
    public string status { get; }
    public string reason { get; }
    public JsonElement evidence { get; }
    public int[][] done => Tiles("done");
    public int[][] skipped => Tiles("skipped");
    public int[][] remaining => Tiles("remaining");
    public int[][] unknown => Tiles("unknown");

    private int[][] Tiles(string bucket) =>
        Outcome==bucket && op is "water" or "harvest" or "till" or "sow" or "refill" && Command.args!=null
            ? new[] { Command.args.tile } : Array.Empty<int[]>();

    private static readonly JsonElement Empty=JsonSerializer.SerializeToElement(new {});
    internal JobReceipt(JobRequest cmd, string status, string reason, bool started=false,
        string outcome="unknown", JsonElement? evidence=null, JobRequest cancellation=null)
    {
        Command=cmd;
        Cancellation=cancellation;
        Started=started;
        Outcome=outcome;
        this.status=status;
        this.reason=reason;
        this.evidence=evidence ?? Empty;
    }
}

// 游戏更新线程每席维护一份，换屏沿用，换会话重建。只决定本单是否可发输入，
// 实际松键和身份、权限、世界状态的复查都在对应分屏完成。
internal sealed class JobLedger
{
    private readonly string save, session, seat;
    private readonly int day, historyLimit;
    private readonly List<JobReceipt> history=new();
    // 同日换屏沿用同一本账。回执会淘汰，三个格次按实际操作者累计，随当日账本一起释放。
    private readonly Dictionary<string,(int Watered,int Harvested,int Sown)> fieldCounts=new();
    public (int Watered,int Harvested,int Sown) FieldCounts(string farmer) =>
        farmer==null ? default : fieldCounts.GetValueOrDefault(farmer);
    public long NextSeq { get; private set; }
    public JobReceipt ActiveReceipt { get; private set; }
    public JobRequest Active => ActiveReceipt?.Command;
    public JobReceipt[] Receipts => history.ToArray();

    public JobLedger(string save, string session, int day, string seat, int historyLimit=32, long nextSeq=1)
    {
        if (seat is not ("p2" or "p3" or "p4") || day<0 || string.IsNullOrEmpty(save) || string.IsNullOrEmpty(session))
            throw new ArgumentException("Missing assistant seat or world");
        if (historyLimit<1 || nextSeq<1) throw new ArgumentOutOfRangeException();
        this.save=save;
        this.session=session;
        this.day=day;
        this.seat=seat;
        this.historyLimit=historyLimit;
        NextSeq=nextSeq;
    }

    public JobReceipt Find(string request)
    {
        if (string.IsNullOrEmpty(request)) return null;
        if (Active?.request==request) return ActiveReceipt;
        return history.Find(r => r.request==request || r.Cancellation?.request==request);
    }

    private JobReceipt Remember(JobReceipt receipt)
    {
        if (history.Count==historyLimit) history.RemoveAt(0);
        history.Add(receipt);
        return receipt;
    }

    // refusal 是收件端根据本帧身份、授权、旧按钮互斥等得出的拒因。重投只查原单。
    public JobReceipt Receive(JobRequest cmd, long nowUnixMs, string refusal=null)
    {
        JobReceipt Reject(string reason) => new(cmd,"rejected",reason);
        if (cmd.v!=1 || cmd.kind is not ("job" or "cancel") || string.IsNullOrWhiteSpace(cmd.request))
            return Reject("invalid_request");
        if (cmd.save!=save || cmd.session!=session || cmd.day!=day || cmd.seat!=seat)
            return Reject("wrong_scope");
        var prior=Find(cmd.request);
        if (prior!=null)
            return prior.Command==cmd || prior.Cancellation==cmd ? prior : Reject("request_conflict");

        bool expired=cmd.expires<=nowUnixMs || cmd.expires-nowUnixMs>15000;
        if (cmd.kind=="cancel")
        {
            // 撤销不占作业序号，不等下一帧刷新许可或 nextSeq。用原单留存撤销号。
            if (expired) return Reject("expired");
            if (Active==null || cmd.target!=Active.request) return Reject("target_not_active");
            return StopCurrent("cancelled",cmd);
        }

        if (cmd.seq<NextSeq) return Reject("old_seq");
        if (cmd.seq>NextSeq) return Remember(Reject("out_of_order"));
        // 只要消费了当前序号，就算拒绝或日后淘汰了回执也不能重开。
        NextSeq++;
        if (expired) return Remember(Reject("expired"));
        if (Active!=null) return Remember(Reject("busy"));
        if (refusal!=null) return Remember(Reject(refusal));
        if (cmd.op is not ("walk" or "travel" or "water" or "harvest" or "till" or "sow" or "refill" or
            "take" or "store" or "depot_take" or "depot_store" or "bedtime" or "seed_quote" or "buy" or
            "pet" or "feed" or "collect" or "visit" or "talk" or "craft" or "say" or "emote" or "clear_area" or
            "till_area" or "fish" or "rest" or "close_menu")) return Remember(Reject("unsupported_op"));
        if (cmd.args==null || string.IsNullOrEmpty(cmd.args.map) || string.IsNullOrEmpty(cmd.grant))
            return Remember(Reject("invalid_job"));
        return ActiveReceipt=new JobReceipt(cmd,"accepted","queued");
    }

    public bool TryStart(JobRequest cmd)
    {
        if (ActiveReceipt?.status!="accepted" || Active!=cmd) return false;
        ActiveReceipt=new JobReceipt(cmd,"running","started",true);
        return true;
    }

    public bool Owns(JobRequest cmd) => ActiveReceipt?.status=="running" && Active==cmd;

    public JobReceipt Stop(JobRequest cmd, string reason) =>
        Active!=null && Active==cmd ? StopCurrent(reason,null) : Find(cmd?.request);

    private JobReceipt StopCurrent(string reason, JobRequest cancellation)
    {
        var stopped=new JobReceipt(Active,"cancelled",reason,ActiveReceipt.Started,cancellation:cancellation);
        ActiveReceipt=null;
        return Remember(stopped);
    }

    // 执行器负责判定浇收效果，这里只接受本单的终态。真实输入已发但证据晚到时，
    // 只补记已经启动的旧单，既不改撤销/中断原因，也不释放后来者的输入。
    public JobReceipt Finish(JobRequest cmd, string status, string reason, string outcome, object evidence)
    {
        var prior=Find(cmd.request);
        if (prior==null || prior.Command!=cmd) return null;
        bool late=prior.status!="running";
        if (late && (!prior.Started || prior.Outcome!="unknown" || outcome!="done" ||
            status is not ("completed" or "cancelled" or "interrupted") ||
            prior.status is not ("cancelled" or "interrupted" or "unknown"))) return prior;
        if (status is not ("completed" or "blocked" or "interrupted" or "unknown" or "cancelled") ||
            outcome is not ("done" or "skipped" or "remaining" or "unknown"))
            throw new ArgumentException("Expected terminal status and tile outcome");
        var facts=JsonSerializer.SerializeToElement(evidence ?? new {});
        if (status=="completed" && outcome is not ("done" or "skipped") ||
            status=="unknown" && outcome!="unknown" ||
            outcome=="remaining" && status is not ("blocked" or "interrupted") ||
            outcome!="unknown" && !HasObservation(cmd,outcome,facts))
        {
            if (late) return prior;
            status="unknown";
            reason="unverified";
            outcome="unknown";
        }
        if (late && prior.status!="unknown") { status=prior.status; reason=prior.reason; }
        var receipt=new JobReceipt(cmd,status,reason,true,outcome,facts,prior.Cancellation);
        if (status=="completed" && outcome=="done" && cmd.op is "water" or "harvest" or "sow")
            CountField(cmd,facts);
        if (late) return history[history.IndexOf(prior)]=receipt;
        ActiveReceipt=null;
        return Remember(receipt);
    }

    // 身份、坐标与采样已由 HasObservation 核过。显示实绩还需符合该项农活的效果。
    private void CountField(JobRequest job,JsonElement facts)
    {
        bool Is(string name,JsonValueKind kind) => facts.TryGetProperty(name,out var v) && v.ValueKind==kind;
        static string Text(JsonElement obj,string name) => obj.TryGetProperty(name,out var v) &&
            v.ValueKind==JsonValueKind.String ? v.GetString() : null;
        static int? Number(JsonElement obj,string name) => obj.TryGetProperty(name,out var v) &&
            v.ValueKind==JsonValueKind.Number && v.TryGetInt32(out int n) ? n : null;
        if (string.IsNullOrEmpty(job.farmer) || job.args.map!="Farm" || !Is("tile",JsonValueKind.Array) ||
            !Is("attempted",JsonValueKind.True)) return;
        var counts=FieldCounts(job.farmer);
        switch (job.op)
        {
            case "water":
                if (!Is("dryBefore",JsonValueKind.True) || !Is("wetAfter",JsonValueKind.True)) return;
                counts.Watered++;
                break;
            case "harvest":
                if (!Is("readyBefore",JsonValueKind.True) || !Is("readyAfter",JsonValueKind.False) ||
                    string.IsNullOrEmpty(Text(facts,"itemId")) || Number(facts,"itemDelta") is not >0) return;
                counts.Harvested++;
                break;
            case "sow":
                if (job.args.owner!=job.seat || job.args.data is not { } data ||
                    Text(data,"seedId") is not {Length:>0} seed || Text(facts,"seedId")!=seed ||
                    Text(facts,"itemId")!="(O)"+seed || Text(facts,"cropAfter")!=seed ||
                    Text(data,"stamp") is not {Length:>0} stamp || Text(facts,"stamp")!=stamp ||
                    Number(data,"slot") is not >=0 || Number(data,"slot")!=Number(facts,"slot") ||
                    !Is("cropBefore",JsonValueKind.Null) || !Is("occupiedBefore",JsonValueKind.False) ||
                    Number(facts,"stackBefore") is not >0 || Number(facts,"stackAfter")!=Number(facts,"stackBefore")-1 ||
                    Number(facts,"itemDelta")!=-1) return;
                counts.Sown++;
                break;
        }
        fieldCounts[job.farmer]=counts;
    }

    private static bool HasObservation(JobRequest job, string outcome, JsonElement facts)
    {
        bool Flag(string name, JsonValueKind value) => facts.TryGetProperty(name,out var f) && f.ValueKind==value;
        long Number(string name) => facts.TryGetProperty(name,out var f) && f.ValueKind==JsonValueKind.Number &&
            f.TryGetInt64(out long value) ? value : -1;
        bool Matches(string name, string expected) => !facts.TryGetProperty(name,out var f) ||
            f.ValueKind==JsonValueKind.String && f.GetString()==expected;
        if (facts.ValueKind!=JsonValueKind.Object || !facts.TryGetProperty("map",out var map) ||
            map.ValueKind!=JsonValueKind.String || map.GetString()!=job.args.map || Number("beforeSample")<0)
            return false;
        if (!Matches("request",job.request) || !Matches("session",job.session) || !Matches("save",job.save) ||
            !Matches("routine",job.routine) || !Matches("op",job.op) || !Matches("seat",job.seat) ||
            !Matches("farmer",job.farmer) || facts.TryGetProperty("day",out _) && Number("day")!=job.day ||
            facts.TryGetProperty("manual",out _) && Number("manual")!=job.manual ||
            facts.TryGetProperty("seq",out _) && Number("seq")!=job.seq)
            return false;
        if (facts.TryGetProperty("tile",out var tile))
        {
            var target=job.args.tile;
            if (tile.ValueKind!=JsonValueKind.Array || tile.GetArrayLength()!=2 ||
                tile[0].ValueKind!=JsonValueKind.Number || !tile[0].TryGetInt32(out var x) || x!=target[0] ||
                tile[1].ValueKind!=JsonValueKind.Number || !tile[1].TryGetInt32(out var y) || y!=target[1]) return false;
        }
        else if (job.op is "walk" or "travel") return false;
        if (job.op=="travel" && (outcome!="done" || !Flag("ready",JsonValueKind.True))) return false;
        if (outcome!="done") return job.op!="walk" && Flag("attempted",JsonValueKind.False);
        return Number("afterSample")>Number("beforeSample") && Flag("actorConfirmed",JsonValueKind.True) &&
            (!facts.TryGetProperty("attempted",out var attempted) || attempted.ValueKind==JsonValueKind.True);
    }
}
