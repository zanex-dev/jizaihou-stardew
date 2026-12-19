param([string]$Game = "${env:ProgramFiles(x86)}\Steam\steamapps\common\Stardew Valley")
$ErrorActionPreference = 'Stop'
$file = Join-Path $PSScriptRoot 'BinPassage.cs'
if (!(Test-Path -LiteralPath $file)) { throw 'Missing BinPassage.cs' }
$source = [IO.File]::ReadAllText($file)
$script:checks = 0
function Assert-Passage([bool]$ok, [string]$title) {
    if (!$ok) { throw $title }
    $script:checks++
}

# 仅检查输入和授权边界，路径与障碍分类由下面的内存测试直接调用实现。
foreach ($guard in 'passage.inspect','passage.clear','Booths.CanMoveInput()','Booths.HoldMove(',
    'Shipping.Bins(', 'Shipping.Adjacent(', 'Shipping.Walkable(', 'Shipping.Goals(',
    'Game1.activeClickableMenu', 'Game1.game1.IsActiveNoOverlay','Seats.Current()','Game1.Date.TotalDays',
    'map.terrainFeatures', 'map.warps', 'map.farmers', 'TouchAction', 'map.isWaterTile(',
    'me.GetToolLocation()', 'me.BeginUsingTool()', 'isHeavyHitter()', 'me.Stamina', 'me.UsingTool',
    'Depot.Safe(','ReferenceEquals(', '另行确认出货') {
    Assert-Passage ($source.Contains($guard)) "Missing guard $guard"
}
Assert-Passage ($source -notmatch '\.(?:DoFunction|performToolAction|removeObject|warpFarmer|shipItem|setTileLocation|addItemToInventory|ConsumeStack|removeItemFromInventory)\(|\.(?:Stamina|health|Position|Stack)\s*(?:[-+]=|=(?!=)|\+\+|--)|\.Objects\.Remove\(|\.Items\s*\[[^]]+\]\s*=(?!=)') 'Direct world manipulation'
Assert-Passage (([regex]::Matches($source,'\.BeginUsingTool\(')).Count -eq 1) 'Only one place can swing'

