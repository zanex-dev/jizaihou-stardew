using System;
using System.Collections.Generic;
using System.Text.Json.Serialization;
using Microsoft.Xna.Framework;
using StardewValley;
using StardewValley.GameData.Crops;
using StardewValley.TerrainFeatures;
using StardewValley.Tools;

namespace StardewBridge;

internal static class FarmRoutine
{
    // 快照只带坐标和待办标志，避免为农场的每一格分配对象或保留游戏引用。
    private readonly record struct Cell(int x, int y, bool water, bool harvest,
        [property: JsonIgnore(Condition=JsonIgnoreCondition.WhenWritingNull)] string produce);
    private readonly record struct Soil(int x, int y, bool wet, int weeds);

    // 只读周围八格。收集包种子优先落在杂草少的地方，助手不借此清障。
    private static int NearbyWeeds(Farm farm, int x, int y)
    {
        int n = 0;
        for (int dx = -1; dx <= 1; dx++)
            for (int dy = -1; dy <= 1; dy++)
                if ((dx != 0 || dy != 0) && farm.Objects.TryGetValue(new Vector2(x+dx,y+dy),out var item)
                    && item.IsWeeds()) n++;
        return n;
    }
    private sealed record Seed(string id, string name, int days, int price, int regrow, int qty, int value, bool giantSafe);
    // 普通种子及对应收成。策略和当季可买的原价由农活控制器再核对。
    private static readonly Dictionary<string,string> Products = new()
    {
        ["472"]="24",  ["475"]="192", ["429"]="597", ["427"]="591",
        ["484"]="264", ["480"]="256", ["481"]="258", ["482"]="260",
        ["491"]="278", ["488"]="272", ["492"]="280", ["493"]="282",
        ["487"]="270", ["485"]="266", ["453"]="376", ["431"]="421", ["455"]="593", ["425"]="595",
        ["474"]="190", ["479"]="254", ["490"]="276"
    };
    private const CollisionMask Obstacles = CollisionMask.Objects | CollisionMask.Buildings |
        CollisionMask.Furniture | CollisionMask.Characters | CollisionMask.Farmers | CollisionMask.LocationSpecific;
    private static readonly Point[] Directions = { new(0,-1), new(1,0), new(0,1), new(-1,0) };

    private static Seed Variety(string id, string product)
    {
        if (!Game1.cropData.TryGetValue(id,out var crop) || crop.Seasons?.Contains(Game1.season) != true ||
            crop.HarvestItemId != product || crop.HarvestMethod != HarvestMethod.Grab ||
            crop.IsRaised || crop.IsPaddyCrop || crop.HarvestMinStack <= 0 || crop.HarvestMinQuality != 0 ||
            crop.PlantableLocationRules?.Count > 0 ||
            !Game1.objectData.TryGetValue(product,out var produce) || produce.Price <= 0 ||
            crop.DaysInPhase == null || !Game1.objectData.TryGetValue(id,out var item) ||
            string.IsNullOrWhiteSpace(item.Name) || item.Price <= 0 || item.Price > int.MaxValue/2) return null;
        var giants = GiantCrop.GetGiantCropsFor("(O)"+product);
        string expected = product switch { "190"=>"Cauliflower", "254"=>"Melon", "276"=>"Pumpkin", _=>null };
        if (expected==null ? giants.Count!=0 : giants.Count!=1 || giants[0].Key!=expected ||
            giants[0].Value.FromItemId!="(O)"+product || giants[0].Value.TileSize!=new Point(3,3)) return null;
        int days = 0;
        foreach (int length in crop.DaysInPhase)
        {
            if (length < 0 || length > 28-days) return null;
            days += length;
        }
        return days > 0 ? new Seed(id,item.Name,days,item.Price*2,Math.Max(0,crop.RegrowDays),
                                   crop.HarvestMinStack,produce.Price,expected!=null) : null;
    }

    // plot 的上限为 300。按行压缩 [y,起点,终点]，每次重新检查人物、掉落物和地形变化。
    private static List<int[]> Tillable(Farm farm)
    {
        var rows = new List<int[]>();
        var back = farm.Map?.GetLayer("Back");
        if (back == null) return rows;
        int width = Math.Min(back.LayerWidth,301), height = Math.Min(back.LayerHeight,301);
        bool Bare(int x, int y)
        {
            var tile = back.Tiles[x,y];
            if (tile == null || (!tile.Properties.ContainsKey("Diggable") && !tile.TileIndexProperties.ContainsKey("Diggable")))
                return false;
            var pos = new Vector2(x,y);
            // 锄头会先对物件和地形生效，所以连可走的草、地板和考古点也必须排除。
            return !farm.terrainFeatures.ContainsKey(pos) && !farm.Objects.ContainsKey(pos) &&
                !farm.IsTileBlockedBy(pos,CollisionMask.All,CollisionMask.None,false) && !farm.isWaterTile(x,y) &&
                farm.doesTileHaveProperty(x,y,"TouchAction","Back") == null &&
                farm.doesTileHaveProperty(x,y,"Diggable","Back") == "T";
        }
        for (int y=0;y<height;y++)
        {
            int start = -1;
            for (int x=0;x<=width;x++)
            {
                if (x < width && Bare(x,y))
                {
                    if (start < 0) start = x;
                }
                else if (start >= 0)
                {
                    rows.Add(new[] { y,start,x-1 });
                    start = -1;
                }
            }
        }
        return rows;
    }

