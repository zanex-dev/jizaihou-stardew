param([string]$Game = "${env:ProgramFiles(x86)}\Steam\steamapps\common\Stardew Valley", [switch]$FixtureOnly)
$ErrorActionPreference = 'Stop'
$refs = foreach ($name in 'System.Private.CoreLib','mscorlib','netstandard','System.Runtime','System.Collections',
    'System.ObjectModel','System.Text.Json','System.Memory','MonoGame.Framework','Stardew Valley','StardewValley.GameData','xTile',
    'StardewModdingAPI','smapi-internal\SMAPI.Toolkit.CoreInterfaces','System.Xml.ReaderWriter','System.Private.Xml') {
    [Microsoft.CodeAnalysis.MetadataReference]::CreateFromFile((Join-Path $Game "$name.dll"))
}
$path = Join-Path $PSScriptRoot 'FarmRoutine.cs'
$src = [Microsoft.CodeAnalysis.CSharp.CSharpSyntaxTree]::ParseText(
    [IO.File]::ReadAllText($path),[Microsoft.CodeAnalysis.CSharp.CSharpParseOptions]::Default,$path)
$options = [Microsoft.CodeAnalysis.CSharp.CSharpCompilationOptions]::new(
    [Microsoft.CodeAnalysis.OutputKind]::DynamicallyLinkedLibrary)
$dependencies = foreach ($name in 'Budget.cs','Seats.cs','CommunityNeeds.cs','Depot.cs') {
    [Microsoft.CodeAnalysis.CSharp.CSharpSyntaxTree]::ParseText([IO.File]::ReadAllText((Join-Path $PSScriptRoot $name)))
}
if (!$FixtureOnly) {
    $build = [Microsoft.CodeAnalysis.CSharp.CSharpCompilation]::Create('RoutineCheck',
        [Microsoft.CodeAnalysis.SyntaxTree[]]($dependencies + $src),[Microsoft.CodeAnalysis.MetadataReference[]]$refs,$options)
    $result = $build.Emit([IO.Stream]::Null)
    if (!$result.Success) { throw ($result.Diagnostics -join [Environment]::NewLine) }
    Write-Output 'FarmRoutine compiled against the installed game.'
}

# 在内存中运行产品的快照逻辑。模拟地图与原版判定的返回值，不接触存档。
$fixture = @'
using System;
using System.Collections.Generic;
using System.Text.Json;
using Microsoft.Xna.Framework;
using StardewValley;
using StardewValley.GameData.Crops;
using StardewValley.TerrainFeatures;
using StardewValley.Tools;

