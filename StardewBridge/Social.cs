using System;
using System.Collections.Generic;
using System.Text.Json;
using StardewModdingAPI;
using StardewValley;
using StardewValley.Events;
using StardewValley.Menus;

namespace StardewBridge;

internal static class Social
{
    private sealed record Invitation(Farmer From, Farmer To, GameLocation Map, Item Ring, int Slot, int Day)
    {
        public readonly string Token = Guid.NewGuid().ToString("N");
        public bool Current(Farmer from, Farmer to) =>
            From == from && To == to && Map == Game1.currentLocation && ReferenceEquals(Ring, from.CurrentItem)
            && Slot == from.CurrentToolIndex && Day == Game1.Date.TotalDays;
    }

    // 每屏只保留当前可选对象。真正的同意或拒绝始终由原生对话处理。
    private static readonly Dictionary<long, List<Invitation>> offers = new();
    private static readonly Dictionary<long, (DialogueBox Box, Farmer To)> asking = new();

    public static void Reset()
    {
        offers.Clear();
        asking.Clear();
    }

    private static bool Single(Farmer f) => !f.isMarriedOrRoommates() && !f.isEngaged();

    // 玩家之间的提议由原版和本人处理，NPC 走访也要让出本席。
    internal static bool HasProposal(Farmer who) =>
        who.team.GetIncomingProposal()!=null || who.team.GetOutgoingProposal()!=null;

    private static bool CanAsk(Farmer who) =>
        Context.IsPlayerFree && Game1.IsMultiplayer && Game1.CurrentEvent == null && Game1.farmEvent == null
        && Game1.activeClickableMenu == null && who.IsLocalPlayer && who.CanMove && !who.isRidingHorse()
        && !HasProposal(who)
        && who.TemporaryItem == null && who.CurrentItem?.QualifiedItemId == "(O)801" && who.CurrentItem.Stack > 0
        && Single(who);

    private static bool Nearby(Farmer who, Farmer target)
    {
        if (target == null || who.UniqueMultiplayerID == target.UniqueMultiplayerID ||
            !target.isActive() || target.hidden.Value || target.currentLocation != Game1.currentLocation ||
            !Single(target)) return false;
        var a = who.TilePoint;
        var b = target.TilePoint;
        return Math.Max(Math.Abs(a.X - b.X), Math.Abs(a.Y - b.Y)) == 1;
    }

    private static object Player(Farmer f) => new { id = f.UniqueMultiplayerID.ToString(), name = f.Name };

    private static bool Family(Proposal p) => p != null && !p.canceled.Value &&
        p.response.Value == ProposalResponse.None &&
        p.proposalType.Value is ProposalType.Marriage or ProposalType.Baby;

    public static object Read()
    {
        var actions = new List<object>();
        if (!Context.IsWorldReady || !Game1.player.IsLocalPlayer)
            return new { status = "等待玩家进入游戏", actions };
        var who = Game1.player;
        long id = who.UniqueMultiplayerID;
        offers.Remove(id, out var previous);
        var incoming = who.team.GetIncomingProposal();
        var outgoing = who.team.GetOutgoingProposal();
        var box = Game1.activeClickableMenu as DialogueBox;
        if (asking.TryGetValue(id, out var ask))
        {
            if (ask.Box == box && box.isQuestion)
                return new { status = $"请 {who.Name} 在游戏里决定是否向 {ask.To.Name} 求婚",
                    kind = "Marriage", phase = "question", from = Player(who), to = Player(ask.To), actions };
            asking.Remove(id);
        }
        if (Family(incoming) || Family(outgoing))
        {
            bool receiving = Family(incoming);
            var p = receiving ? incoming : outgoing;
            var from = p.sender.Value;
            var to = p.receiver.Value;
            if (from == null || to == null || (receiving ? to : from).UniqueMultiplayerID != id)
                return new { status = "家庭提议的参与者已变化，请查看游戏", actions };
            bool marriage = p.proposalType.Value == ProposalType.Marriage;
            bool eligible = from.isActive() && to.isActive() && (marriage ? Single(from) && Single(to)
                : who.team.GetSpouse(from.UniqueMultiplayerID) == to.UniqueMultiplayerID);
            string topic = marriage ? "求婚" : "生育或领养提议";
            string status = !eligible ? "家庭提议资格已变化，请查看游戏" :
                receiving ? $"收到 {from.Name} 的{topic}，请 {who.Name} 在原生提示里亲自决定" :
                $"已向 {to.Name} 发出{topic}，等待本人答复";
            return new { status, kind = p.proposalType.Value.ToString(), phase = receiving ? "incoming" : "outgoing",
                eligible, from = Player(from), to = Player(to), actions };
        }

        // 玩家家庭问题和动物出生共用 QuestionEvent，只认绑定本次事件的提问框。
        if (Game1.farmEvent is QuestionEvent question && box?.isQuestion == true &&
            ReferenceEquals(Game1.currentLocation?.afterQuestion?.Target, question) &&
            who.team.GetSpouse(id) is long partnerId && Game1.GetPlayer(partnerId, true) is Farmer partner)
            return new { status = $"请 {who.Name} 在游戏里决定是否向 {partner.Name} 提议生育或领养",
                kind = "Baby", phase = "question", from = Player(who), to = Player(partner),
                question = box.getCurrentString(), actions };

        if (CanAsk(who))
        {
            var current = new List<Invitation>();
            foreach (var target in Game1.currentLocation.farmers)
            {
                if (!Nearby(who, target)) continue;
                var invite = previous?.Find(o => o.Current(who, target)) ??
                    new Invitation(who, target, Game1.currentLocation, who.CurrentItem, who.CurrentToolIndex, Game1.Date.TotalDays);
                current.Add(invite);
                actions.Add(new { op = "social.propose", label = $"{who.Name} 向 {target.Name} 求婚（双方同意后消耗婚戒 ×1）",
                    args = new { token = invite.Token }, confirm = true });
            }
            offers[id] = current;
        }
        return new { status = actions.Count == 0 ? "求婚需两位单身玩家相邻，发起人手持婚戒" :
            "只打开求婚询问，双方分别在游戏中决定", player = Player(who), actions };
    }

    public static string Run(string op, JsonElement args)
    {
        if (op != "social.propose" || !Context.IsWorldReady || args.ValueKind != JsonValueKind.Object ||
            !args.TryGetProperty("token", out var key) || key.ValueKind != JsonValueKind.String)
            return "家庭选择请当事人在游戏内操作";
        var who = Game1.player;
        long id = who.UniqueMultiplayerID;
        if (!offers.TryGetValue(id, out var choices) || choices.Find(o => o.Token == key.GetString()) is not Invitation invite)
            return "本次求婚选项已失效";
        offers.Remove(id);
        var target = invite.To;
        if (!CanAsk(who) || !invite.Current(who, target) || !Nearby(who, target) ||
            Game1.GetPlayer(target.UniqueMultiplayerID, true) != target)
            return "玩家、婚戒或场景已改变，请重新确认";
        if (!target.checkAction(who, Game1.currentLocation) ||
            Game1.activeClickableMenu is not DialogueBox { isQuestion: true } box)
            return "未打开原生求婚询问，请查看游戏";
        asking[id] = (box, target);
        return $"已打开询问，请 {who.Name} 亲自选择是否向 {target.Name} 求婚";
    }
}