    private static string Produce(Crop crop)
    {
        // 与 Crop.harvest 读取同一份实时收成。只认能核对到普通物品表的 ID。
        string id = crop.indexOfHarvest.Value;
        if (string.IsNullOrWhiteSpace(id)) return null;
        if (id.StartsWith("(O)",StringComparison.Ordinal)) id = id[3..];
        return Game1.objectData.ContainsKey(id) ? "(O)"+id : null;
    }

    public static object Read()
    {
        var farm = Game1.getFarm();
        if (farm == null) return null;
        var catalog = new List<Seed>(4);
        foreach (var (id,product) in Products)
            if (Variety(id,product) is Seed option) catalog.Add(option);
        string basic = Game1.season switch { Season.Spring=>"472", Season.Summer=>"484", Season.Fall=>"491", _=>null };
        var preferred = catalog.Find(s => s.id == basic);
        var seed = preferred == null ? null : new { preferred.id, preferred.name, preferred.days, preferred.price };
        var empty = new List<Soil>();
        var crops = new List<Cell>();
        var planted = new Dictionary<string,int>();
        var giantRisk = new HashSet<string>();
        foreach (var pair in farm.terrainFeatures.Pairs)
        {
            if (pair.Value is not HoeDirt dirt) continue;
            var crop = dirt.crop;
            var produce = crop==null ? null : Produce(crop);
            // TryGrowGiantCrop 逐格比较产物编号，死株或暂时被挡住的株也要阻止再播同类。
            if (produce is "(O)190" or "(O)254" or "(O)276") giantRisk.Add(produce);
            if (crop == null ? catalog.Count == 0 : crop.dead.Value || crop.forageCrop.Value) continue;
            bool wild = crop?.isWildSeedCrop()==true;
            if (produce!=null && !wild) planted[produce]=planted.GetValueOrDefault(produce)+1;
            // 原版 needsWatering 会区分一次性作物和成熟后仍需浇水的再生作物。
            bool wet = dirt.isWatered();
            bool water = crop != null && !wet && dirt.needsWatering();
            bool harvest = crop != null && dirt.readyForHarvest() && !wild &&
                crop.GetData()?.HarvestMethod == HarvestMethod.Grab;
            if (crop != null && !water && !harvest) continue;
            var tile = pair.Key;
            int x = (int)tile.X, y = (int)tile.Y;
            if (x != tile.X || y != tile.Y || !farm.isTileOnMap(x,y) ||
                !farm.isTilePassable(tile) || farm.IsTileOccupiedBy(tile,Obstacles)) continue;
            if (crop != null) crops.Add(new(x,y,water,harvest,harvest ? produce : null));
            else if (farm.CanPlantSeedsHere(catalog[0].id,x,y,false,out _)) empty.Add(new(x,y,wet,NearbyWeeds(farm,x,y)));
        }
        if (giantRisk.Count>0)
        {
            catalog.RemoveAll(s=>s.giantSafe && giantRisk.Contains("(O)"+Products[s.id]));
            if (catalog.Count==0) empty.Clear();
        }
        // StardewMCP 的抚摸任务只处理该地图上的动物，畜舍室内另算。
        int pets = 0;
        foreach (var animal in farm.animals.Values)
            if (!animal.wasPet.Value) pets++;
        return new { crops, planted, pets, empty, seed, catalog, tillable=Tillable(farm), community=CommunityNeeds.Read(),
                     season=Game1.season.ToString().ToLowerInvariant(), day=Game1.dayOfMonth, year=Game1.year };
    }

