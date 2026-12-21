using System;
using System.Collections.Generic;

namespace StardewBridge;

// 一次房主确认只对应一个角色和一个本地实例。失效后必须重新确认。
internal sealed class SeatBinding
{
    public readonly record struct World(string Save, string Session, long Host);
    // 房主的完整名册，包含 p1 和离线农场工。远程玩家与未能核实的屏均传 null。
    public readonly record struct Player(long Id, string Name, bool Customized, bool HasCabin, bool Online, int? Screen);
    // 在待核实的副屏自己的更新中读取。
    public readonly record struct Local(int Screen, long Id, string Name, bool Ready, bool IsLocal, bool Main, bool Split);
    public enum Issue { None, Configuration, Host, Ambiguous, Missing, Unclaimed, NoCabin }

    public World Farm { get; }
    public string Seat { get; }
    public long Farmer { get; }
    public int Screen { get; }
    public bool Bound { get; private set; }
    private readonly string name;
    private bool revoked;

    public SeatBinding(World farm, string seat, Player approved, int screen)
    {
        Farm = farm;
        Seat = seat;
        Farmer = approved.Id;
        name = approved.Name;
        Screen = screen;
    }

    // 发现候选也要查离线重名。在线状态由调用方区分「待加入」和「已占用」。
    public static Issue Find(World farm, IReadOnlyDictionary<string, string> names, string seat,
        IReadOnlyList<Player> roster, out Player candidate)
    {
        candidate = default;
        if (seat is not ("p2" or "p3" or "p4") || names == null || !names.TryGetValue(seat, out string wanted) ||
            string.IsNullOrWhiteSpace(wanted) || wanted != wanted.Trim())
            return Issue.Configuration;
        if (farm.Host == 0 || string.IsNullOrWhiteSpace(farm.Save) || string.IsNullOrWhiteSpace(farm.Session) || roster == null)
            return Issue.Host;

        bool Same(string value) => string.Equals(value?.Trim(), wanted, StringComparison.OrdinalIgnoreCase);
        foreach (var pair in names)
            if (pair.Key != seat && Same(pair.Value)) return Issue.Ambiguous;

        bool host = false, found = false;
        Player match = default;
        foreach (var player in roster)
        {
            if (player.Id == farm.Host)
            {
                if (host || !player.Online || player.Screen != 0) return Issue.Host;
                host = true;
            }
            if (!Same(player.Name)) continue;
            if (found || player.Id == farm.Host || player.Name != wanted) return Issue.Ambiguous;
            found = true;
            match = player;
        }
        if (!host) return Issue.Host;
        if (!found || match.Id == 0) return Issue.Missing;
        if (!match.Customized) return Issue.Unclaimed;
        if (!match.HasCabin) return Issue.NoCabin;
        foreach (var other in roster)
            if (other.Name != wanted && (other.Id == match.Id || match.Screen != null && other.Screen == match.Screen))
                return Issue.Ambiguous;
        candidate = match;
        return Issue.None;
    }

    // 加载时先等该屏就绪。首次核实及后续每次发输入前，都用新采样检查。
    public bool Check(World current, IReadOnlyDictionary<string, string> names, IReadOnlyList<Player> roster, Local local)
    {
        if (revoked) return false;
        if (current != Farm || Screen <= 0 || !local.Ready || !local.IsLocal || local.Main || !local.Split ||
            local.Screen != Screen || local.Id != Farmer || local.Name != name ||
            Find(current, names, Seat, roster, out var actor) != Issue.None || actor.Id != Farmer ||
            actor.Name != name || !actor.Online || actor.Screen != Screen)
            Revoke();
        else Bound = true;
        return Bound;
    }

    public bool Owns(int screen, long farmer) => Bound && Screen == screen && Farmer == farmer;

    public void Revoke()
    {
        revoked = true;
        Bound = false;
    }
}
