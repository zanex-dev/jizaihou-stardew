using System;
using System.Collections.Generic;
using System.Text.Json;

namespace StardewBridge;

// 日程首次使用时冻结整轮额度和队伍。每日重新入场会换 session，routine 跨日有效。
internal sealed record RoundPlan(string id,int day,int days,int gold,int visits,int gifts)
{
    internal string Team { get; private init; }
    public static RoundPlan Read(JobRequest cmd,JsonElement row)
    {
        if (!row.TryGetProperty("plan",out var raw) || raw.ValueKind!=JsonValueKind.Object ||
            !row.TryGetProperty("team",out var seats) || seats.ValueKind!=JsonValueKind.Object ||
            !seats.TryGetProperty(cmd.seat,out _) || !raw.TryGetProperty("day",out _)) return null;
        var plan=raw.Deserialize<RoundPlan>();
        if (plan==null || !Guid.TryParseExact(plan.id,"N",out _) || plan.day<0 || plan.days is <1 or >28 ||
            plan.day>cmd.day || cmd.day-plan.day>=plan.days || plan.gold is <0 or >9999 ||
            plan.visits is <0 or >28 || plan.gifts<0 || plan.gifts>plan.visits) return null;
        var members=seats.Deserialize<SortedDictionary<string,int>>();
        return plan with {Team=JsonSerializer.Serialize(members)};
    }
}

internal sealed class VisitAllowance
{
    private readonly RoundPlan plan;
    private readonly HashSet<int> assigned=new();
    private int gifts;
    public VisitAllowance(RoundPlan plan)=>this.plan=plan;
    public bool Claim(int day,bool gift)
    {
        if (day<plan.day || day-plan.day>=plan.days || assigned.Count>=plan.visits ||
            gift && gifts>=plan.gifts || !assigned.Add(day)) return false;
        if (gift) gifts++;
        return true;
    }
}

// 只有本席已确认绑定的更新回调才能授予动作。实际投递仍用原来的 .action 槽。
internal sealed class JobInbox
{
    public const int MaxBytes = 8192;
    public JobLedger Ledger { get; }
    public readonly string Seat, Farmer;
    public readonly int[] Plot;
    public IReadOnlyDictionary<string,string> Grants { get; private set; } = new Dictionary<string,string>();
    private string routine, map;
    private int manual;
    private long until;
    public long GrantUntil => until;
    private bool sleepOnly,closeOnly;
    public Func<JobRequest,bool> Relay { get; init; }

    public JobInbox(JobLedger ledger, string seat, string farmer, int[] plot)
    {
        Ledger=ledger;
        Seat=seat;
        Farmer=farmer;
        Plot=plot;
    }

    public void Refresh(string round, int takeover, string location, long now, bool enabled,
        bool sleep=false,bool close=false)
    {
        if (!enabled || string.IsNullOrEmpty(round) || string.IsNullOrEmpty(location))
        {
            until=0;
            if (Grants.Count!=0) Grants=new Dictionary<string,string>();
            return;
        }
        if (until>now && until-now<=30000 && routine==round && manual==takeover && map==location &&
            sleepOnly==sleep && closeOnly==close) return;
        routine=round;
        manual=takeover;
        map=location;
        until=now+30000;
        sleepOnly=sleep;
        closeOnly=close;
        var grants=new Dictionary<string,string>();
        void Allow(params string[] names)
        {
            foreach (var op in names) grants.Add(op,Guid.NewGuid().ToString("N"));
        }
        if (sleep) Allow("bedtime");
        else if (close) Allow("close_menu");
        else
        {
            Allow("walk","travel","take","store","visit","talk","craft","say","emote","fish","rest","pet","feed","collect");
            if (map=="Farm")
            {
                Allow("depot_take","depot_store","refill");
                if (Plot!=null) Allow("water","harvest","till","sow","clear_area","till_area");
            }
            if (map=="SeedShop") Allow("seed_quote","buy");
        }
        Grants=grants;
    }

