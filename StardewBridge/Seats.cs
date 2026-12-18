using System;
using System.Collections.Generic;
using System.Collections.ObjectModel;
using StardewModdingAPI;
using StardewValley;

namespace StardewBridge;

internal static class Seats
{
    // 只读缺省值避免 JSON 反序列化时把自定义名单合并进旧名单。
    public static readonly IReadOnlyDictionary<string, string> Defaults =
        new ReadOnlyDictionary<string, string>(new Dictionary<string, string> { ["p2"]="Codex", ["p3"]="Gemini" });
    private static IReadOnlyDictionary<string, string> names = Defaults;

    public static void Configure(IReadOnlyDictionary<string, string> configured) =>
        names = configured ?? new Dictionary<string, string>();

    // 按角色名匹配，不依赖重连时可能改变的分屏编号。歧义时不授予任何同名席位。
    public static string Name(string seat)
    {
        if (seat is not ("p2" or "p3" or "p4") || !names.TryGetValue(seat, out var name) ||
            string.IsNullOrWhiteSpace(name) || name != name.Trim()) return null;
        bool Same(string other) => string.Equals(name, other?.Trim(), StringComparison.OrdinalIgnoreCase);
        if (Same(Game1.MasterPlayer?.Name)) return null;
        foreach (var pair in names)
            if (pair.Key != seat && Same(pair.Value)) return null;
        bool found = false;
        foreach (var farmer in Game1.getOnlineFarmers())
            if (Same(farmer.Name))
            {
                if (found || farmer.Name != name) return null;
                found = true;
            }
        return name;
    }

    public static bool Any => Name("p2") != null || Name("p3") != null || Name("p4") != null;

    public static string Current()
    {
        if (!Game1.player.IsLocalPlayer) return null;
        if (Context.IsMainPlayer) return "p1";
        if (!Context.IsSplitScreen) return null;
        foreach (var pair in names)
            if (pair.Value == Game1.player.Name && Name(pair.Key) != null) return pair.Key;
        return null;
    }
}
