using System;
using System.Collections.Generic;
using System.Runtime.CompilerServices;
using Microsoft.Xna.Framework;
using StardewModdingAPI;
using StardewValley;
using StardewValley.Objects;
using Stock = StardewValley.Object;

namespace StardewBridge;

// 房主单独指定的农场物资箱。房主与本地副屏各自持有物品实例，标记不能跨屏替用。
internal sealed class Depot
{
    private readonly Farm farm;
    private readonly Chest chest;
    private readonly int x, y;
    private readonly string stamp = Guid.NewGuid().ToString("N");
    private (string Id,long Count)? pending;
    private static readonly Point[] Sides = { new(0,-1),new(1,0),new(0,1),new(-1,0) };
    private const CollisionMask Obstacles = CollisionMask.Objects | CollisionMask.Buildings |
        CollisionMask.Furniture | CollisionMask.Characters | CollisionMask.TerrainFeatures | CollisionMask.LocationSpecific;

    private Depot(Farm farm, Chest chest, int x, int y)
    {
        this.farm = farm;
        this.chest = chest;
        this.x = x;
        this.y = y;
    }

    public string Where => $"农场 ({x},{y})";

    internal static bool Ordinary(Chest c, GameLocation map, Vector2 tile) =>
        c!=null && c.GetType()==typeof(Chest) && c.Location==map && c.TileLocation==tile &&
        c.playerChest.Value && !c.fridge.Value && !c.giftbox.Value && c.GlobalInventoryId==null &&
        c.SpecialChestType==Chest.SpecialChestTypes.None && c.QualifiedItemId is "(BC)130" or "(BC)232";

    private static Chest Find(Farm map, int x, int y)
    {
        var tile = new Vector2(x,y);
        return map.Objects.TryGetValue(tile,out var item) && item is Chest c && Ordinary(c,map,tile) ? c : null;
    }

    public static Depot Select(int x, int y)
    {
        if (!Context.IsWorldReady || !Context.IsMainPlayer || !Context.IsPlayerFree ||
            !Game1.player.IsLocalPlayer || Game1.currentLocation is not Farm map ||
            map!=Game1.getFarm() || map.NameOrUniqueName!="Farm") return null;
        var p=Game1.player.TilePoint;
        Chest box=null;
        if ((p.X!=x || p.Y!=y) && Math.Abs((long)p.X-x)<=1 && Math.Abs((long)p.Y-y)<=1)
            box=Find(map,x,y);
        if (box==null && (uint)Game1.player.FacingDirection<4)
        {
            var front=p+Sides[Game1.player.FacingDirection];
            (x,y)=(front.X,front.Y);
            box=Find(map,x,y);
        }
        return box==null || box.GetMutex().IsLocked() ? null : new Depot(map,box,x,y);
    }

    public bool Valid() => Context.IsWorldReady && Context.IsMainPlayer && Game1.getFarm()==farm &&
        farm.NameOrUniqueName=="Farm" && ReferenceEquals(Find(farm,x,y),chest);

    // 副屏在持锁前后都从仍生效的房主授权取原箱。当前分屏的 getFarm() 可能是另一副本。
    internal Chest Authorized(string grant,int tileX,int tileY)
    {
        return grant==stamp && x==tileX && y==tileY && farm.NameOrUniqueName=="Farm" &&
            ReferenceEquals(Find(farm,x,y),chest) && Synced() ? chest : null;
    }

    private bool Synced()
    {
        // 另一席和房主可能同时还持有旧库存。先等房主看到上一笔普通物资的实际余量。
        if (pending is { } last)
        {
            long count=0;
            foreach (var item in chest.Items)
                if (item?.QualifiedItemId==last.Id && item.Quality==0) count+=item.Stack;
            if (count!=last.Count) return false;
            pending=null;
        }
        return true;
    }

    internal void AwaitStock(string id,long count) => pending=(id,count);

    // 物品身份只跟随本地对象，换成同 ID、同数量的另一堆也不复用旧确认。不写入 modData。
    private sealed class Identity { public readonly string Id = Guid.NewGuid().ToString("N"); }
    private static readonly ConditionalWeakTable<Item,Identity> identities = new();
    internal static string Stamp(Item item) => identities.GetValue(item, _ => new Identity()).Id;

    // 仅表示普通堆叠。具体允许存放、取用或消耗的 ID 还须按各玩法分别核对。
    internal static bool Safe(Item item) => item?.Quality==0 && Plain(item);

    internal static bool Plain(Item item)
    {
        if (item is not Stock o || o.GetType()!=typeof(Stock) || o.Quality is not (0 or 1 or 2 or 4) || o.Stack<=0 ||
            o.IsRecipe || o.specialItem || o.questItem.Value || !string.IsNullOrEmpty(o.questId.Value) ||
            !string.IsNullOrEmpty(o.orderData.Value) || o.heldObject.Value!=null || o.preserve.Value!=null ||
            o.modData.Any()) return false;
        var id=o.QualifiedItemId;
        if (id=="(BC)71") return true;
        if (id==null || id.Length<4 || !id.StartsWith("(O)",StringComparison.Ordinal)) return false;
        for (int i=3;i<id.Length;i++) if (id[i]<'0' || id[i]>'9') return false;
        return true;
    }

    internal static object ItemView(Item item, int slot) => new {
        slot, id=item.QualifiedItemId, name=item.Name, displayName=item.DisplayName,
        type=item.GetType().FullName, objectItem=item is Stock, quality=item.Quality, count=item.Stack,
        maxStack=item.maximumStackSize(),
        plain=Plain(item) && !item.isLostItem && string.IsNullOrEmpty(item.SetFlagOnPickup),
        safe=Safe(item), stamp=Stamp(item)
    };

    internal static object Supply(Item item, int slot, int? limit=null)
    {
        if (item==null) return null;
        string id=item.QualifiedItemId, stamp=Stamp(item);
        int count=item.Stack;
        return limit.HasValue ? new {id,slot,count,stamp,limit} : new {id,slot,count,stamp};
    }

    public object Read()
    {
        if (!Valid()) return null;
        var stands=new List<int[]>(4);
        int[] stand=null;
        foreach (var side in Sides)
        {
            var p=new Point(x,y)+side;
            var tile=p.ToVector2();
            if (!farm.isTileOnMap(p.X,p.Y) || !farm.isTilePassable(tile) || farm.IsTileOccupiedBy(tile,Obstacles) ||
                farm.doesTileHaveProperty(p.X,p.Y,"TouchAction","Back")!=null) continue;
            int[] pos={p.X,p.Y};
            stands.Add(pos);
            if (stand==null && !farm.IsTileOccupiedBy(tile,CollisionMask.Farmers)) stand=pos;
        }
        int used=0, capacity=chest.GetActualCapacity();
        var items=new List<object>();
        var stock=new Dictionary<string,long>();
        for (int slot=0;slot<chest.Items.Count;slot++)
        {
            var item=chest.Items[slot];
            if (item==null) continue;
            used++;
            items.Add(ItemView(item,slot));
            if (Safe(item)) stock[item.QualifiedItemId]=stock.GetValueOrDefault(item.QualifiedItemId)+item.Stack;
        }
        return new {stamp,map=farm.NameOrUniqueName,x,y,stand,stands,locked=chest.GetMutex().IsLocked(),syncing=!Synced(),
            capacity,space=Math.Max(0,capacity-used),items,stock};
    }
}