    public static bool IsJob(JsonElement row) =>
        row.ValueKind==JsonValueKind.Object && (row.TryGetProperty("kind",out _) || row.TryGetProperty("v",out _));

    // 由责任田原席核对。未开工格须有原席当前令牌，已有记录的格只认最近一次明确未动工的原单。
    public bool CanRelay(JobRequest cmd,JobReceipt last,long now)
    {
        var a=cmd.args;
        if (a==null || a.owner!=Seat || cmd.seat==Seat || cmd.routine!=routine || a.map!="Farm" ||
            cmd.op is not ("water" or "harvest") || Plot==null || string.IsNullOrEmpty(a.previous)) return false;
        var p=a.tile;
        if (p[0]<Plot[0] || p[0]>Plot[2] || p[1]<Plot[1] || p[1]>Plot[3]) return false;
        if (last==null)
            return now<until && until-now<=30000 && Grants.TryGetValue(cmd.op,out var token) && token==a.previous;
        var original=last.Command;
        return original.request==a.previous && last.Outcome=="remaining" && original.op==cmd.op &&
            original.args.owner==Seat && original.args.map==a.map && original.args.tile[0]==p[0] &&
            original.args.tile[1]==p[1] && original.session==cmd.session && original.save==cmd.save &&
            original.routine==cmd.routine && original.day==cmd.day && (original.seat!=Seat || original.manual==manual);
    }

    public JobReceipt Receive(JsonElement row, long now, bool busy)
    {
        if (!IsJob(row) || row.TryGetProperty("id",out _) || !row.TryGetProperty("day",out _) ||
            !row.TryGetProperty("manual",out _) || row.GetRawText().Length>MaxBytes) return null;
        JobRequest cmd;
        try { cmd=row.Deserialize<JobRequest>(); }
        catch (JsonException) { return null; }
        if (cmd==null || !Guid.TryParseExact(cmd.request,"N",out _) || cmd.seat!=Seat || cmd.farmer!=Farmer)
            return cmd==null ? null : new JobReceipt(cmd,"rejected","identity");
        // 取消只匹配当前原单，不需要新的作业授权，也不受按钮占用限制。
        if (cmd.kind=="cancel") return Ledger.Receive(cmd,now);

        string refusal = busy ? "button_busy" :
            now>=until || until-now>30000 || cmd.routine!=routine || cmd.manual!=manual ||
            cmd.op==null || !Grants.TryGetValue(cmd.op,out var token) || token!=cmd.grant ? "grant_changed" :
            !InScope(cmd) ? "out_of_scope" : null;
        return Ledger.Receive(cmd,now,refusal);
    }

    private bool InScope(JobRequest cmd)
    {
        var args = cmd.args;
        if (args==null || string.IsNullOrWhiteSpace(args.map) || args.map.Length>180) return false;
        var p=args.tile;
        if (p[0] is <0 or >300 || p[1] is <0 or >300) return false;
        if (args.data is { } data)
        {
            if (cmd.op=="travel")
            {
                var fields=data.EnumerateObject();
                if (!fields.MoveNext() || !fields.Current.NameEquals("enterOnly") ||
                    fields.Current.Value.ValueKind!=JsonValueKind.True || fields.MoveNext()) return false;
            }
            else if (data.TryGetProperty("enterOnly",out _)) return false;
        }
        if (args.owner!=Seat) return (cmd.op is "water" or "harvest") &&
            map=="Farm" && args.map==map && !string.IsNullOrEmpty(args.previous) && Relay?.Invoke(cmd)==true;
        if (args.previous!=null) return false;
        if (cmd.op is "travel" or "bedtime" or "visit" or "talk" or "rest") return true;
        if (args.map!=map) return false;
        if (cmd.op is not ("water" or "harvest" or "till" or "sow" or "clear_area" or "till_area")) return true;
        return Plot!=null && map=="Farm" && p[0]>=Plot[0] && p[0]<=Plot[2] && p[1]>=Plot[1] && p[1]<=Plot[3];
    }
}
