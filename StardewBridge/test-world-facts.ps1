param([string]$Game = "${env:ProgramFiles(x86)}\Steam\steamapps\common\Stardew Valley")
$ErrorActionPreference='Stop'
$source=[IO.File]::ReadAllText("$PSScriptRoot/WorldFacts.cs")
if($source -match 'Game1\.random|\.GetWeather\(|\.GetWeatherForLocation\(|\.checkAction\(|\.receiveLeftClick\(|\.receiveRightClick\(|new CarpenterMenu|Game1.activeClickableMenu\s*=(?!=)'){throw 'Observation must never create weather or trigger an action'}
$fixture=@'
using System;
using System.Collections.Generic;
using System.Text.Json;
using Microsoft.Xna.Framework;
using StardewValley;
namespace Microsoft.Xna.Framework {public record struct Vector2(float X,float Y);}
namespace StardewModdingAPI {static class Context {public static bool IsWorldReady, IsMainPlayer;}}
namespace StardewValley.Menus {
    class ReadyCheckDialog { public string checkName="festival"; }
    class CarpenterMenu {
        public bool readOnly,freeze,onFarm;
        public object GetChildMenu()=>null;
        public string Builder="Robin";
        public Farm TargetLocation=Game1.getFarm();
        public Plan Blueprint;
        public List<Plan> Blueprints=new();
    }
}
namespace StardewValley {
    class Box<T>(T value=default){public T Value=value;}
    class Item { public string QualifiedItemId="(O)24"; public string ItemId="24"; }
    class Tool:Item { public int UpgradeLevel; }
    class Upgrade {public string RequireToolId="Axe", TradeItemId="334", Condition; public int Price=2000,TradeItemAmount=5;}
    class ToolData {public string ConventionalUpgradeFrom="Axe";public int UpgradeLevel=1;public List<Upgrade> UpgradeFrom;}
    class Passive {public string Season="Spring",Condition;public int StartDay=15,EndDay=15;public bool ShowOnCalendar=true;}
    static class DataLoader {public static Dictionary<string,Passive> PassiveFestivals(object content)=>new(){{"DesertFestival",new()}};}
    class Material { public string ItemId="388"; public int Amount=100;}
    class Plan {
        public string Id="Coop", Builder="Robin", BuildingToUpgrade, BuildCondition;
        public bool IsUpgrade;
        public int BuildDays=3,BuildCost=4000;
        public List<Material> BuildMaterials=new(){new()};
    }
    class House {public Box<int> tileX=new(2),tileY=new(3),daysOfConstructionLeft=new(2),daysUntilUpgrade=new();
        public Box<string> buildingType=new("Coop"),upgradeName=new(); }
    class Farm {
        public string NameOrUniqueName="Farm";
        public List<House> buildings=new(){new()};
        public Dictionary<Vector2,Item> Objects=new();
        public Dictionary<Vector2,object> terrainFeatures=new();
        public bool isTileOnMap(int x,int y)=>x>=0 && y>=0 && x<100 && y<100;
    }
    class Quest{public Box<string> id=new("test");public Box<bool> completed=new(),dailyQuest=new(true); public Box<int> daysLeft=new(1),questType=new(2);}
    class Farmer {
        public long UniqueMultiplayerID=2;
        public bool IsLocalPlayer=true;
        public string Name="A";
        public int Money=4000, HouseUpgradeLevel;
        public Point TilePoint=new(1,2);
        public Box<string> homeLocation=new("CabinA");
        public Box<int> daysUntilHouseUpgrade=new(-1),daysLeftForToolUpgrade=new(0);
        public Box<Tool> toolBeingUpgraded=new();
        public Box<bool> isInBed=new(false);
        public List<Item> Items=new(){new Tool{ItemId="Axe",QualifiedItemId="(T)Axe"}};
        public List<Quest> questLog=new(){new()};
        public Dictionary<string,Friend> friendshipData=new();
    }
    class Friend{public int Points=50,GiftsToday=0,GiftsThisWeek=1;public bool TalkedToToday;}
    record struct Point(int X,int Y);
    class NPC{
        public string Name="Leah";
        public bool IsInvisible,CanSocialize=true;
        public Farm currentLocation=Game1.getFarm();
        public Point TilePoint=new(2,3);
        public bool isBirthday()=>false;
    }
    static class Utility {
        public static bool isFestivalDay(int day,string season)=>day==13;
        public static bool IsPassiveFestivalDay(int day,string season,string context)=>day==15;
        public static List<NPC> getAllVillagers()=>new(){new()};
    }
    static class ItemRegistry {public static string QualifyItemId(string id)=>id==null?null:"(O)"+id;}
    static class GameStateQuery {
        public static bool CheckConditions(string c,Farm f,Farmer me,Random random=null)=>random!=null && c!="locked";
    }
    static class Game1 {
        public static object content;
        public static Farmer player;
        public static Farm currentLocation=new();
        public static Farm getFarm()=>currentLocation;
        public static Locations.Cabin cabin=new();
        public static object getLocationFromName(string name)=>cabin;
        public static string season="Spring",weatherForTomorrow="Rain",builder_robin="Robin";
        public static bool isRaining,isGreenRain,isLightning,isSnowing,isDebrisWeather;
        public static int year=1,dayOfMonth=1,timeOfDay=710;
        public static object activeClickableMenu;
        public static Dictionary<string,ToolData> toolData=new(){{"CopperAxe",new()}};
        public static Dictionary<string,Plan> buildingData=new(){{"Coop",new()},{"Barn",new(){BuildCondition="locked"}}};
    }
}
namespace StardewValley.Locations {
    class Cabin {
        public (string TargetName,int TargetX,int TargetY)[] warps={("Town",7,3),("Farm",15,12)};
        public long OwnerId=2;
        public string NameOrUniqueName="CabinB";
        public object bed=new();
        public object GetPlayerBed()=>bed;
        public Point GetPlayerBedSpot()=>new(4,9);
        public Point getEntryLocation()=>new(2,10);
    }
}
namespace StardewValley.Internal {
    static class ShopBuilder {public static Upgrade GetToolUpgradeData(ToolData t, Farmer who)=>new();}
}
namespace StardewBridge {
    static class CommunityNeeds { public static object Read()=>new {state="joja"}; }
    public static class Cases {
        static int n;
        static bool Blocked(Farm map,int x,int y) =>
            map.Objects.ContainsKey(new(x,y)) || map.terrainFeatures.ContainsKey(new(x,y));
        class Tree {}
        static void Check(bool result,string name){if(!result)throw new Exception(name);n++;}
        public static int Run(){
            Check(WorldFacts.Read(Blocked)==null,"no world");
            StardewModdingAPI.Context.IsWorldReady=true;
            StardewModdingAPI.Context.IsMainPlayer=true;
            var farmer=Game1.player=new Farmer();
            farmer.toolBeingUpgraded.Value=new Tool{ItemId="CopperHoe",QualifiedItemId="(T)CopperHoe"};
            var map=Game1.currentLocation;
            map.Objects[new(2,2)]=new Item();
            map.Objects[new(13,2)]=new Item();
            var f=JsonSerializer.SerializeToElement(WorldFacts.Read(Blocked));
            Check(f.GetProperty("community").GetProperty("state").GetString()=="joja","preserve alternate route");
            Check(f.GetProperty("toolUpgrade").GetProperty("ready").GetBoolean(),"finished overnight");
            var axe=f.GetProperty("tools")[0];
            Check(axe.GetProperty("slot").GetInt32()==0 && axe.GetProperty("upgrades")[0].GetProperty("price").GetInt32()==2000,"tool data");
            Check(f.GetProperty("house").GetProperty("estimate").GetProperty("price").GetInt32()==10000,"first house");
            Check(f.GetProperty("builds")[0].GetProperty("source").GetString()=="estimate","no carpenter");
            Check(!f.GetProperty("builds")[1].GetProperty("unlocked").GetBoolean(),"locked");
            Check(f.GetProperty("construction")[0].GetProperty("days").GetInt32()==2,"building in progress");
            Check(f.GetProperty("nearby").GetArrayLength()==1,"bounded search");
            Check(f.GetProperty("quests")[0].GetProperty("days").GetInt32()==1,"quest deadline");
            Check(f.GetProperty("calendar").GetArrayLength()==2,"calendar");
            Check(f.GetProperty("people")[0].GetProperty("name").GetString()=="Leah","characters");
            Check(Game1.activeClickableMenu==null && farmer.Money==4000 && map.Objects.Count==2 && farmer.Items.Count==1,"nonmutating");
            var menu=new StardewValley.Menus.CarpenterMenu();
            menu.Blueprints.Add(new Plan{BuildCost=4750});
            Game1.activeClickableMenu=menu;
            Game1.player=new Farmer{Name="B",HouseUpgradeLevel=3,Money=15,homeLocation=new("CabinB")};
            StardewModdingAPI.Context.IsMainPlayer=false;
            map.Objects[new(14,12)]=new Item();
            map.Objects[new(16,12)]=new Item();
            map.Objects[new(15,11)]=new Item();
            map.terrainFeatures[new(15,13)]=new Tree();
            var b=JsonSerializer.SerializeToElement(WorldFacts.Read(Blocked));
            var blocks=b.GetProperty("gateBlocks");
            Check(blocks.GetArrayLength()==4,"four blocked directions near current cabin");
            bool tree=false;
            foreach(var t in blocks.EnumerateArray())
                if(t.GetProperty("terrain").GetString()=="Tree" && t.GetProperty("y").GetInt32()==13) tree=true;
            Check(tree && map.terrainFeatures.Count==1,"show actual tree without changing it");
            map.terrainFeatures.Clear();
            Check(JsonSerializer.SerializeToElement(WorldFacts.Read(Blocked)).GetProperty("gateBlocks").GetArrayLength()==0,
                  "one open path is enough");
            Check(b.GetProperty("builds")[0].GetProperty("source").GetString()=="menu" &&
                  b.GetProperty("builds")[0].GetProperty("cost").GetInt32()==4750,"current quote");
            Check(b.GetProperty("community").ValueKind==JsonValueKind.Null,"never evaluate host community on second screen");
            Check(b.GetProperty("toolUpgrade").ValueKind==JsonValueKind.Null && b.GetProperty("house").GetProperty("estimate").ValueKind==JsonValueKind.Null,"no stale tool or price");
            Check(b.GetProperty("home").GetString()=="CabinB" && f.GetProperty("home").GetString()=="CabinA","screen");
            Check(Game1.activeClickableMenu==menu && Game1.player.Money==15,"no exchange");
            Check(b.GetProperty("bed")[1].GetInt32()==9 && f.GetProperty("bed").ValueKind==JsonValueKind.Null,"own bed");
            Check(b.GetProperty("farmGate")[0].GetInt32()==15 && b.GetProperty("farmGate")[1].GetInt32()==12 &&
                f.GetProperty("farmGate").ValueKind==JsonValueKind.Null,"own cabin exit to farm");
            Game1.cabin.bed=null;
            Check(JsonSerializer.SerializeToElement(WorldFacts.Read(Blocked)).GetProperty("entry")[1].GetInt32()==10,
                "unloading can return to the doorway of a cabin without a bed");
            Check(JsonSerializer.SerializeToElement(WorldFacts.Read(Blocked)).GetProperty("bed").ValueKind==JsonValueKind.Null,"no fallback to entry");
            return n;
        }
    }
}
'@
Add-Type -TypeDefinition ($fixture+"namespace StardewBridge {"+$source.Replace("namespace StardewBridge;","")+"}") -IgnoreWarnings -WarningAction SilentlyContinue
"Passed $([StardewBridge.Cases]::Run()) local read checks."
$refs=foreach($name in 'System.Private.CoreLib','netstandard','mscorlib','System.Runtime','System.Collections','System.Linq','System.ObjectModel','System.Xml.ReaderWriter','System.Private.Xml','System.Memory','System.Text.Json','Microsoft.CSharp','xTile','MonoGame.Framework','Stardew Valley','StardewValley.GameData','StardewModdingAPI','smapi-internal\SMAPI.Toolkit.CoreInterfaces'){
    [Microsoft.CodeAnalysis.MetadataReference]::CreateFromFile((Join-Path $Game "$name.dll"))
}
$trees=foreach($file in 'WorldFacts.cs','CommunityNeeds.cs'){
    [Microsoft.CodeAnalysis.CSharp.CSharpSyntaxTree]::ParseText([IO.File]::ReadAllText("$PSScriptRoot/$file"))
}
$opts=[Microsoft.CodeAnalysis.CSharp.CSharpCompilationOptions]::new([Microsoft.CodeAnalysis.OutputKind]::DynamicallyLinkedLibrary)
$build=[Microsoft.CodeAnalysis.CSharp.CSharpCompilation]::Create('WorldFactsTest',[Microsoft.CodeAnalysis.SyntaxTree[]]$trees,[Microsoft.CodeAnalysis.MetadataReference[]]$refs,$opts)
$r=$build.Emit([IO.Stream]::Null)
if(!$r.Success){throw (($r.Diagnostics | Where-Object Severity -eq Error) -join [Environment]::NewLine)}
'WorldFacts compiled against installed game and SMAPI.'
