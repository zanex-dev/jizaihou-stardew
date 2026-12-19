using System.Runtime.CompilerServices;
using System.Text.Json;
using StardewValley;
using StardewValley.Locations;
using StardewValley.Menus;
using StardewValley.Minigames;

namespace StardewBridge;

// 只接受原生入口已弹出的明确问题。没有通用的“回答是”。
internal static class Admission
{
    private sealed record Ticket(DialogueBox Box, string Name, int Price, int Balance, bool Coins, int Drops = -1);

    // 原版先开小游戏再淡出问答。小游戏运行时，旧问答的退场动画可能停到本局退出。
    private sealed record Exit(DialogueBox Box, Farmer Player, GameLocation Map);
    private static readonly ConditionalWeakTable<IMinigame, Exit> exits = new();

    internal static void Remember(DialogueBox box)
    {
        if (Game1.currentMinigame is { } game && Game1.activeClickableMenu == box &&
            box.transitioning && !box.transitioningBigger && !Game1.dialogueUp)
            exits.AddOrUpdate(game, new(box, Game1.player, Game1.currentLocation));
    }

    internal static bool InExitDialogue(IMinigame game) =>
        game != null && exits.TryGetValue(game, out var e) && Game1.player == e.Player && Game1.currentLocation == e.Map &&
        Game1.activeClickableMenu == e.Box && !Game1.dialogueUp && e.Box.isQuestion && e.Box.transitioning &&
        !e.Box.transitioningBigger && e.Box.characterDialogue == null && e.Box.GetChildMenu() == null;

    internal static void Replay(IMinigame previous)
    {
        if (InExitDialogue(previous)) Remember((DialogueBox)Game1.activeClickableMenu);
    }

    internal static bool IsTransitioning()
    {
        if (Game1.currentLocation is not (IslandSouthEastCave or MovieTheater) || Game1.eventUp)
            return Game1.IsFading();
        // 1.6.15 的 _update 正常结束小游戏后会留下 fadeIn=true、alpha=1。
        // 原版只在 globalFade 或 fadeToBlack 时推进淡入淡出，海盗洞和影院仍可原地重开。
        return Game1.globalFade || Game1.fadeToBlack || Game1.nonWarpFade || Game1.isWarping ||
            Game1.locationRequest != null || Game1.warpingForForcedRemoteEvent ||
            Game1.IsFading() && !(Game1.fadeIn && Game1.fadeToBlackAlpha == 1f);
    }

    private static Ticket Inspect()
    {
        if (Game1.currentMinigame != null || IsTransitioning() ||
            Game1.activeClickableMenu is not DialogueBox {isQuestion:true, characterDialogue:null} box ||
            box.transitioning || box.safetyTimer > 0 || box.GetChildMenu() != null ||
            box.responses == null || box.responses.Length < 2 || box.responseCC?.Count != box.responses.Length ||
            box.characterIndexInDialogue < box.getCurrentString().Length - 1) return null;
        var here = Game1.currentLocation;
        bool Yes() => box.responses.Length == 2 && box.responses[0].responseKey == "Yes" && box.responses[1].responseKey == "No";
        if (here.afterQuestion is { } cb)
            return !Game1.eventUp && here is MovieTheater && !here.hasTileAt(2,9,"Buildings") &&
                cb.Target == here && cb.GetInvocationList().Length == 1 &&
                cb.Method.Name == "tryToStartCraneGame" && cb.Method.DeclaringType == typeof(MovieTheater) && Yes()
                ? new(box, "抓娃娃", 500, Game1.player.Money, false) : null;
        string key = here.lastQuestionKey;
        if (!Game1.eventUp && here is IslandSouthEastCave && key == "DartsGame" && Yes() && IslandSouthEastCave.isPirateNight())
            return new(box, "飞镖", 0, Game1.player.Money, false, Game1.player.team.GetDroppedLimitedNutCount("Darts"));
        if (box.responses[0].responseKey != "Play" || box.responses[1].responseKey != "Leave") return null;
        if (Game1.eventUp && Game1.CurrentEvent?.isSpecificFestival("fall16") == true &&
            Game1.CurrentEvent.playerControlSequenceID == "fair" && box.responses.Length == 2 &&
            key is "slingshotGame" or "fishingGame")
            return new(box, key == "fishingGame" ? "展览会钓鱼" : "弹弓", 50, Game1.player.Money, false);
        if (!Game1.eventUp && here is Club &&
            (key == "CalicoJack" && box.responses.Length == 3 && box.responses[2].responseKey == "Rules" ||
             key == "CalicoJackHS" && box.responses.Length == 2))
            return new(box, "21 点", key == "CalicoJack" ? 100 : 1000, Game1.player.clubCoins, true);
        return null;
    }