$fixture = @'
using System;
using System.Collections.Generic;
using Microsoft.Xna.Framework;
using StardewValley;
using StardewValley.Buildings;
using Stock=StardewValley.Object;
namespace StardewBridge;
internal static class Booths {
    public static bool CanMoveInput(bool allowFade=false) => throw new Exception("no live input");
    public static bool HoldMove(int direction) => throw new Exception("no live movement");
    public static bool OpenBin(ShippingBin bin,Vector2 tile) => throw new Exception("no live bin");
}
public static class PassageChecks {
    private static int checks;
    private static void Check(bool ok,string label) {
        if(!ok) throw new Exception(label);
        checks++;
    }
    private static Stock Rock(string id="343") =>
        new Stock{ItemId=id,Name="Stone",Category=-999,Stack=1,MinutesUntilReady=1};
    private static Stock Weed(string id="675") {
        var item=new Stock{ItemId=id,Name="Weeds",Category=-999,Stack=1,MinutesUntilReady=0};
        item.fragility.Value=2;
        return item;
    }
    public static int Run() {
        var start=new Point(0,0);
        var goal=new Point(4,0);
        HashSet<Point> goals=new(){goal};
        int Row(Point p) => p.Y==0 && p.X>=0 && p.X<=4 ? 1 : -1;
        Check(BinPassage.Path(start,goals,Row)==null,"never clear a partial path requiring four hits");
        var three=BinPassage.Path(start,goals,p=>p==goal?0:Row(p));
        Check(three!=null && three.Count==4 && three[0]==new Point(1,0) && three[3]==goal,"three barriers");
        int Grid(Point p) => p.X<0||p.X>4||p.Y<0||p.Y>1 ? -1 : p.Y==0 && p.X==2 ? 1 : 0;
        var open=BinPassage.Path(start,goals,Grid);
        Check(open.Count==6 && !open.Contains(new Point(2,0)),"walk around a shortcut with debris");
        var one=BinPassage.Path(start,goals,p=>p.X==3 && p.Y==0 ? 1 : p.X==2 && p.Y==1 ? 1 : Grid(p));
        Check(one.Count==6 && one.Contains(new Point(2,1)) && !one.Contains(new Point(3,0)),"one hit beats two");
        var direct=BinPassage.Path(start,goals,p=>p.X==2 && p.Y==1 ? 1 : Grid(p));
        Check(direct.Count==4,"shortest path for equal counts");
        Check(BinPassage.Path(start,new(){goal,new(1,1)},Grid).Count==2,"choose any reachable bin");
        Check(BinPassage.Path(start,new(){start},Grid).Count==0,"already at a bin");
        Check(BinPassage.Path(start,new(),Grid)==null,"no bin");
        Check(BinPassage.Path(start,goals,p=>p.X==3?-1:Grid(p))==null,"do not clear toward a dead end");
        int calls=0;
        Check(BinPassage.Path(start,new(){new(10000,0)},p=>++calls>0?0:1)==null && calls<=12000,"bounded search");

        // 实验田两格相连，必须先清 (30,13) 杂草，再处理 (29,13) 小石头。
        var route=BinPassage.Path(new(31,13),new(){new(28,13)},
            p=>p.Y!=13 || p.X<28 || p.X>31 ? -1 : p.X==28 ? 0 : 1);
        Check(route.Count==3 && route[0]==new Point(30,13) && route[1]==new Point(29,13),"two consecutive obstacles");
        foreach(var id in new[]{"343","450"})
            Check(BinPassage.Kind(Rock(id))=="小石头","ordinary rock "+id);
        foreach(var id in new[]{"674","675","676","677","678","679","784","785","786"})
            Check(BinPassage.Kind(Weed(id))=="杂草","ordinary weed "+id);
        foreach(var id in new[]{"390","24","294","295","74","590","751","custom.rock"})
            Check(BinPassage.Kind(Rock(id))==null,"unapproved item "+id);
        var rock=Rock();
        rock.MinutesUntilReady=2; Check(BinPassage.Kind(rock)==null,"cannot assume one swing");
        rock=Rock();rock.Stack=2; Check(BinPassage.Kind(rock)==null,"stack");
        rock=Rock();rock.Category=0; Check(BinPassage.Kind(rock)==null,"not debris");
        rock=Rock();rock.Quality=1; Check(BinPassage.Kind(rock)==null,"quality");
        rock=Rock();rock.modData["test/key"]="v"; Check(BinPassage.Kind(rock)==null,"modded object");
        rock=Rock();rock.questItem.Value=true; Check(BinPassage.Kind(rock)==null,"quest item");
        rock=Rock();rock.bigCraftable.Value=true; Check(BinPassage.Kind(rock)==null,"craftable");
        Check(BinPassage.Kind(Weed("343"))==null && BinPassage.Kind(Rock("675"))==null,"identity and kind");
        Check(BinPassage.Kind(null)==null,"empty");
        var test=new BinPassage();
        Check(!test.Busy && test.Tick()==null,"no input before approval");
        test.Stop();Check(!test.Busy && test.Tick()==null,"stop is idempotent");
        return checks;
    }
}
'@
$refs = foreach ($name in 'System.Private.CoreLib','netstandard','mscorlib','System.Runtime','System.Collections',
    'System.ObjectModel','System.Text.Json','System.Memory','System.Xml.ReaderWriter','System.Private.Xml',
    'MonoGame.Framework','Stardew Valley','StardewValley.GameData','StardewModdingAPI',
    'smapi-internal\SMAPI.Toolkit.CoreInterfaces','xTile'){
    [Microsoft.CodeAnalysis.MetadataReference]::CreateFromFile((Join-Path $Game "$name.dll"))
}
$trees=foreach ($code in $source,$fixture,([IO.File]::ReadAllText((Join-Path $PSScriptRoot 'Shipping.cs'))),
              ([IO.File]::ReadAllText((Join-Path $PSScriptRoot 'Seats.cs'))),
              ([IO.File]::ReadAllText((Join-Path $PSScriptRoot 'Depot.cs')))){
    [Microsoft.CodeAnalysis.CSharp.CSharpSyntaxTree]::ParseText($code)
}
$opts=[Microsoft.CodeAnalysis.CSharp.CSharpCompilationOptions]::new([Microsoft.CodeAnalysis.OutputKind]::DynamicallyLinkedLibrary)
$build=[Microsoft.CodeAnalysis.CSharp.CSharpCompilation]::Create('PassageCheck',
    [Microsoft.CodeAnalysis.SyntaxTree[]]$trees,[Microsoft.CodeAnalysis.MetadataReference[]]$refs,$opts)
