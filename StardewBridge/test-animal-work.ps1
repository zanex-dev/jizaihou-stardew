param([string]$Game = "${env:ProgramFiles(x86)}\Steam\steamapps\common\Stardew Valley")
$ErrorActionPreference = 'Stop'
$cases = @'
using System;
using System.Collections.Generic;
using System.Linq;
using System.Text.Json;
using Microsoft.Xna.Framework;
using StardewValley;
using StardewValley.Tools;
using StardewModdingAPI;

namespace StardewModdingAPI {
    static class Context { public static int ScreenId=1; public static bool IsWorldReady=true,IsMainPlayer,IsPlayerFree=true; }
}
namespace StardewValley.Tools {
    class MilkPail:Tool { public FarmAnimal animal; }
    class Shears:Tool { public FarmAnimal animal; }
}
namespace StardewValley {
    class Net<T> { public T Value; }
    class Item {
        public string QualifiedItemId,DisplayName,Stamp=Guid.NewGuid().ToString("N");
        public int Stack=1,Quality;
    }
    class Object:Item {
        public Net<long> owner=new();
        public bool Protected,IsSpawnedObject=true,CanBeGrabbed=true,Product=true,Forage;
        public bool isAnimalProduct()=>Product;
        public bool isForage()=>Forage;
    }
    class Tool:Item { public Farmer User; public Farmer getLastFarmerToUse()=>User; }
    static class ItemRegistry { public static string QualifyItemId(string id)=>id==null ? null : "(O)"+id; }
    class FarmAnimal {
        public Net<long> myID=new(),ownerID=new();
        public string displayName="Bessie";
        public Net<bool> wasPet=new(),hasEatenAnimalCracker=new();
        public Net<string> currentProduce=new();
        public Net<int> produceQuality=new();
        public Point TilePoint=new(3,4);
        public GameLocation homeInterior,currentLocation;
        public bool Adult=true;
        public bool isAdult()=>Adult;
        public object GetAnimalData()=>new();
        public bool CanGetProduceWithTool(Tool t)=>currentProduce.Value=="440" ? t is Shears : t is MilkPail;
        public Rectangle GetBoundingBox()=>new(TilePoint.X*64,TilePoint.Y*64,64,64);
        public void pet(Farmer p,bool automatic){
            if(automatic || p.ActiveObject?.QualifiedItemId=="(O)GoldenAnimalCracker") throw new Exception("unsafe pet");
            p.Calls++;
            if(Game1.Effect!="no_pet") wasPet.Value=true;
        }
    }
    static class Utility {
        public static FarmAnimal GetBestHarvestableFarmAnimal(IEnumerable<FarmAnimal> animals,Tool tool,Rectangle aim)=>
            animals.FirstOrDefault(a=>a.GetBoundingBox().Intersects(aim));
    }
    class Farmer {
        public const int gatherer=13;
        public HashSet<int> professions=new();
        public GameLocation currentLocation;
        public long UniqueMultiplayerID=-99;
        public bool IsLocalPlayer=true,CanMove=true,UsingTool,Full;
        public Point TilePoint=new(2,4);
        public float Stamina=40;
        public int CurrentToolIndex,Calls;
        public Net<int> toolPower=new();
        public object toolOverrideFunction;
        public Vector2 lastClick;
        public Vector2 GetToolLocation()=>lastClick;
        public void faceDirection(int d){}
        public List<Item> Items=new(){null,new MilkPail(),new Shears()};
        public Object ActiveObject=>Items[CurrentToolIndex] as Object;
        public Tool CurrentTool=>Items[CurrentToolIndex] as Tool;
        public int freeSpotsInInventory()=>Full ? 0 : 10;
        public bool couldInventoryAcceptThisItem(string id,int count,int quality)=>!Full;
        public bool isMoving()=>false;
        public void BeginUsingTool(){
            var a=Utility.GetBestHarvestableFarmAnimal(currentLocation.animals.Values,CurrentTool,
                new Rectangle((int)lastClick.X-32,(int)lastClick.Y-32,64,64));
            if(a==null || a.ownerID.Value==7) throw new Exception("wrong animal");
            Calls++;UsingTool=true;
            if(CurrentTool is MilkPail p) p.animal=a; else ((Shears)CurrentTool).animal=a;
        }
        public void Finish(FarmAnimal a,int amount,int quality=0){
            Stamina-=4;
            if(amount>0) Items.Add(new Object{QualifiedItemId=ItemRegistry.QualifyItemId(a.currentProduce.Value),Quality=quality,Stack=amount});
            a.currentProduce.Value=null;
            if(CurrentTool is MilkPail p) p.animal=null; else ((Shears)CurrentTool).animal=null;
            CurrentTool.User=this;UsingTool=false;
        }
    }
    class Layer { public int LayerWidth=10,LayerHeight=10; public Layer GetLayer(string id)=>this; }
    [Flags] enum CollisionMask { Objects=1,Buildings=2,Farmers=4,Characters=8,Furniture=16,TerrainFeatures=32,LocationSpecific=64,All=127 }
    class GameLocation {
        public string NameOrUniqueName="Farm";
        public GameLocation Root;
        public Layer Map=new();
        public List<Point> warps=new();
        public HashSet<Vector2> Walls=new(),Troughs=new();
        public Dictionary<Vector2,Object> Objects=new();
        public Dictionary<long,FarmAnimal> animals=new();
        public bool isTileOnMap(int x,int y)=>x>=0 && y>=0 && x<10 && y<10;
        public bool isTilePassable(Vector2 t)=>!Walls.Contains(t);
        public bool IsTileOccupiedBy(Vector2 t,CollisionMask m,CollisionMask ignore=0,bool useFarmerTile=false)=>
            m.HasFlag(CollisionMask.Characters) && animals.Values.Any(a=>a.TilePoint.ToVector2()==t);
        public string doesTileHaveProperty(int x,int y,string key,string layer)=>key=="Trough" && Troughs.Contains(new(x,y)) ? "T" : null;
        public GameLocation GetRootLocation()=>Root??this;
        public List<FarmAnimal> getAllFarmAnimals()=>animals.Values.ToList();
        public Net<int> piecesOfHay=new();
        public static Object GetHayFromAnySilo(GameLocation farm){
            if(farm.piecesOfHay.Value<1) throw new Exception("would use another silo");
            if(Game1.Effect!="free_hay") farm.piecesOfHay.Value--;
            return new Object{QualifiedItemId="(O)178"};
        }
        public bool checkAction(Point tile,int viewport,Farmer p){
            p.Calls++;
            var pos=tile.ToVector2();var item=Objects[pos];
            if(Game1.Effect!="not_collected") Objects.Remove(pos);
            if(item.isForage()) item.Quality=4;
            if(Game1.Effect!="no_gain") p.Items.Add(new Object{QualifiedItemId=Game1.Effect=="other" ? "(O)1" : item.QualifiedItemId,
                Quality=item.Quality, Stack=Game1.Effect=="extra" ? 2 : 1});
            return true;
        }
    }
    class Farm:GameLocation {}
    class AnimalHouse:GameLocation {
        public List<long> animalsThatLiveHere=new();
        public Net<int> animalLimit=new(){Value=4};
        public bool dropObject(Object hay,Vector2 pixel,int viewport,bool initial,Farmer p){
            p.Calls++;
            var pos=new Vector2((int)pixel.X/64,(int)pixel.Y/64);
            if(!Troughs.Contains(pos)) throw new Exception("not a trough");
            return Game1.Effect!="no_hay" && Objects.TryAdd(pos,hay);
        }
    }
    static class Game1 {
        public static Farm Farm;
        public static Farmer player;
        public static GameLocation currentLocation=>player.currentLocation;
        public static Farm getFarm()=>Farm;
        public static int viewport,timeOfDay=900;
        public static string Effect;
        public static readonly (int TotalDays,int Year) Date=(7,1);
    }
}
namespace StardewBridge {
    class SeatBinding { public int Screen=1; public string Seat="p2"; public bool Owns(int screen,long id)=>screen==1 && id==-99; }
    class JobRequest {
        public string op,seat="p2";public int day=7;
        public (string owner,string map,int[] tile) args;
    }
    class JobLedger { public bool Active=true; public bool Owns(JobRequest cmd)=>Active; }
    static class Booths { public static bool CanMoveInput()=>true; }
    class SeatWalk {
        public SeatWalk(SeatBinding b,JobLedger l,JobRequest j,long s,long d,int reach=0,Func<int,int,bool> reserved=null,
            int searchBudget=4096,(string Map,int X,int Y)? waypoint=null) {
            if(waypoint is not {} w || Math.Abs(w.X-j.args.tile[0])+Math.Abs(w.Y-j.args.tile[1])!=1 ||
                w.Map!=j.args.map || reach!=0) throw new Exception("need a separate reachable stand, not the animal tile");
        }
        public string Tick(long s,long now)=>"completed";
        public string Reason=>"arrived";
        public (int X,int Y)? NextTile=>null;
        public void Stop() {}
        public void ReleaseFrame() {}
    }
    static class Depot {
        public static string Stamp(Item item)=>item.Stamp;
        public static bool Plain(Item item)=>item is StardewValley.Object o && !o.Protected;
    }
    public static class AnimalChecks {
        public static int Run(){
            int tests=0;
            Farm farm=null; Farmer p=null; AnimalHouse house=null; FarmAnimal a=null;
            AnimalWork work=null; JobLedger ledger=null; AnimalOffer offer=null;
            var pos=new Vector2(3,4);
            void Check(bool ok,string name){
                if(!ok) throw new Exception(name+" ("+work?.Status+", "+work?.Reason+")");
                tests++;
            }
            void Reset(bool inside=false){
                Game1.Effect="";Game1.timeOfDay=900;Context.IsPlayerFree=true;
                farm=Game1.Farm=new Farm();farm.piecesOfHay.Value=2;
                house=new AnimalHouse{Root=farm,NameOrUniqueName="Barn_fa8"};
                p=Game1.player=new Farmer{currentLocation=inside ? house : farm};
                a=new FarmAnimal{homeInterior=house,currentLocation=p.currentLocation};
                a.myID.Value=-91234567890123456;a.ownerID.Value=-99;
                p.currentLocation.animals.Add(a.myID.Value,a);house.animalsThatLiveHere.Add(a.myID.Value);
                work=null;
            }
            void Barn(){
                Reset(true);a.TilePoint=new(6,6);house.Troughs.Add(pos);
            }
            StardewValley.Object Egg(){
                Barn();return house.Objects[pos]=new(){QualifiedItemId="(O)176",Quality=2};
            }
            AnimalOffer Find(string op)=>AnimalWork.Read().FirstOrDefault(row=>row.op==op);
            void Start(AnimalOffer row,Func<int,int,bool> reserved=null){
                var job=new JobRequest{op=row.op,args=("p2",row.map,new[]{row.x,row.y})};
                work=new AnimalWork(new(),ledger=new(),job,1,5000,row.target,reserved);
            }
            void Act(){work.Tick(2,20);work.ReleaseFrame();work.Tick(3,30);work.ReleaseFrame();}
            JsonElement Proof()=>JsonSerializer.SerializeToElement(work.Evidence);
            Reset();offer=Find("pet");
            Check(offer!=null && offer.target.animalId=="-91234567890123456" && offer.map=="Farm","signed animal id");
            Start(offer);Act();work.Tick(4,40);
            Check(a.wasPet.Value && work.Outcome=="done" && p.Calls==1 && Proof().GetProperty("petAfter").GetBoolean(),"single pet");
            Check(Find("pet")==null,"already pet excluded");
            Reset();a.ownerID.Value=0;Start(Find("pet"));Act();Check(work.Outcome=="done","unowned");
            Reset();a.ownerID.Value=7;Check(Find("pet")==null,"host animal hidden");
            Reset();Start(Find("pet"));work.Tick(2,20);a.ownerID.Value=7;Act();Check(p.Calls==0,"owner changed");
            Reset();Start(Find("pet"));work.Tick(2,20);a.wasPet.Value=true;Act();
            Check(work.Outcome=="skipped" && p.Calls==0,"someone petted first");
            Reset();Start(Find("pet"));a.TilePoint=new(3,5);Act();Check(p.Calls==0,"animal moved");
            Reset();Start(Find("pet"));p.currentLocation=house;Act();Check(p.Calls==0,"map changed");
            Reset();Start(Find("pet"));p.TilePoint=new(0,0);farm.Walls.Add(new(1,0));farm.Walls.Add(new(0,1));Act();
            Check(work.Reason=="no_path" && p.Calls==0,"inaccessible animal");
            Reset();Start(Find("pet"),(x,y)=>true);p.TilePoint=new(0,0);Act();
            Check(work.Status=="running" && p.Calls==0,"reserved tiles are temporary");
            Reset(true);Check(Find("pet").map=="Barn_fa8","real interior identity");
            house.Root=new Farm();Check(Find("pet")==null,"unrelated interior");
            Reset();Start(Find("pet"));Game1.timeOfDay=1900;Act();Check(p.Calls==0,"asleep");
            Reset();Start(Find("pet"));p.Items[0]=new StardewValley.Object{QualifiedItemId="(O)GoldenAnimalCracker"};Act();
            Check(p.Calls==0,"never give a cracker");
            Reset();Game1.Effect="no_pet";Start(Find("pet"));Act();Check(work.Status=="unknown" && p.Calls==1,"no pet proof");
            Reset();Start(Find("pet"));ledger.Active=false;Act();Check(work.Status=="cancelled" && p.Calls==0,"cancelled");
            Reset();Start(Find("pet"));work.Tick(2,20);Context.IsPlayerFree=false;Act();Check(p.Calls==0,"menu");
            Barn();Start(Find("feed"));Act();
            Check(work.Outcome=="done" && farm.piecesOfHay.Value==1 && house.Objects[pos].QualifiedItemId=="(O)178" &&
                Proof().GetProperty("hayAfter").GetInt32()==1,"one trough, one hay");
            Barn();Start(Find("feed"));work.Tick(2,20);house.Objects[pos]=new(){QualifiedItemId="(O)178"};Act();
            Check(work.Outcome=="skipped" && farm.piecesOfHay.Value==2 && p.Calls==0,"already filled");
            Barn();Start(Find("feed"));farm.piecesOfHay.Value=0;Act();Check(p.Calls==0,"empty local silo");
            Barn();Start(Find("feed"));house.Troughs.Clear();Act();Check(p.Calls==0 && farm.piecesOfHay.Value==2,"changed trough");
            Barn();house.animalsThatLiveHere.Add(99);Check(Find("feed")==null,"missing resident");
            var outside=new FarmAnimal{homeInterior=house,currentLocation=farm};outside.myID.Value=99;outside.ownerID.Value=7;
            farm.animals.Add(99,outside);Check(Find("feed")==null,"host animal outside still protects trough");
            outside.ownerID.Value=0;Check(Find("feed")!=null,"unowned outdoor resident");
            foreach(string effect in new[]{"free_hay","no_hay"}){
                Barn();Start(Find("feed"));Game1.Effect=effect;Act();work.Tick(4,40);
                Check(work.Status=="unknown" && p.Calls==1,effect);
            }
            var egg=Egg();Start(Find("collect"));Act();
            Check(work.Outcome=="done" && p.Items.Last().Quality==2 && p.Calls==1 && !house.Objects.ContainsKey(pos),"floor pickup");
            egg=Egg();egg.Protected=true;Check(Find("collect")==null,"protected egg");
            egg=Egg();egg.CanBeGrabbed=false;Check(Find("collect")==null,"not a pickup");
            Egg();a.ownerID.Value=7;Check(Find("collect")==null,"host produce");
            Egg();Start(Find("collect"));house.Objects[pos]=new(){QualifiedItemId="(O)176",Quality=2};Act();
            Check(p.Calls==0,"same-id floor replacement");
            Egg();Start(Find("collect"));work.Tick(2,20);house.Objects.Remove(pos);Act();
            Check(p.Calls==0 && work.Outcome=="skipped","someone picked up first");
            Egg();Start(Find("collect"));p.Full=true;Act();Check(p.Calls==0 && house.Objects.ContainsKey(pos),"full bag");
            foreach(string effect in new[]{"not_collected","no_gain","other","extra"}){
                Egg();Start(Find("collect"));Game1.Effect=effect;Act();Check(work.Status=="unknown" && p.Calls==1,effect);
            }
            Reset();a.TilePoint=new(6,6);p.professions.Add(Farmer.gatherer);
            farm.Objects[pos]=new(){QualifiedItemId="(O)430",Forage=true};
            Game1.Effect="extra";Start(Find("collect"));Act();
            Check(work.Outcome=="done" && Proof().GetProperty("qualityAfter").GetInt32()==4 &&
                Proof().GetProperty("itemDelta").GetInt32()==2,"truffle quality and gatherer bonus");
            foreach(var produce in new[]{"184","440"}){
                Reset();a.currentProduce.Value=produce;a.produceQuality.Value=2;a.hasEatenAnimalCracker.Value=true;
                offer=Find("collect");Start(offer);Act();work.Tick(4,40);p.Finish(a,2,2);work.ReleaseFrame();
                Check(work.Outcome=="done" && p.Calls==1 && p.CurrentToolIndex==(produce=="440"?2:1) &&
                    Proof().GetProperty("itemDelta").GetInt32()==2,"correct tool, quality, quantity "+produce);
            }
            Reset();a.currentProduce.Value="184";Start(Find("collect"));p.Items[1]=new MilkPail();Act();Check(p.Calls==0,"tool replacement");
            Reset();a.currentProduce.Value="184";Start(Find("collect"));p.Full=true;Act();Check(p.Calls==0,"pail with full bag");
            Reset();a.currentProduce.Value="184";Start(Find("collect"));p.Stamina=3;Act();Check(p.Calls==0,"stamina below milk cost");
            Reset();a.currentProduce.Value="184";Start(Find("collect"));a.hasEatenAnimalCracker.Value=true;Act();
            Check(p.Calls==0,"produce amount changed");
            Reset();a.currentProduce.Value="184";Start(Find("collect"));a.currentProduce.Value=null;Act();
            Check(work.Outcome=="skipped" && p.Calls==0,"already milked");
            Reset();a.currentProduce.Value="184";Start(Find("collect"));farm.animals.Clear();
            outside.currentLocation=farm;outside.ownerID.Value=7;outside.TilePoint=a.TilePoint;
            farm.animals.Add(99,outside);farm.animals.Add(a.myID.Value,a);Act();Check(p.Calls==0,"tool would hit someone else's animal");
            foreach(var pair in new[]{(0,0),(1,2),(2,0)}){
                Reset();a.currentProduce.Value="184";Start(Find("collect"));Act();work.Tick(4,40);p.Finish(a,pair.Item1,pair.Item2);
                work.ReleaseFrame();work.Tick(5,50);Check(work.Status=="unknown" && p.Calls==1,"wrong harvest delta or quality");
            }
            Reset();a.currentProduce.Value="184";Start(Find("collect"));Act();a.currentProduce.Value=null;work.Tick(4,40);
            Check(work.Status=="unknown" && p.Calls==1,"another screen collected");
            Reset();a.currentProduce.Value="184";Start(Find("collect"));Act();work.Stop();work.Tick(4,40);
            Check(work.Outcome=="unknown" && p.Calls==1,"cancelled after starting");
            Barn();house.Troughs.Add(new(2,3));farm.piecesOfHay.Value=1;
            var batch=AnimalWork.Read().Where(row=>row.op=="feed").ToArray();
            Start(batch[0]);Act();var first=work.Outcome;Start(batch[1]);Act();
            Check(first=="done" && work.Outcome!="done" && p.Calls==1,"partial batch only credits one trough");
            return tests;
        }
    }
}
'@
$files='IJobAction.cs','RouteSearch.cs','AnimalWork.cs'
$refs='System.Private.CoreLib','mscorlib','netstandard','System.Runtime','System.Collections','System.ObjectModel','System.Text.Json','System.Memory','System.Linq','MonoGame.Framework'
function Test-AnimalCompilation([string]$Fixture,[IO.Stream]$Stream) {
    $references = foreach ($name in $refs) {
        [Microsoft.CodeAnalysis.MetadataReference]::CreateFromFile((Join-Path $Game "$name.dll"))
    }
    $trees = foreach ($file in $files) {
        $path=Join-Path $PSScriptRoot $file
        [Microsoft.CodeAnalysis.CSharp.CSharpSyntaxTree]::ParseText([IO.File]::ReadAllText($path),[Microsoft.CodeAnalysis.CSharp.CSharpParseOptions]::Default,$path)
    }
    $trees += [Microsoft.CodeAnalysis.CSharp.CSharpSyntaxTree]::ParseText($Fixture)
    $opts=[Microsoft.CodeAnalysis.CSharp.CSharpCompilationOptions]::new([Microsoft.CodeAnalysis.OutputKind]::DynamicallyLinkedLibrary)
    $build=[Microsoft.CodeAnalysis.CSharp.CSharpCompilation]::Create('AnimalWorkChecks',
        [Microsoft.CodeAnalysis.SyntaxTree[]]$trees,[Microsoft.CodeAnalysis.MetadataReference[]]$references,$opts)
    $result=$build.Emit($Stream)
    if (!$result.Success) { throw (($result.Diagnostics | Where-Object Severity -eq 'Error') -join [Environment]::NewLine) }
}
$buffer=[IO.MemoryStream]::new()
Test-AnimalCompilation $cases $buffer
[void][Reflection.Assembly]::LoadFrom((Join-Path $Game 'MonoGame.Framework.dll'))
$type=[Reflection.Assembly]::Load($buffer.ToArray()).GetType('StardewBridge.AnimalChecks')
Write-Output "$($type::Run()) animal checks passed in simulated frames."
$files += 'SeatBinding.cs','SeatWalk.cs','JobLedger.cs','Depot.cs'
$refs += 'System.Xml.ReaderWriter','System.Private.Xml','xTile','Stardew Valley','StardewValley.GameData','StardewModdingAPI','smapi-internal\SMAPI.Toolkit.CoreInterfaces'
$inputSignatures=@'
namespace StardewBridge;
static class Booths {
    public static bool CanMoveInput(bool allowFade=false)=>throw new System.NotSupportedException();
    public static bool HoldMove(int direction)=>throw new System.NotSupportedException();
    public static void ReleaseFrame()=>throw new System.NotSupportedException();
}
'@
Test-AnimalCompilation $inputSignatures ([IO.Stream]::Null)
Write-Output 'AnimalWork and SeatWalk compiled against game and SMAPI assemblies.'
