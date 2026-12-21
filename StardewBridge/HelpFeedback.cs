using System;
using System.Text.Json;

namespace StardewBridge;

// 主屏只读账本。一次 F6 只跟踪赶往原求助点的助手，不凭同地图上的其他移动推测到场。
internal sealed class HelpFeedback
{
    private readonly string id, to, map;
    private readonly int x,y;
    private JobLedger ledger;
    private JobRequest request;
    private string name;
    private bool moving, finished, obstruction;
    private long? blockedAt;
    public string Seat => request?.seat;
    public bool OnTheWay(JobLedger source,string farmer) =>
        !finished && request is {op:"walk" or "travel"} && request.farmer==farmer &&
        ledger==source && source.Owns(request);

    public HelpFeedback(string id,string to,string map,int x,int y)
    {
        this.id=id; this.to=to; this.map=map;
        this.x=x; this.y=y;
    }

    public static string Request(string target,bool chinese) => target==null
        ? (chinese ? "已发出求助，等队友回应…" : "Asked for help. Waiting for a farmhand...")
        : (chinese ? $"已向 {target} 求助。" : $"Asked {target} for help.");

    public void Track(JobLedger source,JobRequest cmd,JsonElement row,string farmerName)
    {
        if (finished || !source.Owns(cmd) || cmd.args.map!=map || to!=null && cmd.seat!=to ||
            request!=null && (cmd.seat!=Seat || cmd.farmer!=request.farmer || source!=ledger ||
                ledger.Find(request.request) is not {status:"blocked",reason:"no_path"})) return;
        var tile=cmd.args.tile;
        if (Math.Abs(tile[0]-x)>1 || Math.Abs(tile[1]-y)>1) return;
        // 已站在求助点时只会有带原票的致意。普通聊天、进图探路、蟹笼与返程不认作到场。
        JsonElement tag;
        if (cmd.op is "walk" or "travel")
        {
            if (cmd.args.data.HasValue || !row.TryGetProperty("helpId",out tag)) return;
        }
        else if (cmd.op!="emote" || cmd.args.data is not { } data || !data.TryGetProperty("ticket",out tag)) return;
        if (tag.ValueKind!=JsonValueKind.String || tag.GetString()!=id) return;
        ledger=source;
        request=cmd;
        name=farmerName;
        blockedAt=null;
    }

    public string Poll(long now,bool chinese)
    {
        if (finished || request==null || ledger.Find(request.request) is not { } receipt ||
            receipt.Command!=request) return null;
        if (receipt.status=="running")
        {
            if (moving || request.op=="emote") return null;
            moving=true;
            return chinese ? $"{name} 正赶往求助点。" : $"{name} is on the way.";
        }
        // 换图后可能改选旁边的空格，保留原票，允许新站位的回执随后确认到场。
        if (receipt.status=="blocked" && receipt.reason=="no_path")
        {
            blockedAt??=now;
            if (obstruction || now-blockedAt.Value<2000) return null;
            obstruction=true;
        }
        else finished=true;
        if (receipt.status=="completed" && receipt.outcome=="done")
            return chinese ? $"{name} 已到求助点。" : $"{name} reached the meeting spot.";
        if (receipt.status=="blocked" && request.op!="emote")
            return chinese ? $"{name} 途中受阻，尚未到达。" : $"{name}'s path is blocked.";
        if (receipt.status is "cancelled" or "interrupted")
            return chinese ? $"{name} 的行程已中断。" : $"{name}'s trip was interrupted.";
        return chinese ? $"尚未确认 {name} 到达，请检查。" : $"Couldn't confirm {name}'s arrival.";
    }
}