$buffer=[IO.MemoryStream]::new()
$result=$build.Emit($buffer)
if (!$result.Success){ throw ($result.Diagnostics -join [Environment]::NewLine) }
foreach ($name in 'MonoGame.Framework','StardewValley.GameData','xTile','Stardew Valley','StardewModdingAPI'){
    [void][Reflection.Assembly]::LoadFrom((Join-Path $Game "$name.dll"))
}
$cases=[Reflection.Assembly]::Load($buffer.ToArray()).GetType('StardewBridge.PassageChecks')
$installed=$cases::Run()

# 用独立的内存地图模拟分屏更新，绝不访问运行中的 Game1，也不写入游戏目录。
$simulation=@'
using System;
using System.Collections.Generic;
using System.Text.Json;
using Microsoft.Xna.Framework;
using Microsoft.Xna.Framework.Input;
using StardewValley;
using StardewValley.Buildings;
using StardewValley.Tools;
using Stock=StardewValley.Object;

namespace StardewModdingAPI {
    static class Context {public static bool IsWorldReady=true, IsMainPlayer;}
}
namespace StardewValley.Tools {
    class Pickaxe { public bool isHeavyHitter()=>true; }
}
namespace StardewValley.Buildings {
    class ShippingBin {}
}
namespace StardewValley {
    [Flags] enum CollisionMask {None=0,Objects=1,Farmers=2,All=255}
    class Net {public int Value;}
    class Object {
        public int Stack=1,MinutesUntilReady,shakeTimer;
        public (bool Value,bool unused) readyForHarvest;
        public Net fragility=new();
        public Farm Location;
        public Vector2 TileLocation;
        public string QualifiedItemId;
        public bool IsWeeds()=>QualifiedItemId=="(O)675";
        public bool IsBreakableStone()=>QualifiedItemId=="(O)343";
    }
    class Farm {
        public string NameOrUniqueName="Farm";
        public object afterQuestion;
        public Dictionary<Vector2,Stock> Objects=new();
        public Dictionary<Vector2,object> terrainFeatures=new();
        public List<Point> warps=new();
        public List<Farmer> farmers=new();
        public bool isWaterTile(int x,int y)=>false;
        public bool isTileOnMap(int x,int y)=>y==13 && x>=28 && x<=31;
        public string doesTileHaveProperty(int x,int y,string key,string layer)=>null;
        public bool IsTileBlockedBy(Vector2 p,CollisionMask a,CollisionMask b,bool c)=>false;
        public Object getObjectAtTile(int x,int y)=>Objects.GetValueOrDefault(new Vector2(x,y));
    }
    class Farmer {
        public int health=100,maxHealth=100,CurrentToolIndex,UniqueMultiplayerID=4,swings;
        public float Stamina=60;
        public bool IsLocalPlayer=true,CanMove=true,UsingTool,isEating,canOnlyWalk;
        public object controller,TemporaryItem,CursorSlotItem;
        public Net toolPower=new();
        public Point TilePoint=new(31,13);
        public Point StandingPixel=>new(TilePoint.X*64+32,TilePoint.Y*64+32);
        public Rectangle GetBoundingBox()=>new(StandingPixel.X-16,StandingPixel.Y-16,32,32);
        public Farm currentLocation=>Game1.currentLocation;
        public List<Pickaxe> Items=new(){null,new Pickaxe()};
        public Pickaxe CurrentTool=>Items[CurrentToolIndex];
        public Farmer team=>this;
        public object GetIncomingProposal()=>null;
        public object GetOutgoingProposal()=>null;
        public bool isRidingHorse()=>false;
        public bool IsSitting()=>false;
        public bool isMoving()=>false;
        public void faceDirection(int facing){}
        public Vector2 lastClick;
        public Vector2 GetToolLocation()=>lastClick;
        public void BeginUsingTool(){swings++;}
    }
    class Game1 {
        public static Farmer player;
        public static Game1 input=new();
        public MouseState Mouse;
        public MouseState GetMouseState()=>Mouse;
        public static Farm currentLocation;
        public static Farm getFarm()=>currentLocation;
        public static object locationRequest,currentMinigame,CurrentEvent,activeClickableMenu,textEntry;
        public static bool dialogueUp,eventUp,IsChatting,paused,HostPaused,freezeControls;
        public static int timeOfDay=900;
        public static Game1 Date=new(),game1=new();
        public int TotalDays=5;
        public bool IsActiveNoOverlay=true;
        public static bool IsFading()=>false;
    }
}
namespace StardewBridge {
    static class Seats { public static string Current()=>"p4"; }
    static class Depot { public static bool Safe(Stock o)=>o!=null; }
    static class Booths {
        public static bool idle;
        public static bool CanMoveInput()=>idle;
        public static bool HoldMove(int dir) {
            if(!idle || dir!=3) throw new Exception("unexpected movement");
            Game1.player.TilePoint+=new Point(-1,0);
            return true;
        }
    }
    static class Shipping {
        public static ShippingBin bin;
        public static IEnumerable<ShippingBin> Bins(Farm map) {yield return bin;}
        public static HashSet<Point> Goals(Farm map)=>new(){new(28,13)};
        public static bool Adjacent(ShippingBin b,Point p,out Point target) {target=new(27,13);return p==new Point(28,13);}
        public static bool Walkable(Farm map,Farmer me,Point p)=>map.isTileOnMap(p.X,p.Y)&&map.getObjectAtTile(p.X,p.Y)==null;
    }
    public static class Scenarios {
        private static int checks;
        private static void Check(bool ok,string why){if(!ok)throw new Exception(why);checks++;}
        private static Farm map;
        private static Farmer me;
        private static BinPassage run;
        private static Vector2 weed=new(30,13),stone=new(29,13);
        private static Stock Weed()=>new Stock{QualifiedItemId="(O)675",Location=map,TileLocation=weed,fragility=new(){Value=2}};
        private static JsonElement Actions()=>JsonSerializer.SerializeToElement(run.Read()).GetProperty("actions");
        private static JsonElement Setup() {
            Booths.idle=true;
            Game1.activeClickableMenu=null;
            Game1.input.Mouse=default;
            Game1.game1.IsActiveNoOverlay=false;
            Shipping.bin=new();
            run=new();
            Game1.currentLocation=map=new();
            Game1.player=me=new();
            map.farmers.Add(me);
            map.Objects[weed]=Weed();
            map.Objects[stone]=new Stock{QualifiedItemId="(O)343",Location=map,TileLocation=stone,MinutesUntilReady=1};
            var first=Actions();
            Check(first.GetArrayLength()==1 && !first[0].GetProperty("confirm").GetBoolean(),"inspect visible in panel");
            Game1.game1.IsActiveNoOverlay=true;
            run.Run("passage.inspect",first[0].GetProperty("args"));
            Game1.game1.IsActiveNoOverlay=false;
            var choice=Actions()[1];
            string label=choice.GetProperty("label").GetString();
            Check(choice.GetProperty("confirm").GetBoolean() && label.Contains("(30,13) 杂草") &&
                label.Contains("(29,13) 小石头") && label.Contains("最多 2 镐") && label.Contains("4 体力"),"review each stroke");
            Check(me.swings==0 && me.CurrentToolIndex==0 && !run.Busy,"inspection has no side effects");
            Game1.game1.IsActiveNoOverlay=true;
            return choice.GetProperty("args");
        }
        private static void Start() {
            var args=Setup();
            Check(run.Run("passage.clear",args).StartsWith("已开始") && run.Busy,"confirmed");
        }
        private static void Wait() {
            for(int i=0; i<24 && run.Busy;i++)run.Tick();
        }
        public static int Run() {
            foreach(var change in new Action[]{
                ()=>map.Objects[weed]=Weed(), ()=>map.Objects.Remove(stone), ()=>map.terrainFeatures[stone]=new(),
                ()=>map.warps.Add(new Point(30,13)), ()=>Shipping.bin=new(), ()=>me.Stamina=25,
                ()=>me.Items[1]=new(), ()=>Game1.game1.IsActiveNoOverlay=false, ()=>Game1.Date.TotalDays++,
                ()=>run.Stop(), ()=>map.farmers.Add(new Farmer{TilePoint=new Point(30,13)})
            }) {
                var args=Setup();
                change();
                run.Run("passage.clear",args);
                Check(!run.Busy && me.swings==0 && me.CurrentToolIndex==0,"never accept a stale preview");
            }
            foreach(var change in new Action[]{ ()=>Booths.idle=false, ()=>Game1.activeClickableMenu=new(),
                    ()=>Game1.input.Mouse=new MouseState(0,0,0,ButtonState.Released,ButtonState.Pressed,
                        ButtonState.Released,ButtonState.Released,ButtonState.Released),
                    ()=>me.CurrentToolIndex=0, ()=>Game1.game1.IsActiveNoOverlay=false, ()=>me.health--,
                    ()=>map.terrainFeatures[weed]=new(), ()=>map.Objects[weed]=Weed(),
                    ()=>map.farmers.Add(new Farmer{TilePoint=new Point(29,13)}), ()=>run.Stop() }) {
                Start();
                change();run.Tick();
                Check(!run.Busy && me.swings==0,"recheck on the frame of input");
            }
            Start();Wait();
            Check(!run.Busy && me.swings==1,"never repeat a failed strike");
            Start();run.Tick();run.Stop();map.Objects.Remove(weed);Wait();
            Check(!run.Busy && me.swings==1,"stop during an animation");
            Start();run.Tick();
            Check(me.swings==1 && me.lastClick.X==30*64+32,"weed first");
            map.Objects.Remove(weed);
            for(int i=0;i<20 && me.swings==1;i++)run.Tick();
            Check(me.swings==2 && me.lastClick.X==29*64+32,"stone after moving into cleared tile");
            map.Objects.Remove(stone);Wait();
            Check(!run.Busy && me.swings==2 && me.TilePoint==new Point(30,13),"stop before advancing to bin");
            return checks;
        }
    }
}
'@
$mockRefs=$refs | Where-Object { $_.Display -notmatch '(Stardew Valley|StardewValley.GameData|StardewModdingAPI)\.dll$' }
$mockTrees=foreach ($code in $source,$simulation){[Microsoft.CodeAnalysis.CSharp.CSharpSyntaxTree]::ParseText($code)}
$simBuild=[Microsoft.CodeAnalysis.CSharp.CSharpCompilation]::Create('PassageSimulation',
    [Microsoft.CodeAnalysis.SyntaxTree[]]$mockTrees,[Microsoft.CodeAnalysis.MetadataReference[]]$mockRefs,$opts)
$simBuffer=[IO.MemoryStream]::new()
$simResult=$simBuild.Emit($simBuffer)
if(!$simResult.Success){throw ($simResult.Diagnostics -join [Environment]::NewLine)}
$simCases=[Reflection.Assembly]::Load($simBuffer.ToArray()).GetType('StardewBridge.Scenarios')
$simulated=$simCases::Run()
Write-Output "$($script:checks + $installed + $simulated) passage checks passed ($installed installed, $simulated simulated, $script:checks guards)."
