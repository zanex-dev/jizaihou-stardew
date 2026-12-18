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
    public IReadOnlyDictionary<string, int> ClubCoins { get; set; }
    public IReadOnlyDictionary<string, int> StarTokens { get; set; }

    private static Budget limits = new();
    public static void Load(IModHelper helper)
    {
        limits = helper.ReadConfig<Budget>();
        Seats.Configure(limits.Names);
    }

    public static string Blocked(int cost)
    {
        int cap = Seats.Current() switch
        {
            "p1" => limits.P1, "p2" => limits.P2, "p3" => limits.P3, "p4" => limits.P4, _ => 0
        };
        if (cost <= 0 || cap == -1 || cost <= cap) return null;
        return $"本席单笔上限 {System.Math.Max(0, cap)} 金，超限项目不可操作";
    }

    public static int ClubLimit() => TokenLimit(limits.ClubCoins);
    public static int WheelLimit() => TokenLimit(limits.StarTokens);

    private static int TokenLimit(IReadOnlyDictionary<string, int> values)
    {
        var seat = Seats.Current();
        return seat != null && values != null && values.TryGetValue(seat, out int n)
            ? System.Math.Max(0, n) : 0;
    }
}
