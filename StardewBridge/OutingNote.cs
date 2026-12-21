using System;
using System.Text.Json;

namespace StardewBridge;

// 只读提示。标签只用于把两席的原单串在一起，不能独自证明到场或返程。
internal sealed class OutingNote
{
    private sealed record Move(JobLedger Ledger,JobRequest Job,string Step)
    {
        public JobReceipt Receipt => Ledger.Find(Job.request);
        public bool Done
        {
            get
            {
                if (Receipt is not {status:"completed", outcome:"done"} r || r.Command!=Job) return false;
                if (Job.op!="travel") return true;
                // 仅进图的原单 tile 是出发格；指定格旅行不能混入这种回执。
                bool entry=r.evidence.TryGetProperty("enterOnly",out var flag);
                return Step=="lead" ? entry && flag.ValueKind==JsonValueKind.True && Point(r.evidence,"actualTile",out _)
                    : !entry && !r.evidence.TryGetProperty("actualTile",out _);
            }
        }
        public bool Latest => Ledger.NextSeq==Job.seq+1;
        public bool Follows(JobLedger source,JobRequest next) => source==Ledger && next.seq==Job.seq+1 &&
            next.farmer==Job.farmer && next.manual==Job.manual && Job.seat==next.seat;
    }

    private string id, leader, guest, destination;
    private Move first, second, last;
    private int[] origin, landing;
    private long expires;

    private static bool Point(JsonElement data,string key,out int[] tile)
    {
        tile=null;
        if (!data.TryGetProperty(key,out var p) || p.ValueKind!=JsonValueKind.Array || p.GetArrayLength()!=2 ||
            p[0].ValueKind!=JsonValueKind.Number || !p[0].TryGetInt32(out int x) || x is <0 or >300 ||
            p[1].ValueKind!=JsonValueKind.Number || !p[1].TryGetInt32(out int y) || y is <0 or >300) return false;
        tile=new[]{x,y};
        return true;
    }

    private static bool Same(int[] a,int[] b) => a!=null && b!=null && a[0]==b[0] && a[1]==b[1];

    public void Track(JobLedger source,JobRequest cmd,JsonElement row,long now)
    {
        if (row.ValueKind!=JsonValueKind.Object || !row.TryGetProperty("outing",out var note) ||
            note.ValueKind!=JsonValueKind.Object || !source.Owns(cmd) || cmd.args.owner!=cmd.seat) return;
        string Field(string key) => note.TryGetProperty(key,out var f) && f.ValueKind==JsonValueKind.String
            ? f.GetString() : null;
        string key=Field("id"), a=Field("leader"), b=Field("guest"), place=Field("destination"), step=Field("step");
        var args=cmd.args;
        if (step=="lead")
        {
            if (last?.Job==cmd || key==id || key?.Length!=32 || !Guid.TryParseExact(key,"N",out _) ||
                key.ToLowerInvariant()!=key ||
                a!=cmd.seat || b is not ("p2" or "p3" or "p4") || a==b ||
                place is not ("BusStop" or "Forest" or "Town" or "Saloon") || place!=args.map || cmd.op!="travel" ||
                args.data is not { } data || !data.TryGetProperty("enterOnly",out var enter) ||
                enter.ValueKind!=JsonValueKind.True) return;
            id=key; leader=a; guest=b; destination=place;
            origin=args.tile;
            landing=null;
            second=null;
        }
        else
        {
            if (last==null || now>=expires || key!=id || a!=leader || b!=guest || place!=destination ||
                cmd.seat!=leader && cmd.seat!=guest || cmd.save!=first.Job.save || cmd.day!=first.Job.day ||
                cmd.session!=first.Job.session || cmd.routine!=first.Job.routine ||
                last.Receipt is not { } r || r.Command!=last.Job || r.status=="running") return;
            bool leads=cmd.seat==leader;
            var own=leads ? first : second;
            var peer=leads ? second : first;
            if (own!=null && !own.Follows(source,cmd) || peer!=null && !peer.Latest) return;
            switch (step)
            {
                case "aside":
                    if (!leads || first.Step!="lead" || !first.Done || cmd.op!="walk" ||
                        args.map!=destination || args.data.HasValue ||
                        !Point(r.evidence,"actualTile",out var at) || !Point(r.evidence,"stepAside",out var side) ||
                        Math.Abs(side[0]-at[0])+Math.Abs(side[1]-at[1])!=1 || !Same(side,args.tile)) return;
                    landing=at;
                    break;
                case "join":
                    if (leads || second!=null || first.Step!="aside" || !first.Done ||
                        first.Job.farmer==cmd.farmer || cmd.op!="travel" || args.map!=destination ||
                        args.data.HasValue || !Same(landing,args.tile)) return;
                    break;
                case "greet":
                    if (second==null || own.Step is not ("aside" or "join") || !own.Done ||
                        peer.Step=="return" || (!peer.Done && peer.Step!="greet") || cmd.op!="emote" ||
                        args.map!=destination || !Same(own.Job.args.tile,args.tile)) return;
                    break;
                case "return":
                    if (own==null || own.Step=="return" || cmd.op!="travel" || args.map!="Farm" ||
                        args.data.HasValue || leads && !Same(origin,args.tile) ||
                        !own.Done && own.Step is not ("greet" or "aside")) return;
                    break;
                default:
                    return;
            }
        }
        last=new(source,cmd,step);
        if (cmd.seat==leader) first=last;
        else second=last;
        // 跨图动作最多 150 秒。已有原单重复投递不能续期。
        expires=now+165000;
    }

    public string Read(long now,bool chinese,Func<string,string> name=null)
    {
        if (last==null || now>=expires || !first.Latest || second is {Latest:false} ||
            last.Receipt is not { } r || r.Command!=last.Job) return null;
        bool running=r.status=="running";
        if (!running) expires=Math.Min(expires,now+15000);
        // 名字只取自主屏此刻核实的同伴，原单标签不携带昵称。
        string a=name==null ? leader.ToUpperInvariant() : name(leader);
        string b=name==null ? guest.ToUpperInvariant() : name(guest);
        if (string.IsNullOrWhiteSpace(a) || string.IsNullOrWhiteSpace(b)) return null;
        string seat=r.seat==leader ? a : b;
        string place=destination switch {
            "Town"=>chinese?"小镇":"in town", "Forest"=>chinese?"森林":"in the forest",
            "Saloon"=>chinese?"酒吧":"at the saloon", _=>chinese?"巴士站":"at the bus stop"
        };
        if (!running && !last.Done && last.Step!="greet")
            return chinese ? $"{seat} 的行程未确认" : $"Check {seat}'s trip";
        if (last.Step=="return")
        {
            if (running) return chinese ? $"{seat} 正在返程" : $"{seat} is heading home";
            if (first.Step=="return" && second?.Step=="return" && first.Done && second.Done)
                return chinese ? $"{a} 和 {b} 都已回到农场" : $"{a} and {b} are back on the farm";
            return chinese ? $"{seat} 已回到农场" : $"{seat} is back on the farm";
        }
        if (last.Step=="greet" || last.Step=="join" && last.Done)
            return chinese ? $"{a} 和 {b} 在{place}会合" : $"{a} and {b} met {place}";
        if (last.Step=="join") return chinese ? $"{b} 正前往{place}找 {a}" : $"{b} is on the way to meet {a}";
        if (first.Step=="aside" || first.Done)
            return chinese ? $"{a} 在{place}等 {b}" : $"{a} waits for {b} {place}";
        return chinese ? $"{a} 先出发去{place}等 {b}" : $"{a} will meet {b} {place}";
    }
}
