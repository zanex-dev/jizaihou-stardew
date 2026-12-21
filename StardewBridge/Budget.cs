using System.Collections.Generic;
using StardewModdingAPI;
using StardewValley;

namespace StardewBridge;

internal sealed class Budget
{
    // 单次金币上限。只有 -1 表示不限，免费和退款不占用额度。
    public int P1 { get; set; } = -1;
    public int P2 { get; set; }
    public int P3 { get; set; }
    public int P4 { get; set; }
    public IReadOnlyDictionary<string, string> Names { get; set; } = Seats.Defaults;
    public IReadOnlyDictionary<string, int[]> Plots { get; set; }
    public IReadOnlyDictionary<string, int> ClubCoins { get; set; }
    public IReadOnlyDictionary<string, int> StarTokens { get; set; }
    public IReadOnlyDictionary<string, int> CavernStairs { get; set; }
    public IReadOnlyDictionary<string, int> CalicoEggs { get; set; }
    public IReadOnlyDictionary<string, int> FairGold { get; set; }
    public IReadOnlyDictionary<string, int> FairPrizes { get; set; }

    private static Budget limits = new();
    public static void Load(IModHelper helper)
    {
        limits = helper.ReadConfig<Budget>();
        Seats.Configure(limits.Names);
        if (!limits.ValidPlots()) limits.Plots = null;
    }

    // 旧配置仍能使用原有按钮。自动田间动作要求整份责任田配置有效，边界均包含在内。
    private bool ValidPlots()
    {
        if (Plots == null || Names == null || Plots.Count != Names.Count) return false;
        var seen = new HashSet<string>(System.StringComparer.OrdinalIgnoreCase);
        foreach (var (id, p) in Plots)
        {
            if (id is not ("p2" or "p3" or "p4") || !Names.TryGetValue(id, out var actor) ||
                string.IsNullOrWhiteSpace(actor) || actor != actor.Trim() || !seen.Add(actor) ||
                p is not { Length:4 } || p[0] < 0 || p[1] < 0 || p[2] > 300 || p[3] > 300 ||
                p[0] > p[2] || p[1] > p[3]) return false;
        }
        foreach (var (a, p) in Plots)
            foreach (var (b, q) in Plots)
                if (string.CompareOrdinal(a,b) < 0 && p[0] <= q[2] && p[1] <= q[3] &&
                    p[2] >= q[0] && p[3] >= q[1]) return false;
        return true;
    }

    internal static int[] Plot(string seat, string name) =>
        seat is "p2" or "p3" or "p4" && limits.Plots != null &&
        limits.Plots.TryGetValue(seat, out var plot) && limits.Names[seat] == name ? (int[])plot.Clone() : null;

    public static int GoldLimit()
    {
        int cap = Seats.Current() switch
        {
            "p1" => limits.P1, "p2" => limits.P2, "p3" => limits.P3, "p4" => limits.P4, _ => 0
        };
        return cap == -1 ? int.MaxValue : System.Math.Max(0, cap);
    }

    public static string Blocked(int cost)
    {
        int cap = GoldLimit();
        return cost <= cap ? null : $"本席单笔上限 {cap} 金，超限项目不可操作";
    }

    // 展览会占卜和买币同时受通用金币上限约束。兑奖额度与转盘下注分开。
    public static int FairGoldLimit() => System.Math.Min(GoldLimit(), TokenLimit(limits.FairGold));
    public static int FairPrizeLimit() => TokenLimit(limits.FairPrizes);
    public static int ClubLimit() => TokenLimit(limits.ClubCoins);
    public static int WheelLimit() => TokenLimit(limits.StarTokens);
    public static int StairLimit() => TokenLimit(limits.CavernStairs);
    public static int EggLimit() => TokenLimit(limits.CalicoEggs);

    private static int TokenLimit(IReadOnlyDictionary<string, int> values)
    {
        var seat = Seats.Current();
        return seat != null && values != null && values.TryGetValue(seat, out int n)
            ? System.Math.Max(0, n) : 0;
    }
}
