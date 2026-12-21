param([string]$Game = "${env:ProgramFiles(x86)}\Steam\steamapps\common\Stardew Valley")
$ErrorActionPreference='Stop'
# 只模拟柜台、商店、钱包及分屏输入。执行器本身和席位绑定使用产品源码。
$fixture=@'
using System;
using System.Collections.Generic;
using System.Text.Json;
using Microsoft.Xna.Framework;
using StardewModdingAPI;
using StardewValley;
using StardewValley.Locations;
using StardewValley.Menus;
using Stock=StardewValley.Object;
namespace Microsoft.Xna.Framework {
    readonly record struct Vector2(float X,float Y);
    readonly record struct Point(int X,int Y) {
        public static Point operator +(Point a,Point b)=>new(a.X+b.X,a.Y+b.Y);
        public Vector2 ToVector2()=>new(X,Y);
    }
    record Rectangle(Point Center) { public bool Contains(Point point)=>Center==point; }
}
namespace xTile.Dimensions { readonly record struct Location(int X,int Y); }
namespace StardewModdingAPI {
    static class Context {
        public static int ScreenId=1;
        public static bool IsWorldReady=true,IsMainPlayer,IsSplitScreen=true;
        public static bool IsPlayerFree=>Game1.activeClickableMenu==null;
    }
}
namespace StardewValley {
    interface ISalable {}
    class Item:ISalable {
        public string ItemId="472", Name="同名种子", DisplayName="同名种子";
        public string QualifiedItemId=>"(O)"+ItemId;
        public int Stack=1,Quality;
        public string Token=Guid.NewGuid().ToString("N");
    }
    class Object:Item {public bool Unsafe;}
    class ItemStockInformation {
        public int Price=20,Stock=6;
        public string TradeItem;
        public int? TradeItemCount;
        public List<string> ActionsOnPurchase;
    }
    class Team {
        public object Wallet=new();
        public object GetMoney(Farmer who)=>Wallet;
    }
    class Farmer {
        public int Money=400,MaxItems=3;
        public long UniqueMultiplayerID=-123;
        public Point TilePoint=new(2,4);
        public bool IsLocalPlayer=true,CanMove=true,UsingTool,isEating,useSeparateWallets;
        public bool isMoving()=>false;
        public Item CursorSlotItem,TemporaryItem;
        public List<Item> Items=new(){null,new Item{ItemId="390",Stack=8},null};
        public Team team=new();
        public GameLocation currentLocation;
        public int freeSpotsInInventory()=>Items.FindAll(i=>i==null).Count;
    }
    class Layer {
        public int LayerWidth=8,LayerHeight=8;
        public object[,] Tiles=new object[8,8];
    }
    class Map { public Layer Buildings=new(); public Layer GetLayer(string name)=>name=="Buildings"?Buildings:null; }
    class GameLocation {
        public string NameOrUniqueName="SeedShop",Action="Buy General";
        public Map map=new();
        public int Opens;
        public IClickableMenu Result;
        public bool isTilePassable(Vector2 p)=>p==new Vector2(2,4);
        public bool isTileOnMap(int x,int y)=>x>=0 && x<8 && y>=0 && y<8;
        public string doesTileHaveProperty(int x,int y,string key,string layer)=>
            layer=="Buildings" && key=="Action" && x==2 && y==3?Action:null;
        public bool checkAction(xTile.Dimensions.Location tile,object viewport,Farmer who) {
            if (tile!=new xTile.Dimensions.Location(2,3) || who!=Game1.player)
                throw new Exception("wrong target");
            Opens++;Game1.activeClickableMenu=Result;return Result!=null;
        }
        public static bool AreStoresClosedForFestival()=>false;
    }
    class Day {public int TotalDays;}
    class Keyboard {public int Held;public int GetPressedKeyCount()=>Held;}
    static class Game1 {
        public static Day Date=new();
        public static int timeOfDay=1010,dayOfMonth=1;
        public static Farmer player,MasterPlayer;
        public static GameLocation currentLocation;
        public static IClickableMenu activeClickableMenu;
        public static object viewport,currentMinigame,locationRequest,CurrentEvent;
        public static bool dialogueUp,eventUp,paused,HostPaused;
        public static Keyboard oldKBState=new();
        public static Keyboard GetKeyboardState()=>oldKBState;
        public static bool IsFading()=>false;
        public static GameLocation getLocationFromNameInLocationsList(string id,bool structure)=>currentLocation;
    }
}
namespace StardewValley.Locations { class SeedShop:GameLocation {} }
namespace StardewValley.Menus {
    class IClickableMenu {
        public object Child;
        public Action OnClose;
        public int Closed;
        public object GetChildMenu()=>Child;
        public object GetParentMenu()=>null;
        public bool readyToClose()=>Child==null;
        public void exitThisMenuNoSound(){Closed++;Game1.activeClickableMenu=null;OnClose?.Invoke();}
    }
    class Component {public Rectangle bounds; public bool visible=true;}
    class InventoryMenu {
        public List<Item> actualInventory=Game1.player.Items;
        public List<Component> inventory=new();
        public InventoryMenu() {
            for(int i=0;i<3;i++)inventory.Add(new(){bounds=new(new Point(10+i,20))});
        }
        public int getInventoryPositionOfClick(int x,int y)=>y==20?x-10:-1;
    }
    class ShopMenu:IClickableMenu {
        public string ShopId="SeedShop";
        public InventoryMenu inventory=new();
        public List<ISalable> forSale=new();
        public List<Component> forSaleButtons=new(){new(){bounds=new(new Point(100,20))}};
        public HashSet<ISalable> buyBackItems=new();
        public Dictionary<ISalable,ItemStockInformation> itemPriceAndStock=new();
        public ISalable heldItem;
        public int currency,safetyTimer,Orders,Places;
        public const int infiniteStock=int.MaxValue;
        public bool readOnly,Auto,Returned=true,SharedSync=true;
        public object onPurchase,canPurchaseCheck;
        public Action Mutate,OnPlace;
        public static int getPlayerCurrencyAmount(Farmer who,int currency)=>who.Money;
        public void Offer(Stock item,ItemStockInformation stock){forSale.Add(item);itemPriceAndStock.Add(item,stock);}
        private bool tryToPurchaseItem(ISalable item,ISalable held_item,int stockToBuy,int x,int y) {
            if(held_item!=null || heldItem!=null || Game1.activeClickableMenu!=this)throw new Exception("unexpected sale");
            Orders++;
            var stock=itemPriceAndStock[item];
            Game1.player.Money-=stockToBuy*stock.Price;
            if(!Game1.player.useSeparateWallets && SharedSync)Game1.MasterPlayer.Money=Game1.player.Money;
            if(stock.Stock!=infiniteStock)stock.Stock-=stockToBuy;
            var seeds=new Stock{ItemId=((Stock)item).ItemId,Stack=stockToBuy};
            if(Auto)Game1.player.Items[0]=seeds;
            else heldItem=seeds;
            Mutate?.Invoke();
            return Returned;
        }
        public void receiveLeftClick(int x,int y) {
            int slot=inventory.getInventoryPositionOfClick(x,y);
            if(heldItem is not Stock seed || slot<0 || Game1.player.Items[slot]!=null || Game1.activeClickableMenu!=this)
                throw new Exception("unsafe click");
            Places++;Game1.player.Items[slot]=seed;heldItem=null;OnPlace?.Invoke();
        }
    }
}
namespace StardewBridge {
    static class Depot { public static string Stamp(Item item)=>item.Token; }
    static class Budget { public static int Cap; public static int GoldLimit()=>Cap; }
    static class FarmRoutine { public static bool SeedStack(Stock item)=>
        item!=null && !item.Unsafe && item.ItemId is "472" or "475" && item.Stack>0 && item.Quality==0; }
    record JobArgs(string owner,string map,int[] tile);
    record JobRequest(string op,JobArgs args,string save,string routine,string grant,string seat,string farmer,int day);
    class JobLedger {public JobRequest Active;public bool Owns(JobRequest job)=>job==Active;}
    public static class PurchaseChecks {
        static int checks;
        static SeedShop map;
        static Farmer actor;
        static ShopMenu shop;
        static Stock seed;
        static ItemStockInformation stock;
        static SeedBudget budget;
        static SeedOrder order;
        static SeatBinding binding;
        static JobLedger ledger;
        static SeedPurchase work;
        static string seat;
        static void Test(bool ok,string why) {if (!ok)throw new Exception(why+" / "+work?.Reason);checks++;}
        static void Set(bool other=false,int money=400,int total=100) {
            Game1.currentLocation=map=new SeedShop();
            map.map.Buildings.Tiles[2,3]=new object();
            Game1.player=actor=new Farmer{currentLocation=map,Money=money,UniqueMultiplayerID=other?-222:-123};
            Game1.MasterPlayer=new Farmer{UniqueMultiplayerID=10,Money=money};
            Game1.activeClickableMenu=null;Game1.timeOfDay=1010;Game1.Date.TotalDays=0;
            Game1.oldKBState.Held=0;
            Context.ScreenId=other?2:1;seat=other?"p3":"p2";
            var world=new SeatBinding.World("save","session",10);
            var local=new SeatBinding.Player(actor.UniqueMultiplayerID,seat,true,true,true,Context.ScreenId);
            binding=new SeatBinding(world,seat,local,Context.ScreenId);
            if(!binding.Check(world,new Dictionary<string,string>{{seat,seat}},
                new[]{new SeatBinding.Player(10,"h",true,true,true,0),local},
                new(Context.ScreenId,local.Id,seat,true,true,false,true)))throw new Exception("binding");
            map.Result=shop=new ShopMenu();
            shop.Offer(seed=new Stock(),stock=new ItemStockInformation());
            Budget.Cap=100;budget=new("save","routine",total);
            order=new("472",2,20,6,money,total,false);
        }
        static void Start(string op="buy",string grant="grant") {
            var job=new JobRequest(op,new(seat,"SeedShop",new[]{2,3}),"save","routine",grant,seat,
                actor.UniqueMultiplayerID.ToString(),Game1.Date.TotalDays);
            ledger=new(){Active=job};
            work=new(binding,ledger,job,10,10000,op=="buy"?order:null,op=="buy"?budget:null);
        }
        static void Tick(long step){work.Tick(step,step);work.ReleaseFrame();}
        static void Finish(){for(int i=13;i<=18;i++)Tick(i);}
        static void RunOrder(string grant="grant"){Start(grant:grant);Tick(11);Tick(12);Finish();}
        static void NoOrder(string why) {
            RunOrder();
            Test(work.Status!="completed" && work.Status!="running" && shop.Orders==0 && shop.Places==0,why);
        }
        static JsonElement Facts()=>JsonSerializer.SerializeToElement(work.Evidence);
        static void Changed(Action change,string why) {
            Set();Start();Tick(11);Tick(12);
            Test(shop.Orders==0 && Game1.activeClickableMenu==shop,"must observe before purchase");
            change();Finish();
            Test(shop.Orders==0 && shop.Places==0 && work.Status!="completed",why);
        }
        static void Unclear(Action change,string why) {
            Set();shop.Mutate=change;RunOrder();
            Test(work.Status=="unknown" && shop.Orders==1 && budget.Blocked,why);
            var frozen=budget;
            Set(true,360,60);budget=frozen;RunOrder("other");
            Test(shop.Orders==0,"unknown freezes team "+why);
        }
        public static int Run() {
            Set();Game1.activeClickableMenu=shop;NoOrder("existing menu");
            Test(shop.Closed==0 && map.Opens==0,"leave current menu alone");
            Set();var dialogue=new IClickableMenu();map.Result=dialogue;NoOrder("dialogue instead of menu");
            Test(dialogue.Closed==0 && Game1.activeClickableMenu==dialogue,"never confirm dialogue");
            Set();shop.ShopId="JojaMart";NoOrder("wrong shop");
            Test(shop.Closed==0,"no close of unrecognized shop");
            Set();map.Action="Buy Joja";NoOrder("wrong counter");Test(map.Opens==0,"counter untouched");
            Set();actor.TilePoint=new(4,4);NoOrder("out of reach");
            Set();Budget.Cap=39;NoOrder("low seat cap");
            Set(total:39);NoOrder("low round budget");
            Set(money:39);NoOrder("low balance");
            Set();stock.Stock=1;NoOrder("limited stock");
            Set();stock.Price=21;NoOrder("changed price");
            Set();stock.Stock=0;NoOrder("sold out");
            Set();stock.TradeItem="390";NoOrder("barter");
            Set();stock.ActionsOnPurchase=new(){"event"};NoOrder("side effects");
            Set();shop.currency=1;NoOrder("different currency");
            Set();shop.buyBackItems.Add(seed);NoOrder("buyback");
            Set();shop.Offer(new Stock(),new());NoOrder("duplicate ID");
            Set();seed.ItemId="475";NoOrder("same name different ID");
            Set();seed.Unsafe=true;NoOrder("unsafe seed");
            Set();actor.Items[0]=new Stock();NoOrder("already has stock");
            Set();actor.Items[0]=actor.Items[2]=new Item{ItemId="390"};NoOrder("full bag");
            Set();order=order with{quantity=0};NoOrder("zero quantity");
            Set();order=order with{quantity=9};NoOrder("quantity cap");
            Set();order=order with{price=int.MaxValue};NoOrder("overflow");
            Set();order=order with{remaining=101};NoOrder("forged remaining");
            Set();Game1.timeOfDay=1400;NoOrder("after buying window");
            Set();budget=new("other","routine",100);NoOrder("wrong save");
            Set();budget=new("save","prior",100);NoOrder("expired round");
            Set();budget.Revoke();NoOrder("revoked budget");
            Set();actor.team.Wallet=null;NoOrder("unavailable wallet identity");
            Set();order=order with {quantity=3};stock.Stock=2;NoOrder("not enough for exact quantity");
            Set();stock.Stock=8;NoOrder("quote stock increased");
            Set();shop.readOnly=true;NoOrder("read only menu");
            Set();shop.canPurchaseCheck=new object();NoOrder("custom purchase conditions");
            Set();shop.onPurchase=new object();NoOrder("custom callback");
            Set();shop.inventory.actualInventory=new Farmer().Items;NoOrder("other player's bag");
            Changed(()=>stock.Price++,"quote changed after sampling");
            Changed(()=>budget.Revoke(),"budget revoked after sampling");
            Changed(()=>shop.itemPriceAndStock[seed]=new ItemStockInformation(),"identical quote replacement");
            Changed(()=>stock.Stock=1,"stock changed");
            Changed(()=>Budget.Cap=10,"seat cap changed");
            Changed(()=>actor.Money--,"wallet changed");
            Changed(()=>actor.useSeparateWallets=true,"wallet mode changed");
            Changed(()=>actor.team.Wallet=new object(),"wallet object changed");
            Changed(()=>actor.Items[1]=new Item{ItemId="390",Stack=8},"same stack exchanged");
            Changed(()=>actor.Items[0]=new Item(),"slot occupied");
            Changed(()=>Game1.player=new Farmer(),"actor changed");
            Changed(()=>Game1.Date.TotalDays++,"day changed");
            Changed(()=>ledger.Active=null,"job revoked");
            Changed(()=>binding.Revoke(),"seat revoked");
            Changed(()=>work.Stop(),"cancelled before spending");
            var other=new ShopMenu();
            Changed(()=>Game1.activeClickableMenu=other,"menu replaced");
            Test(other.Closed==0 && other.Orders==0,"foreign menu untouched");
            Changed(()=>shop.Child=new object(),"child prompt");
            Test(shop.Closed==0,"leave child prompt alone");
            Changed(()=>shop.heldItem=new Item(),"cursor occupied");
            Test(shop.Closed==0,"do not drop held item");
            Changed(()=>Game1.oldKBState.Held=1,"manual input");
            Changed(()=>map.Action="warp","counter replaced");
            Unclear(()=>shop.heldItem=null,"money spent but no seeds");
            Unclear(()=>actor.Money++,"incorrect deduction");
            Unclear(()=>((Item)shop.heldItem).Stack=1,"wrong quantity");
            Unclear(()=>((Item)shop.heldItem).ItemId="475","wrong seeds");
            Unclear(()=>actor.Items[1].Stack--,"unrelated stock moved");
            Unclear(()=>stock.Stock++,"incorrect stock decrement");
            Unclear(()=>shop.itemPriceAndStock[seed]=new ItemStockInformation(),"stock record replaced while buying");
            Unclear(()=>shop.OnClose=()=>actor.Money--,"money changed in close callback");
            Unclear(()=>shop.OnClose=()=>actor.Items[0]=null,"item disappeared while closing");
            Unclear(()=>shop.OnClose=()=>throw new InvalidOperationException("close"),"closing threw");
            Unclear(()=>shop.OnPlace=()=>actor.Items[0]=new Stock{Stack=2},"equal stack replaced on delivery");
            Unclear(()=>Game1.activeClickableMenu=new IClickableMenu(),"menu replaced during charge");
            Unclear(()=>throw new InvalidOperationException("ambiguous"),"purchase callback failure");
            Set();shop.Mutate=()=>ledger.Active=null;RunOrder();
            Test(work.Status=="unknown" && budget.Blocked && shop.Places==0 && shop.Closed==0,"stop after debit");
            Set();shop.safetyTimer=5;Start();Tick(11);Tick(12);Finish();
            Test(work.Status=="running" && shop.Orders==0,"wait for own safety timer");
            work.Tick(20,10000);Test(work.Status=="interrupted" && shop.Orders==0,"timer expires safely");
            Set();var read=JsonSerializer.SerializeToElement(SeedPurchase.Read());
            Test(read.GetProperty("counters")[0].GetProperty("stand")[1].GetInt32()==4 &&
                read.GetProperty("offers").ValueKind==JsonValueKind.Null && map.Opens==0 &&
                actor.Money==400 && shop.Orders==0,"passive counter read");
            Start("seed_quote");Tick(11);Tick(12);Finish();
            Test(work.Status=="completed" && Facts().GetProperty("offers")[0].GetProperty("price").GetInt32()==20 &&
                shop.Orders==0 && actor.Money==400 && shop.Closed==1 && map.Opens==1,"controlled quote only");
            Set();shop.Returned=false;RunOrder();
            Test(work.Status=="completed" && work.Outcome=="done" && shop.Orders==1 && shop.Places==1 &&
                actor.Money==360 && actor.Items[0].Stack==2 && stock.Stock==4 && shop.Closed==1 &&
                budget.Remaining==60 && !budget.Blocked,"single precise purchase verified by world delta");
            var facts=Facts();
            Test(facts.GetProperty("moneyBefore").GetInt32()==400 && facts.GetProperty("moneyAfter").GetInt32()==360 &&
                facts.GetProperty("bagBefore").GetInt32()==0 && facts.GetProperty("bagAfter").GetInt32()==2 &&
                facts.GetProperty("actorConfirmed").GetBoolean() &&
                facts.GetProperty("afterSample").GetInt64()>facts.GetProperty("beforeSample").GetInt64(),"receipt");
            Tick(24);work.Stop();Test(shop.Orders==1 && budget.Remaining==60,"no replay");
            var shared=budget;
            Set(true,360,60);budget=shared;NoOrder("reused grant on second seat");
            Set(true,360,60);budget=shared;Game1.Date.TotalDays=1;RunOrder("fresh");
            Test(work.Status=="completed" && budget.Remaining==20,"cross-day team budget");
            Set(true,320,20);budget=shared;RunOrder("too much");
            Test(shop.Orders==0 && shared.Remaining==20,"round cap persists");
            Set();shop.Auto=true;shop.SharedSync=false;RunOrder();
            Test(work.Status=="completed" && shop.Places==0,"direct receive");
            shared=budget;
            Set(true,400,60);budget=shared;RunOrder("stale");
            Test(shop.Orders==0,"both shared wallet copies stale");
            Set(true,360,60);budget=shared;RunOrder("synced");
            Test(shop.Orders==1 && budget.Remaining==20,"wallet synced");
            Set();actor.useSeparateWallets=true;Game1.MasterPlayer.Money=3;order=order with {separate=true};
            RunOrder();Test(work.Status=="completed" && Game1.MasterPlayer.Money==3,"individual wallet");
            Set();stock.Stock=ShopMenu.infiniteStock;order=order with{stock=stock.Stock};RunOrder();
            Test(work.Status=="completed" && stock.Stock==ShopMenu.infiniteStock,"infinite supply");
            return checks;
        }
    }
}
'@
$sources='IJobAction.cs','SeatBinding.cs','SeedPurchase.cs'
$references='System.Private.CoreLib','netstandard','mscorlib','System.Runtime','System.Collections','System.ObjectModel','System.Text.Json','System.Memory','System.Linq'
function Test-PurchaseCompilation([string]$Root,[string]$Cases,[IO.Stream]$Output) {
    $refs=foreach($name in $references){
        [Microsoft.CodeAnalysis.MetadataReference]::CreateFromFile((Join-Path $Root "$name.dll"))
    }
    $trees=foreach($name in $sources){
        $file=Join-Path $PSScriptRoot $name
        [Microsoft.CodeAnalysis.CSharp.CSharpSyntaxTree]::ParseText([IO.File]::ReadAllText($file),
            [Microsoft.CodeAnalysis.CSharp.CSharpParseOptions]::Default,$file)
    }
    if($Cases){$trees+=[Microsoft.CodeAnalysis.CSharp.CSharpSyntaxTree]::ParseText($Cases)}
    $opts=[Microsoft.CodeAnalysis.CSharp.CSharpCompilationOptions]::new([Microsoft.CodeAnalysis.OutputKind]::DynamicallyLinkedLibrary)
    $build=[Microsoft.CodeAnalysis.CSharp.CSharpCompilation]::Create('PurchaseChecks',
        [Microsoft.CodeAnalysis.SyntaxTree[]]$trees,[Microsoft.CodeAnalysis.MetadataReference[]]$refs,$opts)
    $result=$build.Emit($Output)
    if(!$result.Success){throw (($result.Diagnostics | Where-Object Severity -eq 'Error') -join [Environment]::NewLine)}
}
$buffer=[IO.MemoryStream]::new()
Test-PurchaseCompilation $PSHOME $fixture $buffer
$checks=[Reflection.Assembly]::Load($buffer.ToArray()).GetType('StardewBridge.PurchaseChecks')
Write-Output "$($checks::Run()) seed purchase checks passed in simulated screens."
$sources+='JobLedger.cs','Seats.cs','Budget.cs','FarmRoutine.cs','CommunityNeeds.cs','Depot.cs'
$references+='System.Xml.ReaderWriter','System.Private.Xml','xTile','MonoGame.Framework','Stardew Valley','StardewValley.GameData','StardewModdingAPI','smapi-internal\SMAPI.Toolkit.CoreInterfaces'
Test-PurchaseCompilation $Game '' ([IO.Stream]::Null)
foreach($name in 'MonoGame.Framework','StardewValley.GameData','xTile','Stardew Valley','StardewModdingAPI'){
    [void][Reflection.Assembly]::LoadFrom((Join-Path $Game "$name.dll"))
}
$signature=[type[]]@([StardewValley.ISalable],[StardewValley.ISalable],[int],[int],[int])
$method=[StardewValley.Menus.ShopMenu].GetMethod('tryToPurchaseItem',[Reflection.BindingFlags]'Instance,NonPublic',$null,$signature,$null)
if(!$method -or $method.ReturnType -ne [bool] -or ($method.GetParameters().Name -join ',') -ne 'item,held_item,stockToBuy,x,y'){
    throw 'Installed shop does not expose the expected exact-quantity purchase method.'
}
Write-Output 'SeedPurchase compiled with installed game and SMAPI. Exact-quantity shop signature verified.'