    private static List<object> Seeds(Farmer me, out HashSet<string> blocked)
    {
        var seeds = new List<object>();
        blocked = new();
        for (int slot=0;slot<me.Items.Count;slot++)
        {
            if (me.Items[slot] is not StardewValley.Object item) continue;
            // MCP 的 plant 按内部名或显示名取第一堆完全匹配的物品。防止别的物品同名被误用。
            string id = item.ItemId;
            string name = item.Name, display = item.DisplayName;
            foreach (string candidate in Products.Keys)
                if (candidate != id && Game1.objectData.TryGetValue(candidate,out var data) &&
                    (string.Equals(data.Name,name,StringComparison.OrdinalIgnoreCase) ||
                     string.Equals(data.Name,display,StringComparison.OrdinalIgnoreCase))) blocked.Add(candidate);
            if (!Products.ContainsKey(id)) continue;
            // 与物资箱一样排除带特殊用途或附加数据的物品。品质留给控制器按原版取物顺序核对。
            if (item.GetType() != typeof(StardewValley.Object) || item.QualifiedItemId != "(O)"+id ||
                !Game1.objectData.TryGetValue(id,out var prototype) || name != prototype.Name ||
                item.IsRecipe || item.specialItem || item.questItem.Value || item.Stack < 1 ||
                !string.IsNullOrEmpty(item.questId.Value) || !string.IsNullOrEmpty(item.orderData.Value) ||
                item.heldObject.Value != null || item.preserve.Value != null || item.modData.Any())
            {
                blocked.Add(id);
                continue;
            }
            if (!blocked.Contains(id))
                seeds.Add(new { id, name=item.Name, slot, stack=item.Stack, quality=item.Quality });
        }
        return seeds;
    }

    // 按到岸边的步数搜索。use_tool 只对地图水格执行补水，原版还须允许在该格装水。
    private static object Refill(Farm farm, Farmer me)
    {
        var start = me.TilePoint;
        if (farm == null || me.currentLocation != farm || !farm.isTileOnMap(start.X,start.Y)) return null;
        var seen = new HashSet<Point> { start };
        var queue = new Queue<(Point tile,int distance)>();
        queue.Enqueue((start,0));
        var box = me.GetBoundingBox();
        while (queue.TryDequeue(out var here))
        {
            foreach (var step in Directions)
            {
                var next = here.tile + step;
                int x = next.X, y = next.Y;
                if (!seen.Add(next) || !farm.isTileOnMap(x,y)) continue;
                if (farm.isWaterTile(x,y) || farm.doesTileHaveProperty(x,y,"Water","Back") != null)
                {
                    if (farm.CanRefillWateringCanOnTile(x,y) && !farm.IsTileOccupiedBy(next.ToVector2(),Obstacles))
                        return new { x, y, standX=here.tile.X, standY=here.tile.Y, here.distance };
                    continue;
                }
                if (farm.doesTileHaveProperty(x,y,"TouchAction","Back") != null) continue;
                box.X = x*64 + 32 - box.Width/2;
                box.Y = y*64 + 32 - box.Height/2;
                if (!farm.isCollidingPosition(box,Game1.viewport,true,0,false,me,false,false,false,true))
                    queue.Enqueue((next,here.distance+1));
            }
        }
        return null;
    }

    private static Tool FindTool(Farmer me, string name)
    {
        // 与 StardewMCP 的 use_tool 一致。全背包中先查完全匹配，找不到才用第一把部分匹配的工具。
        const StringComparison match = StringComparison.OrdinalIgnoreCase;
        Tool selected = null;
        foreach (var item in me.Items)
        {
            if (item is not Tool tool) continue;
            string id = tool.Name, display = tool.DisplayName;
            if (string.Equals(id,name,match) || string.Equals(display,name,match))
            {
                selected = tool;
                break;
            }
            if (selected == null && (id?.Contains(name,match) == true || display?.Contains(name,match) == true))
                selected = tool;
        }
        return selected;
    }

    public static object Worker(Farmer me)
    {
        var can = FindTool(me,"Watering Can") as WateringCan;
        bool hoe = FindTool(me,"Hoe")?.GetType() == typeof(Hoe);
        int water = can?.IsBottomless == true ? 999 : Math.Max(0,can?.WaterLeft ?? 0);
        int capacity = can?.IsBottomless == true ? 999 : Math.Max(0,can?.waterCanMax ?? 0);
        var farm = Game1.getFarm();
        var refill = water == 0 && capacity > 0 ? Refill(farm,me) : null;
        // StardewMCP 的 animals pet 只会选本席或无主的动物，房主名下的不能分给助手。
        bool canPet = false;
        if (farm != null)
            foreach (var animal in farm.animals.Values)
            {
                long owner = animal.ownerID.Value;
                if (!animal.wasPet.Value && (owner == 0 || owner == me.UniqueMultiplayerID))
                {
                    canPet = true;
                    break;
                }
            }
        var p = me.TilePoint;
        return new { water, capacity, refill, hoe, space=me.freeSpotsInInventory(), x=p.X, y=p.Y, canPet,
            seeds=Seeds(me, out var blockedSeeds), blockedSeeds, gold=me.Money, limit=Budget.GoldLimit() };
    }
}
