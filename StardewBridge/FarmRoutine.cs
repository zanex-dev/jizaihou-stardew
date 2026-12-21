using System;
using System.Collections.Generic;
using System.Runtime.CompilerServices;
using System.Text.Json;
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

    // 弱键只认当前读档里的这一株。浇水、过夜不变，同格重种或重新读档不会沿用。
    private sealed record PlantStamp(string Id,string Product);
    private static readonly ConditionalWeakTable<Crop,PlantStamp> plantsByCrop = new();
    internal static void ResetPlants() => plantsByCrop.Clear();
    private static bool SinglePick(Crop crop) =>
        !crop.dead.Value && !crop.forageCrop.Value && !crop.isWildSeedCrop() &&
        crop.GetData() is {HarvestMethod:HarvestMethod.Grab,RegrowDays:<=0};

    internal static string PlantId(Crop crop,string produce)
    {
        if (crop==null || produce==null || !SinglePick(crop)) return null;
        var stamp=plantsByCrop.GetValue(crop,static c=>new(Guid.NewGuid().ToString("N"),Produce(c)));
        return stamp.Product==produce ? stamp.Id : null;
    }

    // 副屏可能持有独立对象。回执只能查找房主见过的原株，不能为本屏副本生成令牌。
    internal static string KnownPlant(Crop crop) =>
        crop!=null && plantsByCrop.TryGetValue(crop,out var stamp) && SinglePick(crop) &&
        stamp.Product==Produce(crop) ? stamp.Id : null;

    // 与 settled 坐标一样按数组输出，避免为每株作物装箱或创建多个临时对象。
    [JsonConverter(typeof(PlantWriter))]
    private readonly record struct Plant(int X,int Y,string Id);
    private sealed class PlantWriter : JsonConverter<Plant>
    {
        public override Plant Read(ref Utf8JsonReader reader,Type type,JsonSerializerOptions options) =>
            throw new NotSupportedException();
        public override void Write(Utf8JsonWriter writer,Plant value,JsonSerializerOptions options)
        {
            writer.WriteStartArray();
            writer.WriteNumberValue(value.X);
            writer.WriteNumberValue(value.Y);
            writer.WriteStringValue(value.Id);
            writer.WriteEndArray();
        }
    }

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

    internal static bool Bare(Farm farm,int x,int y)
    {
        var pos = new Vector2(x,y);
        // 锄头会先对物件和地形生效，所以连可走的草、地板和考古点也必须排除。
        return !farm.terrainFeatures.ContainsKey(pos) && !farm.Objects.ContainsKey(pos) &&
            !farm.IsTileBlockedBy(pos,CollisionMask.All,CollisionMask.None,false) && !farm.isWaterTile(x,y) &&
            farm.doesTileHaveProperty(x,y,"TouchAction","Back") == null &&
            farm.doesTileHaveProperty(x,y,"Diggable","Back") == "T";
    }

    // plot 的上限为 300。按行压缩 [y,起点,终点]，每次重新检查人物、掉落物和地形变化。
    private static List<int[]> Tillable(Farm farm)
    {
        var rows = new List<int[]>();
        var back = farm.Map?.GetLayer("Back");
        if (back == null) return rows;
        int width = Math.Min(back.LayerWidth,301), height = Math.Min(back.LayerHeight,301);
        for (int y=0;y<height;y++)
        {
            int start = -1;
            for (int x=0;x<=width;x++)
            {
                if (x < width && back.Tiles[x,y] is {} tile &&
                    (tile.Properties.ContainsKey("Diggable") || tile.TileIndexProperties.ContainsKey("Diggable")) &&
                    Bare(farm,x,y))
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

    internal static string Produce(Crop crop)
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
        var settled = new List<int[]>();
        var plants = new List<Plant>();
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
            var tile = pair.Key;
            int x = (int)tile.X, y = (int)tile.Y;
            if (x != tile.X || y != tile.Y || !farm.isTileOnMap(x,y)) continue;
            if (PlantId(crop,produce) is string token) plants.Add(new(x,y,token));
            if (crop != null && !water && !harvest)
            {
                // 已核实无需再做的格仍给接力方看，不能从任务列表缺项推断已完成。
                if (wet) settled.Add(new[] { x,y });
                continue;
            }
            if (!farm.isTilePassable(tile) || farm.IsTileOccupiedBy(tile,Obstacles)) continue;
            if (crop != null) crops.Add(new(x,y,water,harvest,harvest ? produce : null));
            else if (farm.CanPlantSeedsHere(catalog[0].id,x,y,false,out _)) empty.Add(new(x,y,wet,NearbyWeeds(farm,x,y)));
        }
        if (giantRisk.Count>0)
        {
            catalog.RemoveAll(s=>s.giantSafe && giantRisk.Contains("(O)"+Products[s.id]));
            if (catalog.Count==0) empty.Clear();
        }
        // 当前只统计农场室外的动物，畜舍内另算。
        int pets = 0;
        foreach (var animal in farm.animals.Values)
            if (!animal.wasPet.Value) pets++;
        return new { crops, settled, plants, planted, pets, empty, seed, catalog, tillable=Tillable(farm), community=CommunityNeeds.Read(),
                     season=Game1.season.ToString().ToLowerInvariant(), day=Game1.dayOfMonth, year=Game1.year };
    }

    internal static bool SeedStack(StardewValley.Object item) =>
        item.GetType()==typeof(StardewValley.Object) && item.Category==StardewValley.Object.SeedsCategory &&
        item.ItemId!=null && Products.ContainsKey(item.ItemId) && item.QualifiedItemId=="(O)"+item.ItemId &&
        Game1.objectData.ContainsKey(item.ItemId) && item.Stack>0 && item.Quality==0 &&
        !item.IsRecipe && !item.specialItem && !item.questItem.Value && string.IsNullOrEmpty(item.questId.Value) &&
        string.IsNullOrEmpty(item.orderData.Value) && item.heldObject.Value==null && item.preserve.Value==null &&
        !item.modData.Any();

    internal static bool CanSow(Farm farm,string id,int x,int y)
    {
        var tile=new Vector2(x,y);
        if (!Products.TryGetValue(id,out var product) || Variety(id,product) is not Seed option ||
            Game1.dayOfMonth+option.days>28 || !farm.isTilePassable(tile) || farm.IsTileOccupiedBy(tile,Obstacles) ||
            farm.Objects.ContainsKey(tile) || !farm.CanPlantSeedsHere(id,x,y,false,out _)) return false;
        if (option.giantSafe)
            foreach (var pair in farm.terrainFeatures.Pairs)
                if (pair.Value is HoeDirt {crop: Crop old} && Produce(old)=="(O)"+product) return false;
        return true;
    }

    private static List<object> Seeds(Farmer me, out HashSet<string> blocked)
    {
        var seeds = new List<object>();
        blocked = new();
        for (int slot=0;slot<me.Items.Count;slot++)
        {
            if (me.Items[slot] is not StardewValley.Object item) continue;
            string id = item.ItemId;
            if (id==null || !Products.ContainsKey(id)) continue;
            // 购种仍需防止并入受保护堆。播种可单独指定另一堆普通种子。
            if (!SeedStack(item)) blocked.Add(id);
            else seeds.Add(new { id, name=item.Name, slot, stamp=Depot.Stamp(item), stack=item.Stack, quality=item.Quality });
        }
        return seeds;
    }

    // 原版水井本身也是建筑，允许从可站立的相邻格补水。
    internal static bool CanRefill(Farm farm,int x,int y) => farm.CanRefillWateringCanOnTile(x,y) &&
        !farm.IsTileOccupiedBy(new Vector2(x,y),Obstacles & ~CollisionMask.Buildings);

    private static object Refill(Farm farm, Farmer me)
    {
        var start = me.TilePoint;
        if (farm == null || me.currentLocation != farm || !farm.isTileOnMap(start.X,start.Y)) return null;
        var seen = new HashSet<Point> { start };
        var exits = new HashSet<Point>();
        foreach (var warp in farm.warps) exits.Add(new Point(warp.X,warp.Y));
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
                if (CanRefill(farm,x,y)) return new { x, y, standX=here.tile.X, standY=here.tile.Y, here.distance };
                if (farm.isWaterTile(x,y) || exits.Contains(next) ||
                    farm.doesTileHaveProperty(x,y,"TouchAction","Back")!=null ||
                    farm.doesTileHaveProperty(x,y,"TemporaryBarrier","Back")!=null) continue;
                box.X = x*64 + 32 - box.Width/2;
                box.Y = y*64 + 32 - box.Height/2;
                if (!farm.isCollidingPosition(box,Game1.viewport,true,0,false,me,false,false,false,true))
                    queue.Enqueue((next,here.distance+1));
            }
        }
        return null;
    }

    internal static int ToolSlot<T>(Farmer me) where T:Tool
    {
        for (int slot=0;slot<me.Items.Count;slot++)
            if (me.Items[slot]?.GetType()==typeof(T)) return slot;
        return -1;
    }

    public static object Worker(Farmer me)
    {
        int canSlot=ToolSlot<WateringCan>(me), hoeSlot=ToolSlot<Hoe>(me);
        var can = canSlot<0 ? null : (WateringCan)me.Items[canSlot];
        bool hoe = hoeSlot>=0;
        int water = can?.IsBottomless == true ? 999 : Math.Max(0,can?.WaterLeft ?? 0);
        int capacity = can?.IsBottomless == true ? 999 : Math.Max(0,can?.waterCanMax ?? 0);
        var farm = Game1.getFarm();
        var refill = water == 0 && capacity > 0 ? Refill(farm,me) : null;
        // 助手只能照料本席或无主的动物。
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
            canSlot, canStamp=can==null ? null : Depot.Stamp(can), hoeSlot, hoeStamp=hoe ? Depot.Stamp(me.Items[hoeSlot]) : null,
            seeds=Seeds(me, out var blockedSeeds), blockedSeeds, gold=me.Money, limit=Budget.GoldLimit() };
    }
}