namespace StardewValley.GameData.Crops {
    public enum HarvestMethod { Grab, Scythe }
    public class CropData {
        public HarvestMethod HarvestMethod;
        public List<Season> Seasons;
        public List<int> DaysInPhase;
        public bool IsRaised,IsPaddyCrop;
        public string HarvestItemId;
        public int HarvestMinStack=1,RegrowDays=-1,HarvestMinQuality;
        public List<string> PlantableLocationRules;
    }
}
namespace StardewValley.TerrainFeatures {
    public class GiantData { public Point TileSize; public string FromItemId; }
    public static class GiantCrop {
        public static string Giant,Name="test";
        public static Point Size=new(3,3);
        public static bool Extra;
        public static List<KeyValuePair<string,GiantData>> GetGiantCropsFor(string id){
            var entries=new List<KeyValuePair<string,GiantData>>();
            if (id==Giant){
                entries.Add(new(Name,new(){FromItemId=id,TileSize=Size}));
                if(Extra)entries.Add(new("modded",new(){FromItemId=id,TileSize=Size}));
            }
            return entries;
        }
    }
    public partial class HoeDirt {
        public Crop crop=new();
        public bool Wet,Ready,Needs=true;
        public bool isWatered()=>Wet;
        public bool readyForHarvest()=>Ready;
        public bool needsWatering()=>Needs;
    }
}
namespace StardewValley.Tools {
    public class Hoe:Tool {}
    public class WateringCan:Tool {
        public int WaterLeft,waterCanMax=40;
        public bool IsBottomless;
        public WateringCan(string name,int water){Name=name;WaterLeft=water;}
    }
}
namespace StardewValley {
    public enum Season { Spring, Summer, Fall, Winter }
    public class ObjectData { public string Name; public int Price; }
    public class Item {
        public string ItemId,Name,DisplayName;
        public string QualifiedItemId=>"(O)"+ItemId;
        public int Stack=1;
        public readonly string Stamp=Guid.NewGuid().ToString("N");
    }
    public class Object:Item {
        public const int SeedsCategory=-74;
        public int Quality,Category=SeedsCategory;
        public bool IsRecipe,specialItem,Weed;
        public bool IsWeeds()=>Weed;
        public Flag questItem=new();
        public CropID questId=new(),orderData=new(),preserve=new(),heldObject=new();
        public Metadata modData=new();
    }
    public class Metadata { public bool Set; public bool Any()=>Set; }
    public class Flag { public bool Value; }
    public class CropID { public string Value; }
    public class Crop {
        public Flag dead=new(),forageCrop=new();
        public CropID indexOfHarvest=new(),netSeedIndex=new();
        public bool Wild;
        public bool isWildSeedCrop()=>Wild;
        public CropData Data=new();
        public CropData GetData()=>Data;
    }
    public class Tool:Item { public Farmer User; public Farmer getLastFarmerToUse()=>User; }
    public partial class Farmer {
        public long UniqueMultiplayerID;
        public Point TilePoint;
        public List<Item> Items=new();
        public int Space,Money;
        public Farm currentLocation;
        public Rectangle GetBoundingBox()=>new(TilePoint.X*64+8,TilePoint.Y*64+16,48,32);
        public int freeSpotsInInventory()=>Space;
    }
    public class Owner { public long Value; }
    public class FarmAnimal { public Flag wasPet=new(); public Owner ownerID=new(); }
    public enum CollisionMask { None=0,Buildings=1,Characters=2,Farmers=4,Flooring=8,Furniture=16,Objects=32,
                                TerrainFeatures=64,LocationSpecific=128,All=255 }
    public class Tiles:Dictionary<Vector2,object> {
        public IEnumerable<KeyValuePair<Vector2,object>> Pairs=>this;
    }
    public class TerrainTile {
        public Dictionary<string,string> Properties=new(),TileIndexProperties=new();
    }
    public class FakeMap {
        public FakeMap GetLayer(string name)=>name=="Back"?this:null;
        public TerrainTile[,] Tiles=new TerrainTile[100,100];
        public int LayerWidth=>Tiles.GetLength(0);
        public int LayerHeight=>Tiles.GetLength(1);
    }
    public class Farm {
        public string NameOrUniqueName="Farm";
        public Tiles terrainFeatures=new();
        public FakeMap Map=new();
        public Dictionary<Vector2,Object> Objects=new();
        public Dictionary<long,FarmAnimal> animals=new();
        public Dictionary<Vector2,CollisionMask> Obstacles=new();
        public HashSet<Vector2> Walls=new();
        public List<Point> warps=new();
        public HashSet<Vector2> Denied=new(),WaterTiles=new(),Sources=new(),BackWater=new(),Warp=new();
        public bool CanPlantSeedsHere(string id,int x,int y,bool pot,out string text){
            text=null;
            return !pot && !Denied.Contains(new(x,y));
        }
        public bool isWaterTile(int x,int y)=>WaterTiles.Contains(new(x,y));
        public bool CanRefillWateringCanOnTile(int x,int y)=>Sources.Contains(new(x,y));
        public string doesTileHaveProperty(int x,int y,string prop,string layer){
            if(layer!="Back")return null;
            if(prop=="Water" && BackWater.Contains(new(x,y)) || prop=="TouchAction" && Warp.Contains(new(x,y))) return "T";
            var tile=Map.Tiles[x,y];
            return tile?.Properties.GetValueOrDefault(prop) ?? tile?.TileIndexProperties.GetValueOrDefault(prop);
        }
        public bool IsTileBlockedBy(Vector2 p,CollisionMask mask,CollisionMask ignore,bool onlyTile){
            if(mask!=CollisionMask.All || ignore!=CollisionMask.None || onlyTile)throw new Exception("missing occupancy checks");
            return IsTileOccupiedBy(p,mask) || !isTilePassable(p);
        }
        public bool isCollidingPosition(Rectangle box,int viewport,bool farmer,int damage,bool glider,Farmer who,
            bool pathfinding,bool projectile,bool ignore,bool skipCollisionEffects){
            if(!skipCollisionEffects || damage!=0) throw new Exception("unsafe collision query");
            var tile=new Vector2(box.Center.X/64,box.Center.Y/64);
            return Walls.Contains(tile) || Obstacles.ContainsKey(tile);
        }
        public bool isTileOnMap(int x,int y)=>x>=0 && y>=0 && x<100 && y<100;
        public bool isTilePassable(Vector2 tile)=>!Walls.Contains(tile);
        public bool IsTileOccupiedBy(Vector2 tile,CollisionMask mask)=>(Obstacles.GetValueOrDefault(tile)&mask)!=0;
    }
    public static partial class Game1 {
        public static Farm Farm;
        public static int year=2,dayOfMonth=7,viewport;
        public static Season season;
        public static Dictionary<string,CropData> cropData=new();
        public static Dictionary<string,ObjectData> objectData=new();
        public static Farm getFarm()=>Farm;
    }
}
namespace StardewBridge {
    internal static class Depot { public static string Stamp(Item item)=>item.Stamp; }
    internal static class Budget { public static int Limit;public static int GoldLimit()=>Limit; }
    internal static class CommunityNeeds {public static object Read()=>new {state="closed",needs=Array.Empty<object>()};}
    public static class RoutineChecks {
        static int checks;
        static void Check(bool ok,string message){if(!ok)throw new Exception(message);checks++;}
        static JsonElement Snapshot()=>JsonSerializer.SerializeToElement(FarmRoutine.Read());
        public static int Run(){
            var farm=Game1.Farm=new Farm();
            Check(Snapshot().GetProperty("crops").GetArrayLength()==0,"empty farm");
            Check(Snapshot().TryGetProperty("community",out var center) && center.GetProperty("state").GetString()=="closed",
                  "community snapshot included, even when closed");
            HoeDirt Plant(int x){
                var soil=new HoeDirt();farm.terrainFeatures[new(x,4)]=soil;return soil;
            }
            var dry=Plant(1);
            var wet=Plant(2);wet.Wet=true;
            var ripe=Plant(3);ripe.Ready=true;ripe.Needs=false;
            var regrow=Plant(4);regrow.Ready=true;
            var wetRegrow=Plant(5);wetRegrow.Ready=true;wetRegrow.Wet=true;
            var scythe=Plant(6);scythe.Ready=true;scythe.Needs=false;scythe.crop.Data.HarvestMethod=HarvestMethod.Scythe;
            var grass=Plant(7);grass.crop.Data.HarvestMethod=HarvestMethod.Scythe;
            Plant(8).crop=null;Plant(9).crop.dead.Value=true;Plant(10).Needs=false;
            Plant(11).crop.forageCrop.Value=true;
            var wild=Plant(12);wild.crop.Wild=true;wild.Ready=true;wild.Needs=false;
            var unknown=Plant(13);unknown.crop.Data=null;unknown.Ready=true;unknown.Needs=false;
            farm.terrainFeatures[new(14,4)]=new object();
            Plant(-1);Plant(15);farm.Walls.Add(new(15,4));
            int n=16;
            foreach(var mask in new[]{CollisionMask.Objects,CollisionMask.Furniture,CollisionMask.Buildings,
                                       CollisionMask.Farmers,CollisionMask.Characters}){
                Plant(n).Ready=true;farm.Obstacles[new(n++,4)]=mask;
            }
            farm.animals[1]=new FarmAnimal();farm.animals[2]=new FarmAnimal();farm.animals[2].wasPet.Value=true;
            var frozen=FarmRoutine.Read();
            dry.Wet=true;farm.animals[1].wasPet.Value=true;
            var old=JsonSerializer.SerializeToElement(frozen);
            var cells=old.GetProperty("crops");
            bool Has(int x,bool water,bool harvest){
                foreach(var c in cells.EnumerateArray())
                    if(c.GetProperty("x").GetInt32()==x && c.GetProperty("y").GetInt32()==4)
                        return c.GetProperty("water").GetBoolean()==water && c.GetProperty("harvest").GetBoolean()==harvest;
                return false;
            }
            Check(Has(1,true,false),"dry growing crop");
            Check(Has(3,false,true),"single-harvest crop does not need watering at maturity");
            Check(Has(4,true,true),"dry regrowing crop can need both actions");
            Check(Has(5,false,true),"harvest after watering");
            Check(Has(7,true,false),"water a growing scythe crop without offering hand harvest");
            Check(cells.GetArrayLength()==5,"only live actionable crops on open tiles");
            Check(old.GetProperty("pets").GetInt32()==1,"unpetted outdoor animals only");
            var fresh=Snapshot();
            bool Settled(JsonElement snap,int x){
                foreach(var t in snap.GetProperty("settled").EnumerateArray())
                    if(t[0].GetInt32()==x && t[1].GetInt32()==4) return true;
                return false;
            }
            Check(Settled(old,2) && !Settled(old,1) && Settled(fresh,1),
                "newly watered crop visible without creating a new task");
            Check(fresh.GetProperty("pets").GetInt32()==0 && fresh.GetProperty("crops").GetArrayLength()==4,"refresh without changing an earlier snapshot");

            var me=new Farmer{Space=7,TilePoint=new(6,12)};
            JsonElement Worker()=>JsonSerializer.SerializeToElement(FarmRoutine.Worker(me));
            int Water()=>Worker().GetProperty("water").GetInt32();
            Check(Water()==0 && Worker().GetProperty("space").GetInt32()==7 &&
                Worker().GetProperty("x").GetInt32()==6 && Worker().GetProperty("y").GetInt32()==12,"worker location and empty inventory");
            bool CanPet()=>Worker().GetProperty("canPet").GetBoolean();
            me.UniqueMultiplayerID=9;
            Check(!CanPet(),"all animals already petted");
            farm.animals[1].wasPet.Value=false;
            Check(CanPet(),"unowned animal can be petted");
            farm.animals[1].ownerID.Value=7;
            Check(!CanPet(),"cannot pet another player's animal");
            farm.animals[1].ownerID.Value=9;
            Check(CanPet(),"own animal");
            for(int i=0;i<12;i++)me.Items.Add(null);
            var first=new WateringCan("Gold Watering Can",3);
            me.Items.Add(first);me.Items.Add(new WateringCan("Copper Watering Can",28));
            Check(Water()==3 && Worker().GetProperty("canSlot").GetInt32()==12,
                "upgraded can outside first toolbar row");
            var exact=new WateringCan("Watering Can",0);
            me.Items.Add(exact);Check(Water()==3,"later exact name does not select an empty can");
            first.DisplayName="WATERING CAN";first.Name="金质洒水壶";
            Check(Water()==3 && Worker().GetProperty("canStamp").GetString()==first.Stamp,"localized tool identity");
            first.IsBottomless=true;Check(Water()==999,"bottomless can");
            me.Items.Clear();me.Items.Add(new Tool{Name="Watering Can"});me.Items.Add(first);
            Check(Water()==999 && Worker().GetProperty("canSlot").GetInt32()==1,"wrong tool class cannot mask can");
            me.Items.RemoveAt(1);Check(Water()==0,"an exact tool name alone is insufficient");
            farm=Game1.Farm=new Farm();
            for(int y=0;y<50;y++)for(int x=0;x<50;x++)farm.terrainFeatures[new(x,y)]=new HoeDirt();
            var large=Snapshot();
            Check(large.GetProperty("crops").GetArrayLength()==2500,"no silent truncation on large farms");
            Check(large.GetRawText().Length<128*1024,"compact crop records without game objects");
            WeedCounts();
            Supplies();
            Growing();
            Produce();
            PlantIdentity();
            CommunityCrops();
            return checks;
        }
        static void WeedCounts(){
            var farm=Game1.Farm=new Farm();
            Game1.season=Season.Spring;
            Game1.cropData["472"]=new CropData{Seasons=new(){Season.Spring},DaysInPhase=new(){1,1,2},HarvestItemId="24"};
            Game1.objectData["24"]=new ObjectData{Price=50};
            Game1.objectData["472"]=new ObjectData{Name="Parsnip Seeds",Price=10};
            farm.terrainFeatures[new(5,5)]=new HoeDirt{crop=null};
            int Count()=>Snapshot().GetProperty("empty")[0].GetProperty("weeds").GetInt32();
            farm.Objects[new(5,5)]=new(){Weed=true};
            farm.Objects[new(7,5)]=new(){Weed=true};
            farm.Objects[new(4,5)]=new(){Name="Stone"};
            Check(Count()==0,"ignore the center, distant weeds and nearby non-weeds");
            farm.Objects[new(4,4)]=new(){Weed=true};
            Check(Count()==1,"diagonal weed counts once");
            for(int x=4;x<=6;x++)for(int y=4;y<=6;y++)farm.Objects[new(x,y)]=new(){Weed=true};
            Check(Count()==8 && farm.Objects.Count==10,"count all eight neighbors without clearing any");
            farm.Objects.Remove(new(6,5));
            Check(Count()==7,"next snapshot reflects a missing weed");
        }
        static void Supplies(){
            var farm=Game1.Farm=new Farm();
            foreach(var (season,id,name,days,price) in new[]{
                    (Season.Spring,"472","Parsnip Seeds",4,20),(Season.Summer,"484","Radish Seeds",6,40),
                    (Season.Fall,"491","Bok Choy Seeds",4,50)}){
                Game1.season=season;
                string produce=id switch{"472"=>"24","484"=>"264",_=>"278"};
                Game1.cropData[id]=new CropData{Seasons=new(){season},DaysInPhase=new(){1,1,days-2},HarvestItemId=produce};
                Game1.objectData[produce]=new ObjectData{Price=50};
                Game1.objectData[id]=new ObjectData{Name=name,Price=price/2};
                var board=Snapshot();
                Check(board.TryGetProperty("seed",out var seed),"publish the current seed recommendation");
                Check(board.GetProperty("season").GetString()==season.ToString().ToLowerInvariant() &&
                      board.GetProperty("year").GetInt32()==2 && board.GetProperty("day").GetInt32()==7,"calendar "+season);
                Check(seed.GetProperty("id").GetString()==id && seed.GetProperty("name").GetString()==name &&
                      seed.GetProperty("days").GetInt32()==days && seed.GetProperty("price").GetInt32()==price,"seasonal seed "+id);
            }
            farm.terrainFeatures[new(1,1)]=new HoeDirt{crop=null,Wet=true};
            farm.terrainFeatures[new(1,2)]=new HoeDirt{crop=null};
            farm.terrainFeatures[new(1,3)]=new HoeDirt{crop=null};farm.Denied.Add(new(1,3));
            farm.terrainFeatures[new(1,4)]=new HoeDirt{crop=null};farm.Obstacles[new(1,4)]=CollisionMask.Objects;
            farm.terrainFeatures[new(1,5)]=new HoeDirt{crop=null};farm.Walls.Add(new(1,5));
            farm.terrainFeatures[new(1,6)]=new HoeDirt{crop=new Crop{dead=new Flag{Value=true}}};
            var empty=Snapshot().GetProperty("empty");
            Check(empty.GetArrayLength()==2,"only unoccupied and plantable tilled soil");
            foreach(var cell in empty.EnumerateArray())
                Check(cell.GetProperty("x").GetInt32()==1 && cell.GetProperty("wet").GetBoolean()==(cell.GetProperty("y").GetInt32()==1),"soil moisture");
            Game1.season=Season.Winter;
            Check(Snapshot().GetProperty("seed").ValueKind==JsonValueKind.Null && Snapshot().GetProperty("empty").GetArrayLength()==0,"no winter recommendation");
            Game1.season=Season.Spring;Game1.cropData["472"].DaysInPhase=new(){2,3};
            Check(Snapshot().GetProperty("seed").GetProperty("days").GetInt32()==5,"use active crop growth data");
            Game1.cropData["472"].Seasons.Clear();
            Check(Snapshot().GetProperty("seed").ValueKind==JsonValueKind.Null,"seed disabled out of season");
            var me=new Farmer{Money=175,TilePoint=new(5,5),currentLocation=farm};
            Budget.Limit=37;
            JsonElement Worker()=>JsonSerializer.SerializeToElement(FarmRoutine.Worker(me));
            JsonElement Refill()=>Worker().GetProperty("refill");
            Check(Worker().GetProperty("gold").GetInt32()==175 && Worker().GetProperty("limit").GetInt32()==37,"current player funds and seat gold cap");
            Check(Worker().GetProperty("capacity").GetInt32()==0 && Refill().ValueKind==JsonValueKind.Null,"no can, no refill");
            var can=new WateringCan("Watering Can",0){waterCanMax=55};
            StardewValley.Object Seed(string id,int quality=0)=>new(){ItemId=id,Name=Game1.objectData[id].Name,Stack=6,Quality=quality};
            var protectedSeed=Seed("484");protectedSeed.questItem.Value=true;
            var recipe=Seed("491");recipe.IsRecipe=true;
            me.Items.AddRange(new Item[]{can,null,Seed("472",2),Seed("472"),new StardewValley.Object{ItemId="499"},
                protectedSeed,Seed("484"),recipe,Seed("491")});
            var seeds=Worker().GetProperty("seeds");
            Check(seeds.GetArrayLength()==3 && seeds[0].GetProperty("slot").GetInt32()==3 &&
                  seeds[1].GetProperty("slot").GetInt32()==6 && seeds[2].GetProperty("slot").GetInt32()==8,
                  "exclude quality, quest and recipe slots while retaining independent stacks");
            Check(seeds[0].GetProperty("name").GetString()=="Parsnip Seeds" && seeds[0].GetProperty("id").GetString()=="472" &&
                  seeds[0].GetProperty("stack").GetInt32()==6 && seeds[0].GetProperty("quality").GetInt32()==0 &&
                  seeds[0].GetProperty("stamp").GetString()==me.Items[3].Stamp,"ordinary seed stack identity");
            var blocked=Worker().GetProperty("blockedSeeds");
            Check(blocked.GetArrayLength()==3 && blocked.ToString().Contains("472") && blocked.ToString().Contains("484") &&
                  blocked.ToString().Contains("491"),"protect purchases around quality, recipe or quest stacks");
            farm.Sources.Add(new(5,4));farm.WaterTiles.Add(new(4,5));
            farm.Sources.Add(new(6,5));farm.BackWater.Add(new(6,5));farm.Obstacles[new(6,5)]=CollisionMask.Objects;
            farm.WaterTiles.Add(new(7,5));farm.Sources.Add(new(7,5));
            farm.BackWater.Add(new(5,8));farm.Sources.Add(new(5,8));
            farm.Obstacles[new(5,4)]=CollisionMask.Buildings;
            Check(Refill().GetProperty("x").GetInt32()==5 && Refill().GetProperty("y").GetInt32()==4,
                  "game-approved source including well without water tile");
            farm.Sources.Remove(new(5,4));
            var source=Refill();
            Check(source.GetProperty("x").GetInt32()==5 && source.GetProperty("y").GetInt32()==8 &&
                  source.GetProperty("standX").GetInt32()==5 && source.GetProperty("standY").GetInt32()==7 &&
                  source.GetProperty("distance").GetInt32()==2,"skip unreplenishable water and obstructed source");
            farm.Obstacles.Remove(new(6,5));
            Check(Worker().GetProperty("capacity").GetInt32()==55 && Refill().GetProperty("distance").GetInt32()==0,"adjacent refill with empty can");
            can.WaterLeft=1; Check(Refill().ValueKind==JsonValueKind.Null,"skip shore search until can is empty");
            can.WaterLeft=0;
            me.currentLocation=null;Check(Refill().ValueKind==JsonValueKind.Null,"never use farm coordinates on a different map");
            me.currentLocation=farm;can.WaterLeft=55;
            Check(Refill().ValueKind==JsonValueKind.Null,"no refill when full");
            can.IsBottomless=true;Check(Worker().GetProperty("capacity").GetInt32()==999 && Refill().ValueKind==JsonValueKind.Null,"no refill for a bottomless can");
            can.IsBottomless=false;can.WaterLeft=0;farm.Obstacles[new(6,5)]=CollisionMask.Objects;farm.Warp.Add(new(5,6));farm.Walls.Add(new(5,4));
            Check(Refill().ValueKind==JsonValueKind.Null,"never cross a warp to find water");
            farm.Warp.Clear();farm.warps.Add(new(5,6));
            Check(Refill().ValueKind==JsonValueKind.Null,"never cross a map exit to find water");
            farm.warps.Clear();farm.Map.Tiles[5,6]=new();farm.Map.Tiles[5,6].Properties["TemporaryBarrier"]="T";
            Check(Refill().ValueKind==JsonValueKind.Null,"temporary barrier between actor and source");
        }