    private static string Denied(Ticket t, Casino casino) => t.Price > t.Balance ? "余额不足" :
        t.Coins ? (t.Price > casino.Remaining ? "可用齐币额度不足" : null) : Budget.Blocked(t.Price);

    public static object Read(Casino casino)
    {
        if (Inspect() is not { } t)
        {
            if (Game1.currentLocation is not IslandSouthEastCave || Game1.currentMinigame != null || Game1.eventUp ||
                IsTransitioning() || Game1.activeClickableMenu is not null and not DialogueBox {isQuestion:false, characterDialogue:null})
                return null;
            // 读完胜利对白后游戏才请求掉落。队友也能拾取，不能把掉落数当成本席所得。
            int dropped = Game1.player.team.GetDroppedLimitedNutCount("Darts");
            var world = Game1.netWorldState.Value;
            int walnuts = world.GoldenWalnuts, found = world.GoldenWalnutsFound;
            string hint = dropped >= 3 ? "团队奖励已发完" : IslandSouthEastCave.isPirateNight()
                ? "获胜后读完对白，在飞镖手旁核对掉落" : "海盗在不下雨的偶数日晚上 8 点出现";
            return new { status = $"飞镖 · 团队金核桃掉落 {dropped}/3，岛上累计找到 {found} 个，现有 {walnuts} 个。{hint}",
                dropped, walnuts, found, actions = System.Array.Empty<object>() };
        }
        string unit = t.Coins ? "齐币" : "金";
        string label = t.Drops >= 0
            ? $"开始飞镖 · {t.Drops switch { 1 => 15, 2 => 10, _ => 20 }} 镖，团队已掉落 {t.Drops}/3" + (t.Drops >= 3 ? "，本局无核桃" : "")
            : $"{t.Name} · {(t.Coins ? "押" : "付")} {t.Price} {unit}";
        string blocked = Denied(t, casino);
        return new { status = $"{label}，现有 {t.Balance} {unit}" + (blocked == null ? "" : " · " + blocked),
            actions = blocked != null ? System.Array.Empty<object>() : new object[] {
                new { op="entry.play", label, confirm=true, args=new { t.Name, t.Price, t.Balance, t.Coins, t.Drops } } } };
    }

    public static string Run(Casino casino, JsonElement args)
    {
        if (Inspect() is not { } t || Denied(t, casino) != null || t.Name != args.GetProperty("Name").GetString() ||
            t.Balance != args.GetProperty("Balance").GetInt32() || t.Price != args.GetProperty("Price").GetInt32() ||
            t.Coins != args.GetProperty("Coins").GetBoolean() || t.Drops != args.GetProperty("Drops").GetInt32())
            return "报价已变化，请重新确认";
        var pt = t.Box.responseCC[0].bounds.Center;
        t.Box.performHoverAction(pt.X, pt.Y);
        if (t.Box.selectedResponse != 0) return "无法选中指定玩法，请在游戏里确认";
        t.Box.receiveLeftClick(pt.X, pt.Y);
        // 抓娃娃和展览会摊位要等淡出才启动，不能用旧问答给后续游戏放行。
        if (t.Coins && Game1.currentMinigame is CalicoJack || t.Drops >= 0 && Game1.currentMinigame is Darts)
            Remember(t.Box);
        if (t.Coins) return casino.Join(t.Price, t.Balance);
        if (t.Price == 0) return "已点击，请核对飞镖画面";
        return Game1.player.Money == t.Balance - t.Price
            ? $"已付 {t.Price} 金，余额 {Game1.player.Money} 金，请等入场" : "未核实扣费，请核对余额，勿重复提交";
    }
}
