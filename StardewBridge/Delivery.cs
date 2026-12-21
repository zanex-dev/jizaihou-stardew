using System;
using System.Collections.Generic;
using System.Text.Json;
using StardewModdingAPI;
using StardewValley;
using StardewValley.Menus;
using SObject = StardewValley.Object;

namespace StardewBridge;

internal static class Delivery
{
    // 角色 ID 用字符串传给页面，避免 JavaScript 丢失整数精度。
    private sealed record Offer(string sender, string receiver, string map, int day, int slot,
        string item, int quality, int stack);
    private sealed record Pending(Offer Offer, Proposal Request, Farmer Receiver, string Name,
        int SentBefore, int ReceivedBefore, int OldSlot)
    {
        public TimeSpan? Removed;
    }
    private static readonly Dictionary<long, Pending> waiting = new();
    private static readonly Dictionary<long, (string phase, string text)> reports = new();

    public static void Reset()
    {
        waiting.Clear();
        reports.Clear();
    }

    private static int Count(Farmer who, Offer offer)
    {
        int total = 0;
        foreach (var item in who.Items)
            if (item != null && item.QualifiedItemId == offer.item && item.Quality == offer.quality)
                total += item.Stack;
        return total;
    }

    private static IEnumerable<(Offer offer, Farmer target, SObject gift)> Choices()
    {
        var who = Game1.player;
        if (!Context.IsPlayerFree || !who.IsLocalPlayer || Game1.CurrentEvent != null ||
            Game1.activeClickableMenu != null || who.isRidingHorse() || who.TemporaryItem != null ||
            waiting.ContainsKey(who.UniqueMultiplayerID) || who.team.GetOutgoingProposal() != null ||
            who.team.GetIncomingProposal() != null) yield break;
        var from = who.TilePoint;
        foreach (var target in Game1.currentLocation.farmers)
        {
            var to = target.TilePoint;
            if (target.UniqueMultiplayerID == who.UniqueMultiplayerID || !target.isActive() || target.hidden.Value ||
                target.currentLocation != Game1.currentLocation ||
                Math.Max(Math.Abs(from.X - to.X), Math.Abs(from.Y - to.Y)) != 1) continue;
            for (int slot = 0; slot < who.Items.Count; slot++)
            {
                if (who.Items[slot] is not SObject item || item.Stack < 1 || item.questItem.Value ||
                    item.QualifiedItemId == "(O)801" || !item.canBeGivenAsGift() ||
                    !target.couldInventoryAcceptThisItem(item.QualifiedItemId, 1, item.Quality)) continue;
                var offer = new Offer(who.UniqueMultiplayerID.ToString(), target.UniqueMultiplayerID.ToString(),
                    Game1.currentLocation.NameOrUniqueName, Game1.Date.TotalDays, slot,
                    item.QualifiedItemId, item.Quality, item.Stack);
                yield return (offer, target, item);
            }
        }
    }

    public static object Read()
    {
        var actions = new List<object>();
        if (!Context.IsWorldReady || !Game1.player.IsLocalPlayer)
            return new { phase = "unavailable", status = "等待玩家进入游戏", pending = false, actions };
        var who = Game1.player;
        foreach (var (offer, target, gift) in Choices())
            actions.Add(new { op = "delivery.offer", label =
                $"递给 {target.Name} · {gift.DisplayName} ×1（品质 {gift.Quality}，第 {offer.slot+1} 格）",
                args = offer, confirm = true });
        reports.TryGetValue(who.UniqueMultiplayerID, out var report);
        bool pending = waiting.ContainsKey(who.UniqueMultiplayerID);
        string status = report.text ?? (actions.Count == 0 ? "请与收件人相邻，并确认物品可送且对方有空位" : "选择一份物品，收件人自主决定是否接收");
        return new { phase = report.phase ?? "idle", status, sender = who.Name, pending, actions };
    }

    public static string Run(string op, JsonElement args)
    {
        if (!Context.IsWorldReady || op != "delivery.offer" || args.ValueKind != JsonValueKind.Object)
            return "当前不能递物";
        Offer expected;
        try { expected = args.Deserialize<Offer>(); }
        catch (JsonException) { return "递物参数无效，请重新选择"; }
        foreach (var (offer, target, item) in Choices())
        {
            if (offer != expected) continue;
            var who = Game1.player;
            int oldSlot = who.CurrentToolIndex;
            who.CurrentToolIndex = offer.slot;
            if (who.ActiveObject != item)
            {
                who.CurrentToolIndex = oldSlot;
                return "无法拿起这一格的物品，未发起递物";
            }
            // 送方已逐次确认。收方的原生对话和送方的等待菜单负责入包、拒收与扣物。
            int before = Count(who, offer), received = Count(target, offer);
            who.team.SendProposal(target, ProposalType.Gift, item.getOne());
            var proposal = who.team.GetOutgoingProposal();
            if (proposal == null)
            {
                who.CurrentToolIndex = oldSlot;
                return "游戏未返回递物请求，请检查物品";
            }
            Game1.activeClickableMenu = new PendingProposalDialog();
            waiting[who.UniqueMultiplayerID] = new Pending(offer, proposal, target, item.DisplayName, before, received, oldSlot);
            string message = $"已询问 {target.Name} 是否收下{item.DisplayName} ×1，等待答复";
            reports[who.UniqueMultiplayerID] = ("waiting", message);
            return message;
        }
        return "请确认双方仍相邻、原物品未变、收方有空位，且没有其他待答复的请求";
    }

    public static void Tick()
    {
        if (!Context.IsWorldReady) return;
        var who = Game1.player;
        long id = who.UniqueMultiplayerID;
        if (!waiting.TryGetValue(id, out var p) || who.team.GetOutgoingProposal() == p.Request) return;
        if (!p.Removed.HasValue && who.CurrentToolIndex == p.Offer.slot && p.OldSlot != p.Offer.slot
            && p.OldSlot >= 0 && p.OldSlot < who.Items.Count)
            who.CurrentToolIndex = p.OldSlot;
        int sent = p.SentBefore - Count(who, p.Offer);
        int gained = Count(p.Receiver, p.Offer) - p.ReceivedBefore;
        bool accepted = p.Request.response.Value == ProposalResponse.Accepted && !p.Request.canceled.Value;
        if (accepted && sent == 1 && gained == 1)
            reports[id] = ("accepted", $"{p.Receiver.Name} 已收下{p.Name} ×1，双方背包已核对");
        else if (!accepted && sent == 0 && gained == 0 &&
                 (p.Request.canceled.Value || p.Request.response.Value == ProposalResponse.Rejected))
            reports[id] = ("declined", "递物已撤销或被拒收，双方物品未变");
        else
        {
            // 分屏背包同步可能晚于请求结束。
            var now = Game1.currentGameTime.TotalGameTime;
            p.Removed ??= now;
            if (now - p.Removed.Value < TimeSpan.FromSeconds(3)) return;
            reports[id] = ("unknown", "递物结果尚未核实，请核对双方背包，不要重复发送");
        }
        waiting.Remove(id);
    }
}