        static void PlantIdentity(){
            var farm=Game1.Farm=new Farm();
            Game1.objectData["24"]=new ObjectData{Price=35};
            var soil=new HoeDirt();
            Crop Fresh(){
                var crop=new Crop();
                crop.indexOfHarvest.Value="24";
                return crop;
            }
            soil.crop=Fresh();
            farm.terrainFeatures[new(3,4)]=soil;
            JsonElement Plants()=>Snapshot().GetProperty("plants");
            string Id(){
                var row=Plants()[0];
                Check(row.GetArrayLength()==3 && row[0].GetInt32()==3 && row[1].GetInt32()==4,"plant tuple");
                string id=row[2].GetString();
                Check(Guid.TryParseExact(id,"N",out var key) && key.ToString("N")==id,"canonical plant id");
                return id;
            }
            Check(FarmRoutine.KnownPlant(soil.crop)==null,"never issue a new identifier for an unobserved crop");
            var initial=Id();
            Check(FarmRoutine.KnownPlant(soil.crop)==initial && FarmRoutine.KnownPlant(Fresh())==null,
                "receipt can use exactly the observed instance");
            soil.Wet=true;
            Check(Id()==initial,"identity survives watering");
            Game1.dayOfMonth++;
            soil.Ready=true;soil.Needs=false;
            farm.Obstacles[new(3,4)]=CollisionMask.Farmers;
            Check(Id()==initial,"same crop on next day, even while occupied");
            soil.crop=Fresh();
            var replacement=Id();
            Check(replacement!=initial,"same item replanted in same soil gets a fresh identity");
            FarmRoutine.ResetPlants();
            Check(FarmRoutine.KnownPlant(soil.crop)==null,"title invalidates old receipt identifiers");
            Check(Id()!=replacement,"reloading clears identities");
            soil.crop.Data.RegrowDays=3;Check(Plants().GetArrayLength()==0,"regrowing crop skipped");
            soil.crop=Fresh();soil.crop.Wild=true;Check(Plants().GetArrayLength()==0,"wild crop skipped");
            soil.crop=Fresh();soil.crop.dead.Value=true;Check(Plants().GetArrayLength()==0,"dead crop skipped");
            soil.crop=Fresh();soil.crop.Data.HarvestMethod=HarvestMethod.Scythe;
            Check(Plants().GetArrayLength()==0,"scythe-only crop skipped");
            soil.crop=Fresh();soil.crop.indexOfHarvest.Value="unknown";
            Check(Plants().GetArrayLength()==0,"unknown live product skipped");
            soil.crop=null;Check(Plants().GetArrayLength()==0,"cleared plot has no identity");
            Game1.dayOfMonth--;
        }
        static void Produce(){
            var farm=Game1.Farm=new Farm();
            var dirt=new HoeDirt{Ready=true,Needs=false};
            farm.terrainFeatures[new(2,3)]=dirt;
            dirt.crop.Data.HarvestItemId="258";
            dirt.crop.indexOfHarvest.Value="24";
            JsonElement Cell()=>Snapshot().GetProperty("crops")[0];
            Check(Cell().TryGetProperty("produce",out var p) && p.GetString()=="(O)24",
                  "report the qualified live harvest item, not the seed or static crop default");
            dirt.crop.indexOfHarvest.Value="(O)258";dirt.Needs=true;
            Check(Cell().GetProperty("produce").GetString()=="(O)258","already qualified, ready regrowing crop");
            bool NoItem()=>!Cell().TryGetProperty("produce",out var p) || p.ValueKind==JsonValueKind.Null;
            dirt.Ready=false;Check(NoItem(),"unripe has no harvest item");
            dirt.Ready=true;dirt.crop.Data.HarvestMethod=HarvestMethod.Scythe;Check(NoItem(),"scythe excluded");
            dirt.crop.Data.HarvestMethod=HarvestMethod.Grab;dirt.crop.indexOfHarvest.Value="(BC)24";
            Check(NoItem(),"never offer unknown prototypes for shipment");
        }

