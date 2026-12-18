using System.Text.Json;
using StardewValley;
using StardewValley.Locations;
using StardewValley.Menus;

namespace StardewBridge;

// 只接受原生入口已弹出的明确问题。没有通用的“回答是”。
internal static class Admission
{
    private sealed record Ticket(DialogueBox Box, string Name, int Price, int Balance, bool Coins);

    private static Ticket Inspect()
    {
        if (Game1.currentMinigame != null || Game1.IsFading() ||
            Game1.activeClickableMenu is not DialogueBox {isQuestion:true, characterDialogue:null} box ||
            box.transitioning || box.safetyTimer > 0 || box.responses == null || box.responses.Length < 2 ||
            box.responseCC?.Count != box.responses.Length) return null;
        var here = Game1.currentLocation;
        bool Yes() => box.responses.Length == 2 && box.responses[0].responseKey == "Yes" && box.responses[1].responseKey == "No";
        if (here.afterQuestion is { } cb)
            return !Game1.eventUp && here is MovieTheater && cb.Target == here && cb.GetInvocationList().Length == 1 &&
                cb.Method.Name == "tryToStartCraneGame" && cb.Method.DeclaringType == typeof(MovieTheater) && Yes()
                ? new(box, "抓娃娃", 500, Game1.player.Money, false) : null;
        string key = here.lastQuestionKey;
        if (!Game1.eventUp && here is IslandSouthEastCave && key == "DartsGame" && Yes())
            return new(box, "飞镖", 0, Game1.player.Money, false);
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
        if (Inspect() is not { } t) return null;
        string unit = t.Coins ? "齐币" : "金";
        string label = t.Price == 0 ? $"开始{t.Name}" : $"{t.Name} · {(t.Coins ? "押" : "付")} {t.Price} {unit}";
        string blocked = Denied(t, casino);
        return new { status = $"{label}，现有 {t.Balance} {unit}" + (blocked == null ? "" : " · " + blocked),
            actions = blocked != null ? System.Array.Empty<object>() : new object[] {
                new { op="entry.play", label, confirm=true, args=new { t.Name, t.Price, t.Balance, t.Coins } } } };
    }

    public static string Run(Casino casino, JsonElement args)
    {
        if (Inspect() is not { } t || Denied(t, casino) != null || t.Name != args.GetProperty("Name").GetString() ||
            t.Balance != args.GetProperty("Balance").GetInt32() || t.Price != args.GetProperty("Price").GetInt32() ||
            t.Coins != args.GetProperty("Coins").GetBoolean()) return "报价已变化，请重新确认";
        var pt = t.Box.responseCC[0].bounds.Center;
        t.Box.performHoverAction(pt.X, pt.Y);
        if (t.Box.selectedResponse != 0) return "无法选中指定玩法，请在游戏里确认";
        t.Box.receiveLeftClick(pt.X, pt.Y);
        if (t.Coins) return casino.Join(t.Price, t.Balance);
        if (t.Price == 0) return "已点击，请核对飞镖画面";
        return Game1.player.Money == t.Balance - t.Price
            ? $"已付 {t.Price} 金，余额 {Game1.player.Money} 金，请等入场" : "未核实扣费，请核对余额，勿重复提交";
    }
}
