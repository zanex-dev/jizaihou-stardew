using System;
using System.IO;
using Microsoft.Xna.Framework;
using StardewModdingAPI;
using StardewValley;
using StardewValley.Objects;

namespace StardewBridge;

internal sealed class PotOrder
{
    private readonly string id, to, map;
    private readonly int x, y;
    private readonly long owner;
    private readonly GameLocation origin;
    private readonly CrabPot selected;
    private bool pending;
    public bool Cancelled { get; set; }
    public bool Paused { get; set; }
    public bool Daily { get; set; }
    public object Ticket { get; private set; }
    public object Target { get; }
    public object Receipt { get; private set; }
    public bool At(string location, int tileX, int tileY) => map == location && x == tileX && y == tileY;
    public object Snapshot() => new { ticket = Ticket, receipt = Receipt, daily = Daily, pending,
        owner = owner.ToString(System.Globalization.CultureInfo.InvariantCulture) };

    public void Assign((int x,int y) tile)
    {
        Shore = tile;
        var at = new { map, tile.x, tile.y };
        Ticket = new { id, at, to, pot = Target };
    }

    private bool Original() => origin.Objects.TryGetValue(new Vector2(x, y), out var actual) &&
                               ReferenceEquals(actual, selected);

    public PotOrder NextDay()
    {
        if (!Daily || Cancelled || !Original() || selected.owner.Value != owner && owner != 0) return null;
        var next = new PotOrder(Guid.NewGuid().ToString("N"), to, x, y, selected, origin) { Daily = true };
        next.Assign(Shore);
        return next;
    }

    private (int x,int y) Shore { get; set; }
    private bool AtShore()
    {
        var p = Game1.player.TilePoint;
        return Game1.currentLocation.NameOrUniqueName == map && p.X == Shore.x && p.Y == Shore.y;
    }

    private PotOrder(string id, string to, int x, int y, CrabPot pot, GameLocation location)
    {
        this.id = id;
        this.to = to;
        this.x = x;
        this.y = y;
        origin = location;
        selected = pot;
        owner = pot.owner.Value;
        map = location.NameOrUniqueName;
        Target = new { x, y };
    }

    public static PotOrder Select(string id, string to, int x, int y)
    {
        if (!Context.IsWorldReady || !Context.IsMainPlayer || !Context.IsPlayerFree ||
            !Game1.player.IsLocalPlayer || Game1.timeOfDay >= 2200 ||
            (to == "auto" ? !Seats.Any : Seats.Name(to) == null) ||
            !Guid.TryParseExact(id, "N", out var parsed) || parsed.ToString("N") != id)
            return null;

        var p = Game1.player.TilePoint;
        if ((p.X == x && p.Y == y) || Math.Abs((long)p.X - x) > 1 || Math.Abs((long)p.Y - y) > 1 ||
            !Game1.currentLocation.Objects.TryGetValue(new Vector2(x, y), out var obj) ||
            obj is not CrabPot pot || (pot.owner.Value != 0 && pot.owner.Value == Game1.player.UniqueMultiplayerID))
            return null;
        var order = new PotOrder(id, to, x, y, pot, Game1.currentLocation);
        order.Assign((p.X, p.Y));
        return order;
    }

    // 各分屏在同一游戏主线程依次执行。按名字认席位，重连后 ScreenId 可能变化。
    public void Tick(BaitChest chest = null)
    {
        if (Cancelled || Paused || pending || Receipt != null || !Context.IsWorldReady || Context.IsMainPlayer || !Context.IsSplitScreen ||
            !Game1.player.IsLocalPlayer || !Context.IsPlayerFree)
            return;
        string seat = Seats.Current();
        if (seat == null || (to != "auto" && to != seat)) return;

        var flag = new FileInfo(Path.Combine(Path.GetTempPath(), $"stardew-trio-{id}-{seat}.ready"));
        if (!flag.Exists || flag.Length != 0 || (flag.Attributes & FileAttributes.ReparsePoint) != 0) return;

        // 分屏有各自的对象实例，按选中时的图名、格子和归属复核。
        string text = "蟹笼操作结果未知，请检查背包和蟹笼";
        try
        {
            var here = Game1.currentLocation;
            if (Game1.timeOfDay >= 2200) text = "已到晚上十点，未操作蟹笼";
            else if (here.NameOrUniqueName != map) text = "不在指定地图，未操作蟹笼";
            else if (!AtShore()) text = "已离开委托岸格，未操作蟹笼";
            else if (!Original() || !here.Objects.TryGetValue(new Vector2(x, y), out var obj) ||
                     obj is not CrabPot pot || pot.owner.Value != owner)
                text = "蟹笼已移走或归属变化，未操作";
            else
            {
                text = CrabPots.Tend(x, y, out bool needsBait);
                if (needsBait && chest != null)
                {
                    pending = true;
                    var prefix = text;
                    chest.Supply(x, y,
                        () => !Cancelled && !Paused && AtShore() && Original() && Seats.Current() == seat && File.Exists(flag.FullName)
                              && Game1.timeOfDay < 2200,
                        message =>
                        {
                            Receipt = new { id, seat, text = prefix + message };
                            pending = false;
                        });
                }
                else if (needsBait) text += "背包里没有鱼饵";
            }
        }
        finally
        {
            // 原生调用若抛错，仍让 SMAPI 记录异常，但下一帧绝不补做第二次。
            if (!pending && Receipt == null) Receipt = new { id, seat, text };
        }
    }
}