        static void CommunityCrops(){
            var farm=Game1.Farm=new Farm();
            HoeDirt Add(int x,string id){
                var soil=new HoeDirt{Wet=true};
                soil.crop.indexOfHarvest.Value=id;
                farm.terrainFeatures[new(x,1)]=soil;
                return soil;
            }
            Add(1,"24"); Add(2,"(O)24").Ready=true;
            Add(3,"24");farm.Obstacles[new(3,1)]=CollisionMask.Farmers;
            Add(4,"24").crop.dead.Value=true;
            Add(5,"24").crop.forageCrop.Value=true;
            Add(6,"24").crop.Wild=true;
            Add(7,"258").crop.Data.HarvestMethod=HarvestMethod.Scythe;
            Add(8,"(BC)24");
            var planted=Snapshot().GetProperty("planted");
            Check(planted.GetProperty("(O)24").GetInt32()==3,"wet, mature and blocked plants count once");
            Check(planted.GetProperty("(O)258").GetInt32()==1 && !planted.TryGetProperty("(BC)24",out _),"count standing crops by real object ID");
            bool Offered(string id,bool? giant=null){
                foreach(var s in Snapshot().GetProperty("catalog").EnumerateArray())
                    if(s.GetProperty("id").GetString()==id)
                        return giant==null || s.GetProperty("giantSafe").GetBoolean()==giant;
                return false;
            }
            foreach(var (id,product,name,season) in new[]{
                ("487","270","",Season.Summer),("485","266","",Season.Summer),
                ("453","376","",Season.Summer),("431","421","",Season.Fall),
                ("455","593","",Season.Summer),("425","595","",Season.Fall),
                ("474","190","Cauliflower",Season.Spring),("479","254","Melon",Season.Summer),
                ("490","276","Pumpkin",Season.Fall)}){
                Game1.season=season;
                Game1.cropData[id]=new CropData{Seasons=new(){season},DaysInPhase=new(){3,5},HarvestItemId=product};
                Game1.objectData[product]=new ObjectData{Price=65};
                Game1.objectData[id]=new ObjectData{Name="Seeds "+id,Price=20};
                if(name==""){Check(Offered(id,false),"regular community seed "+id);continue;}
                Check(!Offered(id),"no missing giant prototype "+id);
                GiantCrop.Giant="(O)"+product;GiantCrop.Name=name;
                Check(Offered(id,true),"only vanilla 3x3 "+id);
                GiantCrop.Size=new(2,3);Check(!Offered(id),"changed giant shape "+id);GiantCrop.Size=new(3,3);
                GiantCrop.Extra=true;Check(!Offered(id),"ambiguous giant "+id);GiantCrop.Extra=false;
                GiantCrop.Name="different";Check(!Offered(id),"non-vanilla giant "+id);GiantCrop.Name=name;
                var old=Add(9,product);old.crop.dead.Value=true;
                Check(!Offered(id) && !Snapshot().GetProperty("planted").TryGetProperty("(O)"+product,out _),
                      "dead crop still blocks giant risk "+id);
                old.crop.dead.Value=false;farm.Obstacles[new(9,1)]=CollisionMask.Farmers;
                Check(!Offered(id) && Snapshot().GetProperty("planted").GetProperty("(O)"+product).GetInt32()==1,
                      "obstructed crop still blocks giant risk "+id);
                farm.terrainFeatures.Remove(new Vector2(9,1));GiantCrop.Giant=null;
            }
        }

