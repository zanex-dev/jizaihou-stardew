param([string]$Game = "${env:ProgramFiles(x86)}\Steam\steamapps\common\Stardew Valley")
$ErrorActionPreference = 'Stop'
# 分屏副本、原版箱锁的异步回调和槽位变化在离线环境驱动。最后单独编译真实引用。
$cases = @'
using System;
using System.Collections.Generic;
using System.Text.Json;
using Microsoft.Xna.Framework;
using StardewModdingAPI;
using StardewValley;
using StardewValley.Objects;
using Stock=StardewValley.Object;

namespace Microsoft.Xna.Framework {
    readonly record struct Vector2(float X,float Y);
    readonly record struct Point(int X,int Y) {
        public Vector2 ToVector2()=>new(X,Y);
        public static Point operator +(Point a, Point b)=>new(a.X+b.X,a.Y+b.Y);
    }
}
namespace StardewModdingAPI {
    static class Context {
        public static bool IsWorldReady=true, IsMainPlayer, IsPlayerFree=true, IsSplitScreen=true;
        public static int ScreenId=1;
    }
}
namespace StardewValley {
    class Ref<T>{ public T Value; }
    class Item {
        public string QualifiedItemId="(O)196", Name="same", DisplayName="同名", SetFlagOnPickup;
        public int Stack=1,Quality;
        public bool isLostItem;
        public int maximumStackSize()=>999;
        public bool canStackWith(Item other)=>other.QualifiedItemId==QualifiedItemId && other.Quality==Quality;
        public Item getOne()=>new Object{QualifiedItemId=QualifiedItemId,Quality=Quality};
    }
    class Tool:Item {}
    class Object:Item {
        public bool IsRecipe,specialItem;
        public Ref<bool> questItem=new();
        public Ref<string> questId=new(),orderData=new(),preserve=new();
        public Ref<Item> heldObject=new();
        public Ref<long> owner=new(){Value=10};
        public class Data { public bool Any()=>false; }
        public Data modData=new();
        public Vector2 TileLocation;
        public GameLocation Location;
    }
    class Items: List<Item> {
        public Action Changed;
        public new Item this[int slot] {
            get=>base[slot];
            set {base[slot]=value;Changed?.Invoke();}
        }
    }
    class Farmer {
        public long UniqueMultiplayerID=-123;
        public string Name="a";
        public int FacingDirection, MaxItems=3, CurrentToolIndex=2;
        public bool IsLocalPlayer=true,CanMove=true,UsingTool,isEating;
        public float Stamina=100;
        public Item CursorSlotItem, TemporaryItem;
        public Point TilePoint=new(7,8);
        public GameLocation currentLocation;
        public Items Items=new(){null,null,new Tool{QualifiedItemId="(T)Axe"}};
        public int freeSpotsInInventory()=>Items.FindAll(i=>i==null).Count;
        public bool isMoving()=>false;
        public void GetItemReceiveBehavior(Item item,out bool needsInventorySpace,out bool showNotification) {
            needsInventorySpace=item.QualifiedItemId!="(O)73"; showNotification=false;
        }
    }
    enum CollisionMask {Objects=1,Buildings=2,Furniture=4,Characters=8,TerrainFeatures=16,LocationSpecific=32,Farmers=64}
    class GameLocation {
        public string NameOrUniqueName="Farm";
        public Dictionary<Vector2,Stock> Objects=new();
        public bool isTileOnMap(int x,int y)=>x>=0 && y>=0 && x<100 && y<100;
    }
    class Farm:GameLocation {
        public bool isTilePassable(Vector2 p)=>true;
        public bool IsTileOccupiedBy(Vector2 p,CollisionMask mask)=>false;
        public string doesTileHaveProperty(int x,int y,string key,string layer)=>null;
    }
    class Day {public int TotalDays;}
    static class Game1 {
        public static Farmer player;
        public static GameLocation currentLocation;
        public static Farm getFarm()=>currentLocation as Farm;
        public static object activeClickableMenu,currentMinigame,locationRequest;
        public static bool dialogueUp,eventUp,paused,HostPaused;
        public static bool IsFading()=>false;
        public static Day Date=new();
    }
}
namespace StardewValley.Objects {
    class Mutex {
        public Action Grant,Deny;
        public bool Locked,Held;
        public int Requests,Releases;
        public bool IsLocked()=>Locked;
        public bool IsLockHeld()=>Held;
        public void RequestLock(Action ok,Action fail) {
            Requests++;Grant=()=>{Locked=Held=true;ok();};Deny=fail;
        }
        public void ReleaseLock(){if (!Held) throw new Exception("foreign lock released");Locked=Held=false;Releases++;}
    }
    class Chest:Stock {
        public enum SpecialChestTypes { None,Other }
        public SpecialChestTypes SpecialChestType;
        public Ref<bool> playerChest=new(){Value=true},fridge=new(),giftbox=new();
        public string GlobalInventoryId;
        public Items Items=new();
        public Mutex mutex=new();
        public Mutex GetMutex()=>mutex;
        public int Capacity=4;
        public int GetActualCapacity()=>Capacity;
    }
}
namespace StardewBridge {
    record JobArgs(string owner,string map,int[] tile);
    record JobRequest(string op,JobArgs args,string seat="p2",string farmer="-123",int day=0);
    class JobLedger {
        public JobRequest Active;
        public bool Owns(JobRequest cmd)=>Active==cmd;
        public int NextSeq=1;
        public object ActiveReceipt,Receipts;
    }
    class JobInbox {
        public string Seat="p2",Farmer="-123";
        public long GrantUntil=>0;
        public int[] Plot=null;
        public JobLedger Ledger=new();
        public Dictionary<string,string> Grants=new();
    }
    public static class InventoryChecks {
        static SeatBinding binding;
        static JobLedger ledger;
        static Farmer me;
        static Farm farm,host;
        static Depot depot;
        static Chest box,remote;
        static InventoryMove move;
        static InventoryWork work;
        static string op;
        static long now;
        static int checks;
        static readonly Vector2 tile=new(7,7);
        static void Test(bool ok,string why) { if(!ok)throw new Exception(why+" / "+work?.Reason);checks++; }
        static Stock Sample(string id="(O)196",int n=5)=>new(){QualifiedItemId=id,Stack=n};
        static Chest Place(Farm map) {
            var chest=new Chest{Location=map,TileLocation=tile,QualifiedItemId="(BC)130"};
            map.Objects[tile]=chest;
            return chest;
        }
        static void Set(string action="take",bool merge=false) {
            op=action;now=Environment.TickCount64;
            Game1.activeClickableMenu=null;Game1.dialogueUp=false;Game1.Date.TotalDays=0;
            Game1.player=me=new Farmer();
            var world=new SeatBinding.World("save","session",10);
            var who=new SeatBinding.Player(-123,"a",true,true,true,1);
            binding=new SeatBinding(world,"p2",who,1);
            if(!binding.Check(world,new Dictionary<string,string>{{"p2","a"}},
                new[]{new SeatBinding.Player(10,"h",true,true,true,0),who},new(1,-123,"a",true,true,false,true)))
                throw new Exception("fixture identity");
            Context.IsMainPlayer=true;
            Game1.currentLocation=host=new Farm();
            remote=Place(host);
            depot=Depot.Select(7,7);
            string grant=JsonSerializer.SerializeToElement(depot.Read()).GetProperty("stamp").GetString();
            Context.IsMainPlayer=false;
            Game1.currentLocation=me.currentLocation=farm=new Farm();
            box=Place(farm);
            bool store=op=="depot_store";
            string id=store ? "(O)390" : "(O)196";
            var source=Sample(id);
            var dest=merge ? Sample(id,8) : null;
            me.Items[0]=store ? source : dest;
            if(!store || merge) {
                box.Items.Add(store ? dest : source);
                remote.Items.Add(Sample(id,box.Items[0].Stack));
            }
            move=new(Depot.Stamp(box),id,0,0,Depot.Stamp(source),5,2,0,dest?.Stack??0,
                dest==null?null:Depot.Stamp(dest),op=="take"?null:grant,
                op=="take" || remote.Items.Count==0 ? null:Depot.Stamp(remote.Items[0]));
        }
        static void Start() {
            var job=new JobRequest(op,new("p2","Farm",new[]{7,7}));
            ledger=new(){Active=job};
            work=new(binding,ledger,job,10,now+60000,move,()=>depot);
            work.Tick(11,now+1);work.Tick(12,now+2);
        }
        static void Grant() {
            box.mutex.Grant?.Invoke();
            work.Tick(13,now+3);work.ReleaseFrame();
        }
        static void Refused(string why) {
            Start();Grant();
            Test(work.Status!="completed" && work.Status!="running" && me.Items[0]==null &&
                box.Items[0].Stack==5 && !box.mutex.Held,why);
        }
        public static int Run() {
            Set();Start();work.Stop();Grant();
            Test(work.Status=="cancelled" && box.Items[0].Stack==5 && me.Items[0]==null &&
                box.mutex.Releases==1,"late lock after stop");
            Set();Start();work.Stop();Start();Grant();
            Test(work.Status=="blocked" && box.mutex.Requests==1 && box.mutex.Releases==1 &&
                me.Items[0]==null && box.Items[0].Stack==5,"pending callback is never overwritten");
            Set();Start();ledger.Active=null;Grant();
            Test(me.Items[0]==null && box.Items[0].Stack==5 && !box.mutex.Held,"revoked job");
            Set();Start();Game1.activeClickableMenu=new object();Grant();
            Test(me.Items[0]==null && box.Items[0].Stack==5 && !box.mutex.Held,"menu opened after request");
            Set();Start();box.Items[0]=Sample();Grant();
            Test(me.Items[0]==null && box.Items[0].Stack==5 && !box.mutex.Held,"equal replacement stack");
            Set();Start();box.Items[0]=Sample("(O)390");Grant();
            Test(me.Items[0]==null && box.Items[0].Stack==5,"same label, wrong ID");
            Set();Start();var different=Place(farm);different.Items.Add(Sample());Grant();
            Test(me.Items[0]==null && box.Items[0].Stack==5 && different.Items[0].Stack==5,"replaced local chest");
            Set();Start();me.TilePoint=new(8,10);Grant();
            Test(me.Items[0]==null && box.Items[0].Stack==5,"moved away");
            Set();Start();me.Items[0]=Sample();me.Items[1]=Sample();Grant();
            Test(me.Items[0].Stack==5 && box.Items[0].Stack==5,"bag filled while waiting");
            Set();box.mutex.Locked=true;Refused("locked");Test(box.mutex.Requests==0,"must not borrow a lock");
            Set();Start();box.mutex.Deny();
            Test(work.Status=="blocked" && box.mutex.Releases==0 && me.Items[0]==null,"lost lock race");
            Set();move=move with {quantity=0};Refused("zero quantity");
            Set();move=move with {quantity=-1};Refused("negative quantity");
            Set();move=move with {quantity=int.MaxValue};Refused("huge quantity");
            Set();move=move with {slot=-1};Refused("negative source slot");
            Set();move=move with {destSlot=4};Refused("destination beyond capacity");
            Set();move=move with {quality=1};Refused("quality mismatch");
            Set();move=move with {stamp=null};Refused("missing source stamp");
            Set();move=move with {destStamp=move.stamp};Refused("empty destination with forged stamp");
            Set();((Stock)box.Items[0]).questItem.Value=true;Refused("quest stock");
            Set();box.Items[0].isLostItem=true;Refused("lost item");
            Set();box.Items[0].SetFlagOnPickup="event";Refused("pickup effect");
            Set();box.Items[0].QualifiedItemId="(O)73";move=move with {id="(O)73"};Refused("special receive behavior");
            Set();box.fridge.Value=true;Refused("fridge excluded");
            Set();move=move with {chest="wrong"};Refused("wrong box stamp");
            Set();move=move with {depot="foreign"};Refused("single order cannot borrow depot grant");
            Set("depot_take");move=move with {depot=null};Refused("scheduled order requires host grant");
            Set("depot_take");Start();depot=null;Grant();
            Test(me.Items[0]==null && box.Items[0].Stack==5,"depot revoked under lock");
            Set("depot_take");Start();Place(host);Grant();
            Test(me.Items[0]==null && box.Items[0].Stack==5,"host chest replaced");
            Set("depot_take");Start();remote.Items[0]=Sample();Grant();
            Test(me.Items[0]==null && box.Items[0].Stack==5,"host equal stack replaced");
            Set("depot_take");remote.Items[0].Stack=3;Refused("host still syncing");
            Set("depot_take");remote.owner.Value++;Refused("different chest owner");
            Set("depot_take");me.Items[1]=Sample();Refused("keep last empty slot");
            Set("depot_take");move=move with {quantity=5};Refused("scheduled meal cap");
            Set("depot_take");move=move with {id="(O)390"};
            box.Items[0].QualifiedItemId=remote.Items[0].QualifiedItemId=move.id;Refused("scheduled take limited to salad");
            Set("depot_take",true);Start();me.Items[0]=Sample(n:8);Grant();
            Test(me.Items[0].Stack==8 && box.Items[0].Stack==5,"merge stack exchanged");
            Set("depot_take",true);me.Items[0].Stack=998;move=move with {destCount=998};Start();Grant();
            Test(me.Items[0].Stack==998 && box.Items[0].Stack==5,"merge overflow");
            Set("depot_store");box.Capacity=0;Start();Grant();
            Test(me.Items[0].Stack==5 && box.Items.Count==0,"full chest");
            Set("depot_store");me.Items[0].QualifiedItemId="(O)24";move=move with {id="(O)24"};Start();Grant();
            Test(me.Items[0].Stack==5 && box.Items.Count==0,"no scheduled deposit of other goods");
            Set();Start();Game1.Date.TotalDays++;Grant();
            Test(me.Items[0]==null && box.Items[0].Stack==5,"day changed");
            Set();Start();binding.Revoke();Grant();
            Test(me.Items[0]==null && box.Items[0].Stack==5,"seat revoked");
            Set();Start();work.Tick(13,now+60000);Grant();
            Test(me.Items[0]==null && box.Items[0].Stack==5 && !box.mutex.Held,"late grant after timeout");
            Set();now=10;Start();Grant();
            Test(work.Status=="completed" && me.Items[0].Stack==2,"elapsed deadline uses the supplied monotonic clock");
            Set();Start();Grant();
            Test(work.Status=="completed" && work.Outcome=="done" && me.Items[0].Stack==2 &&
                box.Items[0].Stack==3 && box.mutex.Releases==1,"partial take");
            var facts=JsonSerializer.SerializeToElement(work.Evidence);
            Test(facts.GetProperty("bagBefore").GetInt64()==0 && facts.GetProperty("bagAfter").GetInt64()==2 &&
                facts.GetProperty("chestBefore").GetInt64()==5 && facts.GetProperty("chestAfter").GetInt64()==3 &&
                facts.GetProperty("actorConfirmed").GetBoolean() &&
                facts.GetProperty("afterSample").GetInt64()>facts.GetProperty("beforeSample").GetInt64(),
                "verified opposite deltas");
            work.Tick(14,now+4);work.Stop();
            Test(work.Status=="completed" && box.mutex.Requests==1 && me.Items[0].Stack==2,"no replay");
            Set();box.Items[0].Quality=2;move=move with {quality=2,quantity=5};Start();Grant();
            Test(work.Status=="completed" && me.Items[0].Stack==5 && me.Items[0].Quality==2 &&
                box.Items[0]==null,"take exact quality");
            Set("depot_take",true);Start();Grant();
            Test(work.Status=="completed" && me.Items[0].Stack==10 && box.Items[0].Stack==3 &&
                Depot.Stamp(me.Items[0])==move.destStamp,"merge in toolbar");
            Set("depot_take");Start();Grant();
            Test(work.Status=="completed" && box.Items[0].Stack==3,"first seat received supplies");
            Context.IsMainPlayer=true;Game1.currentLocation=host;
            Test(JsonSerializer.SerializeToElement(depot.Read()).GetProperty("syncing").GetBoolean(),"pending host publication");
            Context.IsMainPlayer=false;Game1.currentLocation=farm;
            box=Place(farm);box.Items.Add(Sample());me.Items[0]=null;
            move=move with {chest=Depot.Stamp(box),stamp=Depot.Stamp(box.Items[0])};
            Refused("other local copy and host have not seen the prior withdrawal");
            box.Items[0].Stack=remote.Items[0].Stack=3;move=move with {count=3};Start();Grant();
            Test(work.Status=="completed" && box.Items[0].Stack==1,"new grant after synchronization");
            Set("depot_store");op="store";me.Items[0].Quality=2;
            move=move with {quantity=2,quality=2,depot=null,depotItem=null};Start();Grant();
            Test(work.Status=="completed" && me.Items[0].Stack==3 && box.Items[0].Quality==2 &&
                box.Items[0].Stack==2,"direct store keeps quality");
            Set("depot_store");move=move with {quantity=5};Start();Grant();
            Test(work.Status=="completed" && me.Items[0]==null && box.Items[0].Stack==5,"whole store");
            Set("depot_store",true);Start();Grant();
            Test(work.Status=="completed" && me.Items[0].Stack==3 && box.Items[0].Stack==10,"merge in chest");
            Set();me.Items.Changed=()=>box.Items[0].Stack++;Start();Grant();
            Test(work.Status=="unknown" && work.Outcome=="unknown" && !box.mutex.Held,"unbalanced result");
            Set();box.Items.Add(Sample("(O)390"));
            me.Items.Changed=()=>box.Items[1].Stack--;Start();Grant();
            Test(work.Status=="unknown" && !box.mutex.Held,"unrelated stock changed");
            Set();me.Items.Changed=()=>box.Items.Clear();Start();Grant();
            Test(work.Status=="unknown" && !box.mutex.Held,"postcondition became unreadable");
            Set();me.Items.Changed=()=>throw new InvalidOperationException("offline hook");Start();Grant();
            Test(work.Status=="unknown" && !box.mutex.Held &&
                JsonSerializer.SerializeToElement(work.Evidence).GetProperty("error").GetString()=="InvalidOperationException",
                "inventory event failure releases the lock and is not replayed");
            Set();var frame=new NativeFrame();
            frame.Capture(binding,new JobInbox(),0,0,35,40,"ready",InventoryWork.Nearby());
            var seat=JsonSerializer.SerializeToElement(frame.Publish(40,40)).GetProperty("seats").GetProperty("p2");
            var tool=seat.GetProperty("items")[0];
            Test(tool.GetProperty("slot").GetInt32()==2 && tool.GetProperty("type").GetString().EndsWith("Tool") &&
                tool.GetProperty("stamp").GetString()==Depot.Stamp(me.Items[2]) &&
                seat.GetProperty("emptySlots").GetArrayLength()==2 && seat.GetProperty("capacity").GetInt32()==3,
                "all slot types and empty slots");
            var near=seat.GetProperty("chests")[0];
            Test(near.GetProperty("stamp").GetString()==move.chest &&
                near.GetProperty("items")[0].GetProperty("stamp").GetString()==move.stamp,"local chest identity");
            return checks;
        }
    }
}
'@
$sources='IJobAction.cs','Depot.cs','InventoryWork.cs','SeatBinding.cs','NativeFrame.cs'
$references='System.Private.CoreLib','netstandard','mscorlib','System.Runtime','System.Collections','System.ObjectModel','System.Text.Json','System.Memory','System.Linq'
function Test-StockCompilation([string]$Root, [string]$Fixture, [IO.Stream]$Output) {
    $refs=foreach($name in $references){
        [Microsoft.CodeAnalysis.MetadataReference]::CreateFromFile((Join-Path $Root "$name.dll"))
    }
    $trees=foreach($name in $sources){
        $path=Join-Path $PSScriptRoot $name
        [Microsoft.CodeAnalysis.CSharp.CSharpSyntaxTree]::ParseText([IO.File]::ReadAllText($path),
            [Microsoft.CodeAnalysis.CSharp.CSharpParseOptions]::Default,$path)
    }
    if($Fixture){$trees+=[Microsoft.CodeAnalysis.CSharp.CSharpSyntaxTree]::ParseText($Fixture)}
    $opts=[Microsoft.CodeAnalysis.CSharp.CSharpCompilationOptions]::new([Microsoft.CodeAnalysis.OutputKind]::DynamicallyLinkedLibrary)
    $build=[Microsoft.CodeAnalysis.CSharp.CSharpCompilation]::Create('InventoryChecks',
        [Microsoft.CodeAnalysis.SyntaxTree[]]$trees,[Microsoft.CodeAnalysis.MetadataReference[]]$refs,$opts)
    $result=$build.Emit($Output)
    if(!$result.Success){throw (($result.Diagnostics | Where-Object Severity -eq 'Error') -join [Environment]::NewLine)}
}
$buffer=[IO.MemoryStream]::new()
Test-StockCompilation $PSHOME $cases $buffer
$type=[Reflection.Assembly]::Load($buffer.ToArray()).GetType('StardewBridge.InventoryChecks')
Write-Output "$($type::Run()) inventory checks passed in simulated frames."
$sources+='JobInbox.cs','JobLedger.cs'
$references+='System.Xml.ReaderWriter','System.Private.Xml','xTile','MonoGame.Framework','Stardew Valley','StardewValley.GameData','StardewModdingAPI','smapi-internal\SMAPI.Toolkit.CoreInterfaces'
Test-StockCompilation $Game '' ([IO.Stream]::Null)
Write-Output 'InventoryWork, NativeFrame and Depot compiled against installed game and SMAPI assemblies.'