        static void Growing(){
            var farm=Game1.Farm=new Farm();
            Game1.season=Season.Summer;
            var crop=Game1.cropData["481"]=new CropData{Seasons=new(){Season.Summer},
                DaysInPhase=new(){1,3,3,4,2},HarvestItemId="258",RegrowDays=4,HarvestMinStack=3};
            Game1.objectData["481"]=new ObjectData{Name="Blueberry Seeds",Price=40};
            Game1.objectData["258"]=new ObjectData{Name="Blueberry",Price=50};
            Game1.objectData["499"]=new ObjectData{Name="Ancient Seeds",Price=30};
            Game1.cropData["499"]=crop;
            Check(Snapshot().TryGetProperty("catalog",out var list),"publish ordinary varieties");
            Check(list.GetArrayLength()==2,"reject unknown seed ID even if data matches");
            var berry=list[0].GetProperty("id").GetString()=="481"?list[0]:list[1];
            Check(berry.GetProperty("name").GetString()=="Blueberry Seeds" && berry.GetProperty("price").GetInt32()==80 &&
                  berry.GetProperty("days").GetInt32()==13 && berry.GetProperty("regrow").GetInt32()==4 &&
                  berry.GetProperty("value").GetInt32()==50 && berry.GetProperty("qty").GetInt32()==3,"base harvest and regrow");
            Check(Snapshot().GetProperty("seed").GetProperty("id").GetString()=="484","preserve original basic seed");
            int Count()=>Snapshot().GetProperty("catalog").GetArrayLength();
            crop.IsRaised=true;Check(Count()==1,"no trellis");crop.IsRaised=false;
            GiantCrop.Giant="(O)258";Check(Count()==1,"no giant crop");GiantCrop.Giant=null;
            crop.HarvestMethod=HarvestMethod.Scythe;Check(Count()==1,"hand harvest only");crop.HarvestMethod=HarvestMethod.Grab;
            crop.HarvestItemId="264";Check(Count()==1,"wrong harvest prototype");crop.HarvestItemId="258";
            Game1.season=Season.Winter;Check(Count()==0,"winter rejects stale summer crops");Game1.season=Season.Summer;
            var me=new Farmer();
            JsonElement Worker()=>JsonSerializer.SerializeToElement(FarmRoutine.Worker(me));
            me.Items.Add(new Hoe{Name="Steel Hoe"});
            Check(Worker().GetProperty("hoe").GetBoolean() && Worker().GetProperty("hoeSlot").GetInt32()==0,
                  "upgraded hoe by type");
            me.Items.Add(new Tool{Name="Hoe"});
            Check(Worker().GetProperty("hoeStamp").GetString()==me.Items[0].Stamp,"name collision does not select wrong tool");
            me.Items.Add(new StardewValley.Object{ItemId="481",Name="Blueberry Seeds",Stack=2});
            Check(Worker().GetProperty("seeds")[0].GetProperty("id").GetString()=="481","additional ordinary stack");
            me.Items.Insert(0,new StardewValley.Object{ItemId="499",Name="Ancient Seeds",DisplayName="BLUEBERRY SEEDS"});
            Check(Worker().GetProperty("seeds").GetArrayLength()==1 &&
                  Worker().GetProperty("seeds")[0].GetProperty("slot").GetInt32()==3 &&
                  !Worker().GetProperty("blockedSeeds").ToString().Contains("481"),"unrelated display name cannot mask real seed");
            me.Items.RemoveAt(0);
            me.Items.Insert(0,new StardewValley.Object{ItemId="481",Name="Blueberry Seeds",questItem=new(){Value=true}});
            Check(Worker().GetProperty("blockedSeeds").ToString().Contains("481") &&
                  Worker().GetProperty("seeds")[0].GetProperty("slot").GetInt32()==3,"quest stack not offered for planting");
            me.Items.RemoveAt(0);
            void Protected(string reason,Action<StardewValley.Object> mark){
                var seed=new StardewValley.Object{ItemId="481",Name="Blueberry Seeds"};
                mark(seed);
                me.Items.Insert(0,seed);
                var data=Worker();
                Check(data.GetProperty("blockedSeeds").ToString().Contains("481") &&
                      data.GetProperty("seeds").GetArrayLength()==1 &&
                      data.GetProperty("seeds")[0].GetProperty("stamp").GetString()==me.Items[3].Stamp,
                      "reject ordinary-looking seeds with "+reason);
                me.Items.RemoveAt(0);
            }
            Protected("special flag",s=>s.specialItem=true);
            Protected("quest ID only",s=>s.questId.Value="quest");
            Protected("order information",s=>s.orderData.Value="order");
            Protected("held item",s=>s.heldObject.Value="item");
            Protected("preserve type",s=>s.preserve.Value="jam");
            Protected("mod data",s=>s.modData.Set=true);
            Protected("wrong category",s=>s.Category=0);

            TerrainTile ground=new();ground.TileIndexProperties["Diggable"]="T";
            for(int x=0;x<19;x++)farm.Map.Tiles[x,4]=ground;
            farm.terrainFeatures[new(2,4)]=new HoeDirt{crop=null};
            farm.Objects[new(3,4)]=new(){Name="Artifact Spot"};
            farm.terrainFeatures[new(4,4)]="Tree";
            farm.Warp.Add(new(5,4));farm.WaterTiles.Add(new(6,4));farm.Walls.Add(new(7,4));
            int i=8;
            foreach(var mask in new[]{CollisionMask.Flooring,CollisionMask.Furniture,CollisionMask.Objects,
                CollisionMask.Farmers,CollisionMask.Characters,CollisionMask.TerrainFeatures,CollisionMask.Buildings,
                CollisionMask.LocationSpecific})farm.Obstacles[new(i++,4)]=mask;
            farm.Map.Tiles[16,4]=new TerrainTile();farm.Map.Tiles[16,4].Properties["Diggable"]="F";
            farm.Map.Tiles[17,4]=new TerrainTile();farm.Map.Tiles[17,4].Properties["Diggable"]="T";
            JsonElement Soil()=>Snapshot().GetProperty("tillable");
            Check(Soil().GetRawText()=="[[4,0,1],[4,17,18]]","only explicitly diggable, bare, unobstructed tiles");
            farm.Objects[new(17,4)]=new(){Name="Stone"};
            Check(Soil().GetRawText()=="[[4,0,1],[4,18,18]]","next snapshot removes newly occupied tile");
            farm=Game1.Farm=new Farm();
            for(int y=0;y<100;y++)for(int x=0;x<100;x++)farm.Map.Tiles[x,y]=ground;
            var full=Soil();
            Check(full.GetArrayLength()==100 && full.GetRawText().Length<1500,"compact rows even on a wide open farm");
        }
    }
}
'@
if ($FixtureOnly) { return $fixture }
$tests = [Microsoft.CodeAnalysis.CSharp.CSharpSyntaxTree]::ParseText($fixture)
$mock = [Microsoft.CodeAnalysis.CSharp.CSharpCompilation]::Create('RoutineOffline',
    [Microsoft.CodeAnalysis.SyntaxTree[]]@($src,$tests),[Microsoft.CodeAnalysis.MetadataReference[]]$refs[0..8],$options)
$buffer = [IO.MemoryStream]::new()
$result = $mock.Emit($buffer)
if (!$result.Success) { throw ($result.Diagnostics -join [Environment]::NewLine) }
[void][Reflection.Assembly]::LoadFrom((Join-Path $Game 'MonoGame.Framework.dll'))
$cases = [Reflection.Assembly]::Load($buffer.ToArray()).GetType('StardewBridge.RoutineChecks')
Write-Output "$($cases::Run()) farm routine checks passed."
