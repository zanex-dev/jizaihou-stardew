param([string]$Game = "${env:ProgramFiles(x86)}\Steam\steamapps\common\Stardew Valley", [string]$NativeCases)
$ErrorActionPreference = 'Stop'
$refs = foreach ($name in 'System.Private.CoreLib','netstandard','mscorlib','System.Runtime','System.Collections','System.Text.Json','System.Memory','System.Xml.ReaderWriter','System.Private.Xml','MonoGame.Framework','Stardew Valley','StardewValley.GameData','StardewModdingAPI','smapi-internal\SMAPI.Toolkit.CoreInterfaces','xTile') {
    [Microsoft.CodeAnalysis.MetadataReference]::CreateFromFile((Join-Path $Game "$name.dll"))
}
$options = [Microsoft.CodeAnalysis.CSharp.CSharpCompilationOptions]::new([Microsoft.CodeAnalysis.OutputKind]::DynamicallyLinkedLibrary)
$refs += [Microsoft.CodeAnalysis.MetadataReference]::CreateFromFile((Join-Path $Game 'System.ObjectModel.dll'))
$src = foreach($name in 'Festivals.cs','FestivalDays.cs','FestivalEvents.cs','FestivalTrade.cs','FestivalCavern.cs','FestivalSurvival.cs','FestivalTeam.cs','FestivalEntrance.cs','Depot.cs','Excursion.cs','Booths.cs','Budget.cs','Seats.cs','Admission.cs','Casino.cs') {
    $path = Join-Path $PSScriptRoot $name
    [Microsoft.CodeAnalysis.CSharp.CSharpSyntaxTree]::ParseText([IO.File]::ReadAllText($path), [Microsoft.CodeAnalysis.CSharp.CSharpParseOptions]::Default, $path)
}
$build = [Microsoft.CodeAnalysis.CSharp.CSharpCompilation]::Create('FestivalsCheck',[Microsoft.CodeAnalysis.SyntaxTree[]]$src,[Microsoft.CodeAnalysis.MetadataReference[]]$refs,$options)
$result = $build.Emit([IO.Stream]::Null)
$result.Diagnostics | Where-Object Severity -ne 'Hidden' | ForEach-Object { $_.ToString() }
if (!$result.Success) { throw 'Festivals compilation failed' }
Write-Output 'Festivals and Booths compiled against installed game and SMAPI.'

# 只模拟节庆的菜单、锁和临时鱼竿。断言操作只发出玩家输入，不自行给分、回赠物品或答复邀请。
$fixture = @'
using System;
using System.Collections.Generic;
using System.Text.Json;
using Microsoft.Xna.Framework;
using Microsoft.Xna.Framework.Input;
using StardewValley;
using StardewValley.Locations;
using StardewValley.Menus;
using StardewValley.Objects;
using StardewValley.SpecialOrders;
using StardewValley.Tools;

namespace StardewModdingAPI { public static class Context { public static bool IsWorldReady = true, IsMainPlayer=true, IsPlayerFree=true; } }
namespace xTile.Dimensions { public record Location(int X,int Y); }
namespace StardewValley.Constants {
    public static class StatKeys { public static string SquidFestScore(int day,int year)=>$"SquidFestScore_{day}_{year}"; }
}
namespace StardewValley.BellsAndWhistles {
    public static class SpriteText { public static int getHeightOfString(string text,int width)=>20; }
}
namespace StardewValley
{
    [Flags] public enum CollisionMask { Buildings=1, Characters=2, Farmers=4, Furniture=16, Objects=32,
        TerrainFeatures=64, LocationSpecific=128, All=255 }
    public class Ref<T> { public T Value; }
    public class Stats : Dictionary<string,uint> { public uint Get(string k)=>this.GetValueOrDefault(k); }
    public record Response(string responseKey,string responseText);
    public class Bag : List<Item> {
        public int CountId(string id) {
            int count=0;
            foreach (var i in this) if (i!=null && (i.QualifiedItemId==id || i.QualifiedItemId=="(O)"+id)) count+=i.Stack;
            return count;
        }
    }
    public enum ProposalType { Gift, Dance }
    public enum ProposalResponse { None, Accepted, Rejected }
    public class Proposal
    {
        public Ref<Farmer> sender = new(), receiver = new();
        public Ref<ProposalType> proposalType = new();
        public Ref<ProposalResponse> response = new();
        public Ref<bool> canceled = new();
    }
    public class Team
    {
        public Proposal In, Out;
        public bool NoFood;
        public bool SpecialOrderRuleActive(string id)=>NoFood && id=="SC_NO_FOOD";
        public Proposal GetIncomingProposal()=>In;
        public Proposal GetOutgoingProposal()=>Out;
        public List<Item> grangeDisplay = new(new Item[9]);
        public Mutex grangeMutex = new();
        public Ref<int> highestCalicoEggRatingToday=new(), calicoEggSkullCavernRating=new();
        public HashSet<string> acceptedSpecialOrderTypes=new();
        public List<SpecialOrder> specialOrders=new();
        public SpecialOrder[] available={new(),new()};
        public SpecialOrder GetAvailableSpecialOrder(int i,string type)=>available[i];
    }
    public class Mutex
    {
        public bool Held, Locked;
        public bool IsLockHeld()=>Held;
        public bool IsLocked()=>Locked || Held;
    }
    public class Farmer
    {
        public long UniqueMultiplayerID;
        public bool hasSkullKey,hasUnlockedSkullDoor;
        public string Name;
        public Team team = new();
        public Point TilePoint, StandingPixel;
        public int FacingDirection, festivalScore, Asks, Casts;
        public float Stamina = 200;
        public int health=100,maxHealth=100;
        public Vector2 lastClick;
        public void faceDirection(int dir)=>FacingDirection=dir;
        public bool IsLocalPlayer = true, CanMove = true, UsingTool, Moving, Online = true;
        public Ref<bool> hidden = new();
        public Ref<Farmer> dancePartner = new();
        public Bag Items = new();
        public int Money, Space=2;
        public Stats stats=new();
        public HashSet<string> mailReceived=new();
        public Ref<Date> lastGotPrizeFromGil=new(), lastDesertFestivalFishingQuest=new();
        public int freeSpotsInInventory()=>Space;
        public int MaxItems => Items.Count;
        public GameLocation currentLocation = Game1.currentLocation;
        public Item TemporaryItem, CurrentTool, mostRecentlyGrabbedItem;
        private int slot;
        public int CurrentToolIndex {get=>slot;set{slot=value;CurrentTool=Items[value] is Object?null:Items[value];}}
        public Item CurrentItem=>slot<Items.Count?Items[slot]:null;
        public Object ActiveObject=>CurrentItem as Object;
        public bool isEating, Nausea, canOnlyWalk;
        public bool hasBuff(string key)=>key=="25" && Nausea;
        public void showCarrying()=>mostRecentlyGrabbedItem=ActiveObject;
        public int Meals;
        public void eatHeldObject(){if(ActiveObject!=null && ActiveObject==mostRecentlyGrabbedItem){Meals++;isEating=true;}}
        public bool IsSitting()=>false;
        public bool isRidingHorse()=>false;
        public bool isMoving()=>Moving;
        public bool isActive()=>Online;
        public bool checkAction(Farmer me, GameLocation map)
        {
            Asks++;
            Game1.activeClickableMenu = new DialogueBox { isQuestion = true };
            return true;
        }
        public Point GetToolLocation()=>CurrentTool is Pickaxe ? new Point((int)lastClick.X,(int)lastClick.Y) : StandingPixel;
        public Rectangle GetBoundingBox()=>new(StandingPixel.X-24,StandingPixel.Y-16,48,32);
        public void BeginUsingTool(){Casts++;UsingTool=true;}
    }
    public class GameLocation
    {
        public List<(int X,int Y,string TargetName)> warps=new();
        public string NameOrUniqueName="Mine";
        public Dictionary<(int,int),StardewValley.Object> Boxes=new();
        public StardewValley.Object getObjectAtTile(int x,int y,bool ignore=false)=>Boxes.GetValueOrDefault((x,y));
        public List<NPC> characters=new();
        public string lastQuestionKey;
        public Action afterQuestion;
        public int Opens, LastTile;
        public HashSet<Point> obstacles=new();
        public bool isCollidingPosition(Rectangle r,int viewport,bool farmer,int damage,bool glider,Farmer who,
            bool pathfinding,bool projectile,bool ignore,bool skipCollisionEffects)=>
            !skipCollisionEffects || obstacles.Contains(new(r.Center.X/64,r.Center.Y/64)) ||
            Boxes.ContainsKey((r.Center.X/64,r.Center.Y/64));
        public Dictionary<(int,int),string> Tiles=new();
        public Dictionary<(int,int),int> Indices=new();
        public string doesTileHaveProperty(int x,int y,string key,string layer,bool ignore=false)=>Tiles.GetValueOrDefault((x,y));
        public Func<bool> Interact;
        public bool performAction(string s,Farmer f,xTile.Dimensions.Location t){Opens++;return Interact?.Invoke()??true;}
        public bool checkAction(xTile.Dimensions.Location t,int v,Farmer f){Opens++;LastTile=getTileIndexAt(t.X,t.Y,"Buildings","mine");return Interact?.Invoke()??true;}
        public List<Farmer> farmers = new();
        public bool Fishable = true;
        public bool canFishHere()=>Fishable;
        public bool isTileOnMap(int x, int y)=>x>=0 && y>=0 && x<128 && y<128;
        public bool isTileFishable(int x, int y)=>x==10 && y==12;
        public int getTileIndexAt(int x, int y, string layer,string sheet)=>Indices.GetValueOrDefault((x,y),x==9 && y==10 ? 350 : -1);
    }
    public class Farm:GameLocation {
        public Dictionary<Vector2,StardewValley.Object> Objects=new();
        public HashSet<Vector2> players=new(),blocked=new();
        public bool isTilePassable(Vector2 tile)=>!blocked.Contains(tile);
        public bool IsTileOccupiedBy(Vector2 tile,CollisionMask mask)=>mask==CollisionMask.Farmers ? players.Contains(tile) : Objects.ContainsKey(tile);
    }
    public class NPC { public string Name; public string displayName=>Name; public Point TilePoint; }
    public record Prop(int X,int Y) {
        public bool isColliding(Rectangle area)=>area.Intersects(new Rectangle(X*64,Y*64,64,64));
    }
    public class Event
    {
        public List<Prop> festivalProps=new();
        public bool AwardEgg=true;
        private readonly HashSet<long> festivalWinners=new();
        public void Award(params long[] ids){festivalWinners.Clear();festivalWinners.UnionWith(ids);}
        public bool specialEventVariable2;
        public bool doingSecretSanta;
        public NPC mySecretSanta;
        public NPC secretSantaRecipient,Actor;
        public NPC getActorByName(string name,bool optional=false)=>Actor?.Name==name?Actor:null;
        public void clickToAddItemToLuauSoup(Item i,Farmer f){specialEventVariable2=true;}
        public void chooseSecretSantaGift(Item i,Farmer f){secretSantaRecipient=null;}
        public string id, playerControlSequenceID;
        public bool isFestival = true, playerControlSequence = true, grangeJudged, Permit = true;
        public int grangeScore = -1000, festivalTimer, Opens, Leaves;
        public void fadeClearAndviewportUnfreeze(){}
        public void buyStarTokens(int amount,int price,Farmer who){
            if(amount<=0 || who.Money<amount*price)return;
            who.Money-=amount*price;who.festivalScore+=amount;
            Game1.activeClickableMenu=null;
        }
        public bool isSpecificFestival(string name)=>isFestival && name==id;
        public bool checkAction(xTile.Dimensions.Location t, int v, Farmer me) {
            Opens++;
            if (AwardEgg && playerControlSequenceID=="eggHunt" && festivalProps.Remove(new(t.X,t.Y))) me.festivalScore++;
            return true;
        }
        public bool TryStartEndFestivalDialogue(Farmer me) {Leaves++;return true;}
        public bool canPlayerUseTool()=>Permit;
    }
    public class Item
    {
        public bool isLostItem;
        public string SetFlagOnPickup;
        public string QualifiedItemId = "(O)24";
        public string Name=>QualifiedItemId;
        public string DisplayName => QualifiedItemId;
        public Ref<int> uses=new();
        public Item GetParsedData()=>this;
        public int Stack = 1, Quality;
        public bool IsRecipe;
        public bool canBeTrashed()=>!IsRecipe;
        public bool canStackWith(Item other)=>QualifiedItemId==other.QualifiedItemId && Quality==other.Quality;
        public int maximumStackSize()=>999;
    }
    public class Object:Item {
        public class Data {public bool Modified; public bool Any()=>Modified;}
        public Data modData=new();
        public bool specialItem;
        public Ref<string> questId=new(),orderData=new();
        public Ref<Item> heldObject=new();
        public Ref<int?> preserve=new();
        public GameLocation Location;
        public Vector2 TileLocation;
        public bool Stone;
        public int Edibility=30;
        public Ref<bool> questItem=new();
        public int healthRecoveredOnConsumption()=>Edibility;
        public bool IsBreakableStone()=>Stone;
    }
    public class LocationRequest {public string Name;}
    public static class Game1
    {
        public static Farmer MasterPlayer=>player;
        public static Farm farm;
        public static Farm getFarm()=>farm;
        public static BusStop bus=new();
        public static GameLocation getLocationFromName(string name)=>name=="BusStop" ? bus : null;
        public class World {public Ref<bool> canDriveYourselfToday=new();}
        public static Ref<World> netWorldState=new(){Value=new()};
        public delegate void afterFadeFunction();
        public static afterFadeFunction afterDialogues;
        public static LocationRequest locationRequest;
        public static bool IsChatting;
        public static object textEntry;
        public static IEnumerable<Farmer> getOnlineFarmers()=>currentLocation.farmers;
        public static int year=1,dayOfMonth=20;
        public static int timeOfDay=1100;
        public static Date Date=>new(year,dayOfMonth);
        public static bool eventUp;
        public static Farmer player;
        public static Event CurrentEvent;
        public static GameLocation currentLocation = new();
        public static object activeClickableMenu, currentMinigame;
        public static bool dialogueUp, IsMultiplayer = true;
        public static KeyboardState oldKBState;
        public static KeyboardState GetKeyboardState()=>oldKBState;
        public static int viewport;
        public static bool Fade;
        public static bool IsFading()=>Fade;
        public static void showGlobalMessage(string text){}
        public static void drawObjectDialogue(string text){
            dialogueUp=true;
            player.CanMove=false;
            activeClickableMenu=new DialogueBox{text=text,Click=()=>{
                dialogueUp=false;activeClickableMenu=null;player.CanMove=true;
            }};
        }
    }
    public record Date(int Year,int Day);
    public static class Utility {
        public static int Placed;
        public static (int,int) Target;
        public static bool playerCanPlaceItemHere(GameLocation map,Item item,int x,int y,Farmer a,bool show)=>map.Indices.Count==0;
        public static bool tryToPlaceItem(GameLocation map,Object item,int x,int y){
            if(item?.QualifiedItemId!="(BC)71" || Game1.player.ActiveObject!=item)return false;
            Target=(x/64,y/64);Placed++;return true;
        }
        public static string Day;
        public static bool IsPassiveFestivalOpen(string id)=>id==Day;
        public static bool highlightLuauSoupItems(Item i)=>i!=null && !i.IsRecipe;
        public static bool highlightSantaObjects(Item i)=>i!=null && !i.IsRecipe;
        public static bool highlightSmallObjects(Item i)=>i!=null && i.QualifiedItemId.StartsWith("(O)");
    }
}
namespace StardewValley.Objects {
    public class Chest:StardewValley.Object {
        public enum SpecialChestTypes {None,JunimoChest}
        public SpecialChestTypes SpecialChestType;
        public string GlobalInventoryId;
        public Ref<bool> giftbox=new(),fridge=new();
        public Mutex mutex=new();
        public Mutex GetMutex()=>mutex;
        public int GetActualCapacity()=>36;
        public Ref<bool> playerChest=new();
        public Ref<int> frameCounter=new(){Value=-1};
        public List<Item> Items=new();
    }
}
namespace StardewValley.Locations
{
    public class BusStop:GameLocation {public int TicketPrice=500;}
    public class Desert:GameLocation {}
    public class MineShaft:GameLocation {
        public const int desertArea=121;
        public Vector2 tileBeneathLadder;
        public bool isTileOnClearAndSolidGround(Vector2 tile)=>!Indices.ContainsKey(((int)tile.X,(int)tile.Y));
        public bool IsTileOccupiedBy(Vector2 tile,CollisionMask mask)=>Boxes.ContainsKey(((int)tile.X,(int)tile.Y));
        public static string GetLevelName(int level,int? layout=null)=>"UndergroundMine"+level;
        public int mineLevel=121, EnemyCount;
        public Ref<Point> calicoStatueSpot=new(),recentlyActivatedCalicoStatue=new();
        public int getMineArea(int level=-1)=>mineLevel<121?0:121;
    }
    public class Forest:GameLocation {}
    public class Beach:GameLocation {}
    public class BeachNightMarket:Beach {}
    public class Submarine:GameLocation { public Ref<bool> submerged=new(),ascending=new(); }
    public class MermaidHouse:GameLocation {
        private float oldStopWatchTime;
        public void EndShow()=>oldStopWatchTime=68000;
    }
    public class DesertFestival:GameLocation {
        public Ref<int> currentRaceState=new(),lastRaceWinner=new();
        public Dictionary<long,int> raceGuesses=new(),nextRaceGuesses=new();
        public Dictionary<long,int> rewardsToCollect=new();
        public Dictionary<long,bool> specialRewardsCollected=new();
        public void CollectRacePrizes(){}
        public bool Open=true;
        public bool CanMakeAnotherRaceGuess()=>Open;
        public Response[] GetRacerResponses()=>new[]{new Response("4","A"),new Response("1","B"),new Response("cancel","C")};
    }
}
namespace StardewValley.Monsters {
    public class Mummy:Monster { public Ref<int> reviveTimer=new(); }
    public class Monster:NPC {public int Health=10; public int OffsetX;
        public Rectangle GetBoundingBox()=>new(TilePoint.X*64+8+OffsetX,TilePoint.Y*64+8,48,48);} }
namespace StardewValley.Tools
{
    public class Pickaxe:Item {}
    public class MeleeWeapon:Item {
        public const int defenseSword=3, stabbingSword=0;
        public Ref<int> type=new(){Value=3};
        public bool Scythe;
        public bool isScythe()=>Scythe;
    }
    public class FishingRod: Item
    {
        public List<Item> attachments=new();
        public Item whichFish;
        public int numberOfFishCaught=1,fishQuality;
        public int Hooks;
        public bool isNibbling, isFishing, hit, pullingOutOfWater, fishCaught, isReeling;
        public bool inUse()=>isFishing;
        public void DoFunction(GameLocation map, int x, int y, int n, Farmer me){Hooks++;}
    }
}
namespace StardewValley.SpecialOrders
{
    public enum SpecialOrderStatus { InProgress,Complete,Failed }
    public class OrderReward {}
    namespace Rewards {
        public class ObjectReward:OrderReward {
            public Ref<string> itemKey=new(){Value="CalicoEgg"};
            public Ref<int> amount=new(){Value=50};
        }
    }
    public class Objective { public int GetMaxCount()=>10; public int GetCount()=>4; }
    public class SpecialOrder {
        public Ref<string> orderType=new(){Value="DesertFestivalMarlon"}, questKey=new(){Value="Hunt"};
        public Ref<int> generationSeed=new();
        public Ref<SpecialOrderStatus> questState=new();
        public List<OrderReward> rewards=new(){new Rewards.ObjectReward()};
        public Dictionary<long,bool> unclaimedRewards=new();
        public List<Objective> objectives=new(){new()};
        public string GetName()=>questKey.Value;
        public string GetDescription()=>"Slay";
        public List<string> GetObjectiveDescriptions()=>new(){"Monsters"};
        public bool ShouldDisplayAsComplete()=>false;
    }
}
namespace StardewValley.Menus
{
    public class GameMenu {
        public GameMenu(bool sound=true){}
        public static int inventoryTab=0;
        public int currentTab;
        public bool Ready=true;
        public bool readyToClose()=>Ready;
        public object GetChildMenu()=>null;
        public void exitThisMenuNoSound()=>Game1.activeClickableMenu=null;
    }
    public class SpecialOrdersBoard {
        public string boardType="DesertFestivalMarlon";
        public SpecialOrder leftOrder=Game1.player.team.available[0],rightOrder=Game1.player.team.available[1];
        public Slot acceptLeftQuestButton=new(new(0,10,2,2)),acceptRightQuestButton=new(new(10,10,2,2));
        public object GetChildMenu()=>null;
        public int Clicks;
        public void receiveLeftClick(int x,int y,bool play=true){
            Clicks++;
            var team=Game1.player.team;
            team.acceptedSpecialOrderTypes.Add(boardType);
            team.specialOrders.Add(x<10?leftOrder:rightOrder);
        }
    }
    public class TextBox {
        public bool Selected=true;
        public string Text="0";
        public void RecieveCommandInput(char c){if(Selected && c=='\b' && Text.Length>0)Text=Text[..^1];}
        public void RecieveTextInput(string s){if(Selected)Text+=s;}
    }
    public class NumberSelectionMenu {
        public delegate void behaviorOnNumberSelect(int count,int cost,Farmer who);
        private behaviorOnNumberSelect behaviorFunction;
        private int minValue=0,maxValue=999,price=50,currentValue=0;
        private TextBox numberSelectedBox=new();
        public Slot leftButton=new(new(10,0,1,1)),rightButton=new(new(20,0,1,1)),okButton=new(new(30,0,1,1));
        public Slot cancelButton=new(new(40,0,1,1));
        public object FollowUp;
        public int Clicks;
        public object GetChildMenu()=>null;
        public NumberSelectionMenu(behaviorOnNumberSelect cb)=>behaviorFunction=cb;
        public void Type(string s){numberSelectedBox.Text=s;}
        public void Update()=>int.TryParse(numberSelectedBox.Text,out currentValue);
        public void receiveLeftClick(int x,int y,bool play=true){
            Clicks++;
            if(x==40){Game1.activeClickableMenu=null;Game1.player.CanMove=true;}
            else if(x==30){behaviorFunction(currentValue,price,Game1.player);Game1.activeClickableMenu??=FollowUp;}
            else{currentValue+=x==20?1:-1;Type(currentValue.ToString());}
        }
    }
    public class StockEntry {
        public int Price, Stock=3;
        public string TradeItem;
        public int? TradeItemCount;
        public List<string> ActionsOnPurchase;
    }
    public class ShopMenu {
        public string ShopId="DesertFestival_EggShop";
        public int currency,currentItemIndex,safetyTimer,Clicks;
        public bool readOnly;
        public object canPurchaseCheck,onPurchase;
        public HashSet<Item> buyBackItems=new();
        public Item heldItem;
        public List<Item> forSale=new();
        public Dictionary<Item,StockEntry> itemPriceAndStock=new();
        public List<Slot> forSaleButtons=new(){new(new(0,10,2,2)),new(new(0,20,2,2)),new(new(0,30,2,2)),new(new(0,40,2,2))};
        public InventoryMenu inventory=new(Game1.player.Items,100);
        public object GetChildMenu()=>null;
        public void receiveScrollWheelAction(int direction){currentItemIndex-=Math.Sign(direction);}
        public void receiveLeftClick(int x,int y,bool play=true){
            Clicks++;
            if(heldItem!=null){Game1.player.Items[inventory.getInventoryPositionOfClick(x,y)]=heldItem;heldItem=null;return;}
            heldItem=forSale[currentItemIndex+forSaleButtons.FindIndex(s=>s.bounds.Contains(x,y))];
            var stock=itemPriceAndStock[heldItem];stock.Stock--;
            if(currency==1)Game1.player.festivalScore-=stock.Price;
            else Game1.player.Money-=stock.Price;
            if(stock.TradeItem!=null) Game1.player.Items[0].Stack-=stock.TradeItemCount.Value;
        }
    }
    public class BobberBar { public float distanceFromCatching; public bool fadeOut, handledFishResult; }
    public class Dialogue { public Farmer speaker; }
    public class DialogueBox {
        public int x=0,y=30,width=420,height=120,heightForQuestions=120,characterIndexInDialogue=100;
        public bool isQuestion,transitioning;
        public int safetyTimer,selectedResponse=-1,Clicks;
        public Dialogue characterDialogue;
        public string text="Test";
        public string getCurrentString()=>text;
        public object GetChildMenu()=>null;
        public Response[] responses;
        public List<Slot> responseCC=new();
        public Action Click;
        public void performHoverAction(int x,int y){
            int top=this.y-heightForQuestions+height+20+48;
            selectedResponse=y<top-8 ? -1 : (y-top+8)/36;
        }
        public void receiveLeftClick(int x,int y){Clicks++; Click?.Invoke();}
    }
    public record Slot(Rectangle bounds) { public bool visible=true; public bool containsPoint(int x,int y)=>bounds.Contains(x,y); }
    public class InventoryMenu
    {
        public List<Item> actualInventory;
        public List<Slot> inventory = new();
        public Func<Item,bool> highlightMethod = Utility.highlightSmallObjects;
        public InventoryMenu(List<Item> items,int y)
        {
            actualInventory=items;
            for(int i=0;i<items.Count;i++) inventory.Add(new Slot(new Rectangle(i,y,1,1)));
        }
        public int getInventoryPositionOfClick(int x,int y)=>inventory.FindIndex(s=>s.bounds.Contains(x,y));
    }
    public class ItemGrabMenu
    {
        public const int source_gift=2;
        public const int source_fishingChest=3;
        public bool essential;
        public int source=source_gift;
        public InventoryMenu ItemsToGrabMenu;
        public bool reverseGrab=true, showReceivingMenu, shippingBin;
        public Item heldItem;
        public object context;
        public InventoryMenu inventory;
        public Action<Item,Farmer> behaviorFunction;
        public DialogueBox Notice;
        public int Clicks;
        public Slot okButton;
        public bool Ready=true,destroyItemOnClick;
        public object Child,behaviorOnItemGrab;
        public object GetChildMenu()=>Child;
        public bool readyToClose()=>Ready && heldItem==null;
        public void receiveLeftClick(int x,int y){
            Clicks++;
            if(okButton?.containsPoint(x,y)==true && readyToClose()){
                Game1.activeClickableMenu=Notice;
                return;
            }
            var obj=inventory.actualInventory[x];
            if (--obj.Stack==0) inventory.actualInventory[x]=null;
            behaviorFunction(obj,Game1.player);
            Game1.activeClickableMenu=Notice;
        }
    }
    public class StorageContainer
    {
        public InventoryMenu inventory, ItemsToGrabMenu;
        public Slot okButton = new(new Rectangle(0,2,1,1));
        public Item heldItem;
        public int Clicks;
        public bool IgnoreSecond;
        public StorageContainer(Farmer me)
        {
            inventory=new(me.Items,0);
            ItemsToGrabMenu=new(new List<Item>(me.team.grangeDisplay),1);
        }
        public object GetChildMenu()=>null;
        public bool readyToClose()=>heldItem==null;
        public void receiveRightClick(int x,int y)
        {
            Clicks++;
            var src=inventory.actualInventory[x];
            heldItem=new Item{QualifiedItemId=src.QualifiedItemId,Quality=src.Quality};
            src.Stack--;
        }
        public void receiveLeftClick(int x,int y)
        {
            Clicks++;
            if(y==2){Game1.activeClickableMenu=null;return;}
            var list=y==0?inventory.actualInventory:ItemsToGrabMenu.actualInventory;
            if(heldItem==null) {heldItem=list[x];list[x]=null;}
            else if(!IgnoreSecond)
            {
                if(list[x]==null) list[x]=heldItem; else list[x].Stack+=heldItem.Stack;
                heldItem=null;
            }
            if(y==1)Game1.player.team.grangeDisplay[x]=list[x];
        }
    }
}
namespace StardewBridge
{
    internal class Budget {
        public static int GoldLimit()=>Max;
        public static int Stairs;
        public static int StairLimit()=>Stairs;
        public static int Max;
        public static int Eggs;
        public static int EggLimit()=>Eggs;
        public static int FairGold,FairPrizes;
        public static int FairGoldLimit()=>FairGold;
        public static int FairPrizeLimit()=>FairPrizes;
        public static string Blocked(int price)=>price>Max ? "超限":null;
    }
    public static class Booths
    {
        public static bool CanClaim(ItemGrabMenu menu,int i)=>menu.heldItem==null && Game1.player.Space>0;
        public static string Claim(ItemGrabMenu menu,int i){
            if(menu.inventory?.actualInventory==Game1.player.Items)
                Game1.player.Items.Add(menu.ItemsToGrabMenu.actualInventory[i]);
            menu.Clicks++;menu.ItemsToGrabMenu.actualInventory[i]=null;return "领取";
        }
        public static int Collects;
        public static bool HoldLeft(){Collects++;return true;}
        public static int Frames;
        public static bool PressBar(BobberBar b){Frames++;return true;}
        public static bool InputFree=true;
        public static bool CanMoveInput(bool allowFade=false)=>InputFree && (allowFade || !Game1.IsFading());
        public static int Move=-1;
        public static bool HoldMove(int dir){if(!InputFree)return false;Move=dir;return true;}
    }
    internal sealed partial class Festivals
    {
        // 只在离线编译的测试程序集里调整本次行动的起点。
        internal void ElapseSeconds(int seconds)=>trip.Started=Environment.TickCount64-seconds*1000L;
    }
    internal static class Actions
    {
        public static Dictionary<long,(string seat,Festivals controls,Farmer local)> Local=new();
        public static (string seat,Festivals controls,Farmer local) MinePartner(long id)=>Local.GetValueOrDefault(id);
    }
    public static partial class FestivalChecks
    {
        static int checks;
        static Festivals f = new();
        static void Check(bool condition,string label){if(!condition)throw new Exception(label);checks++;}
        static JsonElement View()=>JsonSerializer.SerializeToElement(f.Read());
        static JsonElement Find(string op,string label="")
        {
            foreach(var button in View().GetProperty("actions").EnumerateArray())
                if(button.GetProperty("op").GetString()=="festival."+op && button.GetProperty("label").GetString().Contains(label))
                    return button.GetProperty("args");
            return default;
        }
        static bool Has(string op)=>Find(op).ValueKind==JsonValueKind.Object;
        static string Act(string op)=>f.Run("festival."+op,Find(op));
        static DialogueBox Ask(string question,params string[] keys){
            Game1.currentLocation.lastQuestionKey=question;
            var box=new DialogueBox{isQuestion=true,responses=Array.ConvertAll(keys,k=>new Response(k,k))};
            for(int i=0;i<keys.Length;i++) box.responseCC.Add(new Slot(new Rectangle(i,0,1,1)));
            Game1.activeClickableMenu=box;
            return box;
        }
        static void Visit(GameLocation map,string day) {
            Game1.CurrentEvent=null;
            Game1.activeClickableMenu=null;
            Utility.Day=day;
            Game1.currentLocation=Game1.player.currentLocation=map;
            map.farmers.Add(Game1.player);
        }
        static void FairStalls(){
            f=new Festivals();
            var map=Game1.currentLocation=new GameLocation();
            var a=Game1.player=new Farmer{Name="A",UniqueMultiplayerID=4,TilePoint=new(30,30),Money=10000};
            a.Items.Add(null);a.Items.Add(null);
            Game1.currentMinigame=Game1.activeClickableMenu=Game1.textEntry=null;
            Game1.dialogueUp=Game1.IsChatting=Game1.Fade=false;
            var e=Game1.CurrentEvent=new Event{id="fall16",playerControlSequenceID="fair"};
            map.Indices[(30,29)]=505;
            var stall=Find("stall","占卜");
            Check(stall.ValueKind==JsonValueKind.Object,"nearby fortune stall");
            map.Indices[(31,29)]=506;
            int offered=0;
            foreach(var action in View().GetProperty("actions").EnumerateArray())
                if(action.GetProperty("op").GetString()=="festival.stall")offered++;
            Check(offered==1,"one option for both tiles of a single stall");map.Indices.Remove((31,29));
            a.TilePoint=new(35,30);f.Run("festival.stall",stall);
            Check(!Has("stall") && e.Opens==0,"too far from fair stall");a.TilePoint=new(30,30);
            map.Indices[(30,29)]=87;f.Run("festival.stall",stall);
            Check(Find("stall","购买").ValueKind==JsonValueKind.Object && e.Opens==0,"buy booth distinct");
            map.Indices[(30,29)]=510;Act("stall");Check(e.Opens==1,"native fair exchange booth");
            e.grangeScore=2;Check(!Has("stall"),"busy judging");e.grangeScore=-1000;
            var box=Ask("fortuneTeller","Read","No");
            Check(!Has("fortune"),"no fortune with zero budget");Budget.FairGold=100;
            map.afterQuestion=()=>{};Check(!Has("fortune"),"no question delegate");map.afterQuestion=null;
            var fortune=Find("fortune");a.Money--;f.Run("festival.fortune",fortune);
            Check(box.Clicks==0,"stale fortune price");a.Money++;
            box.Click=()=>{a.Money-=100;a.mailReceived.Add("fortuneTeller"+Game1.year);};
            Check(Act("fortune").Contains("100") && box.Clicks==1 && a.Money==9900 && !Has("fortune"),"fortune once per year");
            Game1.activeClickableMenu=new DialogueBox();Game1.dialogueUp=true;
            Check(!Has("next"),"unbound fair dialogue");
            Game1.afterDialogues=e.fadeClearAndviewportUnfreeze;
            Check(Has("next"),"only native fortune dialogue");Game1.afterDialogues=null;Game1.dialogueUp=false;
            box=Ask("starTokenShop","Buy","Leave");
            Check(!Has("tokens") && !Has("shop"),"case-sensitive booth key");
            box=Ask("StarTokenShop","Buy","Leave");Act("tokens");
            Check(box.Clicks==1 && a.Money==9900,"quantity picker free");
            Game1.activeClickableMenu=new NumberSelectionMenu(new Event().buyStarTokens);
            Check(!Has("more") && !Has("buyTokens"),"wrong event on coin menu");
            Check(!Has("cancelTokens"),"never cancel an unrelated amount picker");
            var denied=new NumberSelectionMenu(e.buyStarTokens);
            Game1.activeClickableMenu=denied;a.CanMove=false;Budget.FairGold=0;
            var cancel=Find("cancelTokens");
            Check(Has("cancelTokens") && !Has("more") && !Has("amount"),"native cancel at zero budget");
            denied.Type("");f.Run("festival.cancelTokens",cancel);
            Check(denied.Clicks==0 && Has("cancelTokens") && !Has("buyTokens"),"new confirmation while clearing amount");
            Act("cancelTokens");
            Check(denied.Clicks==1 && a.CanMove && Game1.activeClickableMenu==null && a.Money==9900 && a.festivalScore==0,
                "native cancel returns control without charging");
            Budget.FairGold=100;
            var n=new NumberSelectionMenu(e.buyStarTokens);Game1.activeClickableMenu=n;
            Check(Has("more") && !Has("buyTokens"),"do not buy zero tokens");
            Act("more");Act("more");Check(!Has("more") && Has("buyTokens") && a.Money==9900,"adjustment stops at limit");
            var quote=Find("buyTokens");
            n.Type("3");f.Run("festival.buyTokens",quote);
            Check(n.Clicks==2 && !Has("buyTokens"),"editing quantity before tick");
            n.Update();Check(!Has("buyTokens"),"over budget typed amount");
            Act("less");a.festivalScore++;f.Run("festival.buyTokens",quote);
            Check(n.Clicks==3,"token balance changed");
            a.Money=26000;Budget.FairGold=20000;
            Check(Find("amount","300 枚").ValueKind==JsonValueKind.Object &&
                Find("amount","400 枚").ValueKind==JsonValueKind.Object && Find("amount","500 枚").ValueKind==JsonValueKind.Undefined,
                "quick quantities respect stall budget");a.Money=9900;
            Budget.FairGold=6000;
            f.Run("festival.amount",Find("amount","100 枚"));
            Check(a.Money==9900 && !Has("buyTokens"),"preset changes only quantity");
            n.Update();a.Money=4999;Check(!Has("buyTokens"),"shared wallet lacks funds");
            a.Money=9900;quote=Find("buyTokens");
            Budget.FairGold=100;f.Run("festival.buyTokens",quote);
            Check(n.Clicks==3 && a.Money==9900,"coin budget reduced");
            a.CanMove=false;Budget.FairGold=6000;Act("buyTokens");f.Run("festival.buyTokens",quote);
            Check(n.Clicks==4 && a.Money==4900 && a.festivalScore==101,"one native purchase");
            var coins=Game1.activeClickableMenu as DialogueBox;
            Check(!a.CanMove && coins!=null && coins.text.Contains("桥接") && coins.text.Contains("5000") &&
                coins.text.Contains("100") && coins.text.Contains("4900") && Has("next"),"confirmed receipt while movement locked");
            var ack=Find("next");
            var other=new DialogueBox{text=coins.text};Game1.activeClickableMenu=other;
            f.Run("festival.next",ack);
            Check(!Has("next") && other.Clicks==0,"receipt bound to this exact page");
            Game1.activeClickableMenu=coins;Game1.player=new Farmer();
            Check(!Has("next"),"receipt bound to this buyer");Game1.player=a;
            Game1.afterDialogues=()=>{};Check(!Has("next"),"foreign dialogue callback");Game1.afterDialogues=null;
            Act("next");f.Run("festival.next",ack);
            Check(a.CanMove && Game1.activeClickableMenu==null && coins.Clicks==1 && a.Money==4900 && a.festivalScore==101,
                "read coin receipt once through native dialogue");
            box=Ask("starTokenShop","Yes","No");Act("shop");Check(box.Clicks==1,"open prize shop");
            var shop=new ShopMenu{currency=1,ShopId="Festival_StardewValleyFair_StarTokens"};
            var prize=new Item{QualifiedItemId="(O)24"};
            var stock=new StockEntry{Price=100};shop.forSale.Add(prize);shop.itemPriceAndStock[prize]=stock;
            Game1.activeClickableMenu=shop;
            Check(!Has("buy"),"fair exchange disabled by default");Budget.FairPrizes=100;
            shop.currency=0;Check(!Has("buy"),"wrong fair prize currency");shop.currency=1;
            shop.ShopId="unknown";Check(!Has("buy"),"unrelated shop");shop.ShopId="Festival_StardewValleyFair_StarTokens";
            prize.QualifiedItemId="(O)434";Check(!Has("buy"),"no auto-eating stardrop");prize.QualifiedItemId="(O)24";
            quote=Find("buy");a.festivalScore--;f.Run("festival.buy",quote);
            Check(shop.Clicks==0,"stale token balance");
            stock.ActionsOnPurchase=new(){"reward"};Check(!Has("buy"),"fair prize with extra effect");stock.ActionsOnPurchase=null;
            shop.heldItem=prize;Check(!Has("buy"),"full cursor");shop.heldItem=null;
            a.Items[0]=a.Items[1]=prize;Check(!Has("buy"),"full bag at fair");a.Items[0]=a.Items[1]=null;
            a.team.Out=new Proposal();Check(!Has("buy"),"pending player interaction blocks fair spending");a.team.Out=null;
            shop.onPurchase=new object();Check(!Has("buy"),"shop callback not validated");shop.onPurchase=null;
            quote=Find("buy");a.UniqueMultiplayerID++;f.Run("festival.buy",quote);Check(shop.Clicks==0,"different player at fair shop");
            Game1.oldKBState=new KeyboardState(Keys.RightShift);Check(!Has("buy"),"fair shift");Game1.oldKBState=default;
            var receipt=Act("buy");
            Check(shop.Clicks==2 && a.festivalScore==0 && a.Money==4900 && a.Items[0]==prize && receipt.Contains("星星币"),
                "one ordinary prize paid in star tokens");
            Check(!Has("buy"),"star balance exhausted");
            n=new NumberSelectionMenu(e.buyStarTokens);Game1.activeClickableMenu=n;
            Act("more");Act("buyTokens");
            Check(a.Money==4850 && a.festivalScore==1 && Game1.activeClickableMenu==null,"skip receipt when movement normal");
            n=new NumberSelectionMenu(e.buyStarTokens){FollowUp=other};Game1.activeClickableMenu=n;a.CanMove=false;
            Act("more");Act("buyTokens");
            Check(a.Money==4800 && a.festivalScore==2 && Game1.activeClickableMenu==other && !Has("next"),"preserve queued menu");
            a.CanMove=true;Game1.activeClickableMenu=null;
        }
        static void FishingTakeover(){
            foreach(bool ice in new[]{true,false}){
                f=new Festivals();
                var rod=new FishingRod();
                var me=Game1.player=new Farmer{UniqueMultiplayerID=4,TilePoint=new(10,10),StandingPixel=new(672,672),
                    FacingDirection=2,CurrentTool=rod,TemporaryItem=ice?rod:null};
                Visit(new Forest(),ice?null:"TroutDerby");
                if(ice)Game1.CurrentEvent=new Event{id="winter8",playerControlSequenceID="iceFishing",festivalTimer=18000};
                var cast=Find("cast");
                Check(cast.ValueKind==JsonValueKind.Object,"open rod before takeover");
                f.Run("festival.cast",cast);
                Check(f.Busy && me.Casts==1,"begin rod before takeover");
                rod.isNibbling=rod.isFishing=true;
                Booths.InputFree=false;f.Tick();
                Check(!f.Busy && rod.Hooks==0 && me.UsingTool && rod.isFishing,"stop before bite, keep native rod");
                Check(!Has("reel"),"no assist during manual input");
                Booths.InputFree=true;f.Tick();
                Check(rod.Hooks==0,"no hook on release");
                Act("reel");f.Tick();
                Check(f.Busy && rod.Hooks==1,"assist again only after confirmation");
                int frames=Booths.Frames;
                var bar=Game1.activeClickableMenu=new BobberBar();
                Booths.InputFree=false;f.Tick();Booths.InputFree=true;f.Tick();
                Check(!f.Busy && Booths.Frames==frames && Game1.activeClickableMenu==bar && rod.Hooks==1,
                    "leave bar and accepted hook to player");
                Game1.activeClickableMenu=null;
                if(!ice){
                    rod.isFishing=rod.isNibbling=false;rod.fishCaught=true;
                    rod.whichFish=new Item{QualifiedItemId="(O)138"};
                    Act("collect");Check(f.Busy,"collect pending");
                    int clicks=Booths.Collects;
                    Booths.InputFree=false;f.Tick();Booths.InputFree=true;f.Tick();
                    Check(!f.Busy && Booths.Collects==clicks && rod.fishCaught,"no collection click after takeover");
                }
                rod.isFishing=rod.isNibbling=rod.fishCaught=me.UsingTool=false;
                Booths.InputFree=false;f.Run("festival.cast",cast);
                Check(!f.Busy && me.Casts==1 && !Has("cast"),"manual input blocks pending cast");
                Booths.InputFree=true;
            }
        }
        static void FestivalDays(){
            f=new Festivals();
            var a=Game1.player=new Farmer{Name="A",UniqueMultiplayerID=1,TilePoint=new(10,10),StandingPixel=new(672,672),FacingDirection=2};
            var rod=new FishingRod();
            a.CurrentTool=rod;
            Visit(new Forest(),null);
            Check(f.Read()==null,"ordinary fishing stays manual");
            Visit(new Beach(),"TroutDerby");
            Check(f.Read()==null,"wrong derby venue");
            var forest=new Forest();
            Visit(forest,"TroutDerby");
            Check(f.Read()!=null,"derby is a playable day without an Event");
            Check(Has("cast") && !Has("leave"),"personal rod at derby, no fake exit");
            var cast=Find("cast");
            rod.attachments.Add(new Item{Stack=8});
            f.Run("festival.cast",cast);
            Check(a.Casts==0,"changed bait");
            cast=Find("cast");rod.attachments[0].uses.Value=3;f.Run("festival.cast",cast);
            Check(a.Casts==0,"changed tackle durability");
            Game1.IsChatting=true;Check(!Has("cast"),"chat active");Game1.IsChatting=false;
            a.Space=0; Check(!Has("cast"),"full");a.Space=2;
            a.Moving=true;Check(!Has("cast"),"moving");a.Moving=false;
            Act("cast");Check(a.Casts==1 && f.Busy,"one personal cast");
            rod.isFishing=rod.isNibbling=true;
            f.Tick();f.Tick();Check(rod.Hooks==1,"one personal hook");
            Game1.activeClickableMenu=new BobberBar();f.Tick();
            Check(f.Busy && Booths.Frames==3,"personal bar");
            Utility.Day=null;f.Tick();Check(!f.Busy && Booths.Frames==3,"day ended");
            Utility.Day="TroutDerby";Act("reel");Game1.currentLocation=new Forest();f.Tick();
            Check(!f.Busy,"left venue");
            Game1.currentLocation=forest;Game1.activeClickableMenu=null;a.UsingTool=false;
            rod.isFishing=rod.isNibbling=false;
            rod.fishCaught=true;a.UsingTool=true;rod.whichFish=new Item{QualifiedItemId="(O)138"};
            var fish=Find("collect");
            rod.fishCaught=false;f.Run("festival.collect",fish);Check(!f.Busy,"fish no longer held");
            rod.fishCaught=true;Act("collect");Check(f.Busy && Booths.Collects==0,"schedule one collection");
            rod.fishCaught=false;f.Tick();Check(!f.Busy && Booths.Collects==0,"cancel if manually collected");
            rod.fishCaught=true;Act("collect");f.Tick();f.Tick();
            Check(!f.Busy && Booths.Collects==1,"one frame, no repeat");
            rod.fishCaught=false;a.UsingTool=false;
            forest.Tiles[(10,11)]="TroutDerbyBooth";
            var booth=Find("booth");a.TilePoint=new(10,9);f.Run("festival.booth",booth);
            Check(forest.Opens==0,"out of reach");a.TilePoint=new(10,10);
            Act("booth");Check(forest.Opens==1,"native derby booth");
            var box=Ask("TroutDerbyBooth","Rewards","Explanation","Leave");
            Check(!Has("tag"),"no tags");
            var tags=new Item{QualifiedItemId="(O)TroutDerbyTag",Stack=2};a.Items.Add(tags);
            var tag=Find("tag");tags.Stack=1;f.Run("festival.tag",tag);Check(box.Clicks==0,"tag count changed");
            box.characterIndexInDialogue=0;Check(!Has("tag"),"question still printing");box.characterIndexInDialogue=100;
            box.safetyTimer=2;Check(!Has("tag"),"opening");box.safetyTimer=0;
            forest.afterQuestion=()=>{};Check(!Has("tag"),"foreign callback");forest.afterQuestion=null;
            a.Space=0;Check(!Has("tag"),"no room for prize");a.Space=2;
            box.Click=()=>{tags.Stack--;a.stats["GoldenTagsTurnedIn"]=1;};
            Check(Act("tag").Contains("已兑换") && box.Clicks==1 && !Has("tag"),"single native exchange");
            tags.Stack=1;
            var bait=new Item{QualifiedItemId="(O)DeluxeBait",Stack=3};
            a.Items.Add(bait);
            box.Click=()=>{tags.Stack--;a.stats["GoldenTagsTurnedIn"]=2;bait.Stack+=20;a.mostRecentlyGrabbedItem=bait;};
            Check(Act("tag").Contains("(O)DeluxeBait ×20"),"derby receipt reports increase after merging stacks");
            tags.Stack=1;
            box.Click=()=>{tags.Stack--;a.stats["GoldenTagsTurnedIn"]=3;};
            Check(Act("tag").Contains("核对背包"),"derby count without verified inventory increase");
            var chest=new ItemGrabMenu{source=ItemGrabMenu.source_fishingChest,context=rod,essential=true,
                ItemsToGrabMenu=new InventoryMenu(new List<Item>{new(){QualifiedItemId="(O)TroutDerbyTag"},bait},1)};
            Game1.activeClickableMenu=chest;
            Check(!Has("prize") && View().GetProperty("status").GetString().Contains("宝箱"),"tag in rod chest stays manual");
            chest.context=new FishingRod();
            Check(!View().GetProperty("status").GetString().Contains("宝箱"),"ignore unrelated fishing chest");
            Visit(new Beach(),"SquidFest");
            Game1.dayOfMonth=12;
            a.stats["SquidFestScore_12_1"]=5;
            box=Ask("SquidFestBooth","Rewards","Explanation","Leave");
            Check(View().GetProperty("available").GetInt32()==3,"day one tiers");
            a.mailReceived.Add("GotSquidFestReward_1_12_0");
            Check(View().GetProperty("available").GetInt32()==2,"subtract already issued");
            var claim=Find("squid");Game1.dayOfMonth=13;f.Run("festival.squid",claim);
            Check(!Has("squid") && box.Clicks==0,"next day has own score");
            a.stats["SquidFestScore_13_1"]=5;
            Check(View().GetProperty("available").GetInt32()==2,"day two tiers");
            box.responses[0]=new Response("Leave","Leave");
            Check(!Has("squid"),"not that question");box.responses[0]=new Response("Rewards","Rewards");
            var prize=new Item{Stack=20};
            var rewards=new ItemGrabMenu{ItemsToGrabMenu=new InventoryMenu(new List<Item>{prize},4)};
            box.Click=()=>{a.mailReceived.Add("GotSquidFestReward_1_13_0");a.mailReceived.Add("GotSquidFestReward_1_13_1");
                Game1.activeClickableMenu=rewards;};
            Act("squid");Check(box.Clicks==1 && !Has("squid"),"one native claim");
            var prizeButton=Find("prize");Check(Has("prize"),"reward from current booth");
            prize.Stack=19;f.Run("festival.prize",prizeButton);Check(rewards.Clicks==0,"prize stack changed");
            a.Space=0;Check(!Has("prize"),"no space");a.Space=2;
            Act("prize");Check(rewards.Clicks==1 && !Has("prize"),"take stack once");
            Game1.activeClickableMenu=new ItemGrabMenu{ItemsToGrabMenu=new InventoryMenu(new List<Item>{prize},4)};
            Check(!Has("prize"),"unrelated gift menu");
            var sub=new Submarine();Visit(sub,"NightMarket");
            Check(!Has("cast"),"not submerged");a.Money=1000;
            sub.Indices[(10,9)]=217;Act("captain");Check(sub.Opens==1,"ask captain first");
            box=Ask("SubmergeQuestion","Yes","No");
            Check(!Has("dive"),"seat budget");Budget.Max=1000;
            var other=new Farmer();sub.farmers.Add(other);
            Check(!Has("dive"),"shared dive stays manual");sub.farmers.Remove(other);
            var dive=Find("dive");a.Money=999;f.Run("festival.dive",dive);Check(box.Clicks==0,"fare changed");
            a.Money=1000;
            box.Click=()=>{sub.submerged.Value=true;a.Money=0;};
            Act("dive");Check(box.Clicks==1 && !Has("dive"),"dive once");
            Game1.activeClickableMenu=null;Check(Has("cast"),"sea floor");
            Act("cast");sub.ascending.Value=true;f.Tick();Check(!f.Busy,"ascent interrupts");
            a.UsingTool=false;
            var mermaid=new MermaidHouse();Visit(mermaid,"NightMarket");
            mermaid.Indices[(10,11)]=56;Check(!Has("shell"),"show still playing");
            mermaid.EndShow();Act("shell");Check(mermaid.Opens==1,"play one shell");
            var desert=new DesertFestival();Visit(desert,"DesertFestival");
            box=Ask("Shady_Guy_Sabotage_","4","1","cancel");
            Check(!Has("guess"),"no sabotage");
            box=Ask("Race_Guess_","4","1","cancel");
            var guess=Find("guess");
            desert.currentRaceState.Value=4;f.Run("festival.guess",guess);
            Check(!Has("guess") && box.Clicks==0,"race started");
            desert.currentRaceState.Value=1;
            box.Click=()=>desert.nextRaceGuesses[1]=4;
            Act("guess");Check(box.Clicks==1 && box.selectedResponse==0 && !Has("guess"),"one free pick");
            box=Ask("Gil_EggRating","Yes","No");
            Check(!Has("rating"),"no rating");a.team.highestCalicoEggRatingToday.Value=4;
            Check(Find("rating","评级 5").ValueKind==JsonValueKind.Object && View().GetProperty("best").GetInt32()==5,"Gil uses displayed rating");
            var rating=Find("rating");a.team.highestCalicoEggRatingToday.Value=5;f.Run("festival.rating",rating);
            Check(box.Clicks==0,"rating changed");
            box.Click=()=>a.lastGotPrizeFromGil.Value=Game1.Date;
            Act("rating");Check(box.Clicks==1 && !Has("rating"),"submit rating once");
            Game1.activeClickableMenu=null;
            desert.Tiles[(10,11)]="DesertFishingBoard";
            desert.Interact=()=>{box=Ask("Fishing_Quest","Yes","No");return false;};
            Check(Act("booth").Contains("已"),"quest board can open and return false");
            box.Click=()=>a.lastDesertFestivalFishingQuest.Value=Game1.Date;
            Act("quest");Check(box.Clicks==1 && !Has("quest"),"one fishing quest");
            desert.nextRaceGuesses.Clear();
            desert.currentRaceState.Value=0;
            desert.rewardsToCollect[2]=1;
            bool Pending()=>View().GetProperty("status").GetString().Contains("竞速奖励待领");
            Check(!Pending(),"other player's prize stays private");
            desert.rewardsToCollect[1]=1;
            Check(Pending() && !View().GetProperty("status").GetString().Contains("可找竞速摊主预测"),"winner sees prize before another prediction");
            var egg=new Item{QualifiedItemId="(O)CalicoEgg",Stack=20};
            var loot=new ItemGrabMenu{source=0,ItemsToGrabMenu=new InventoryMenu(new List<Item>{egg},1)};
            Game1.activeClickableMenu=loot;Check(!Has("prize"),"unrelated egg inventory");
            var notice=new DialogueBox();
            Game1.activeClickableMenu=notice;Game1.dialogueUp=true;
            Check(!Has("next"),"no ordinary page dismissal");
            Game1.afterDialogues=desert.CollectRacePrizes;
            Check(Has("next"),"race payout notice");
            var next=Find("next");
            Game1.afterDialogues+=()=>{};
            f.Run("festival.next",next);Check(notice.Clicks==0,"changed dialogue callback");
            Game1.afterDialogues=desert.CollectRacePrizes;
            notice.Click=()=>{
                Game1.afterDialogues=null;Game1.dialogueUp=false;
                desert.rewardsToCollect[1]=0;
                Game1.activeClickableMenu=loot;
            };
            Act("next");
            f.RaceMenuChanged(notice,desert);
            Check(!Pending() && Has("prize"),"collect only native reward menu");
            var claimEgg=Find("prize");
            egg.Stack=40;f.Run("festival.prize",claimEgg);
            Check(loot.Clicks==0,"changed stack invalidates click");
            egg.QualifiedItemId="(O)24";Check(!Has("prize"),"race only offers eggs");
            egg.QualifiedItemId="(O)CalicoEgg";
            a.Space=0;Check(!Has("prize"),"no room for race eggs");a.Space=2;
            Act("prize");Check(loot.Clicks==1 && !Has("prize"),"take confirmed race stack once");
            Game1.activeClickableMenu=null;f.RaceMenuChanged(loot,desert);
            desert.specialRewardsCollected[1]=false;
            Check(Pending(),"special racer payout");
            desert.specialRewardsCollected[1]=true;Check(!Pending(),"special prize already taken");
        }
        static void Challenges(){
            f=new Festivals();
            var a=Game1.player=new Farmer{UniqueMultiplayerID=1,Money=2000,TilePoint=new(10,10)};
            Visit(new DesertFestival(),"DesertFestival");
            var talk=new DialogueBox{characterDialogue=new(){speaker=new Farmer{Name="Marlon"}}};
            Game1.activeClickableMenu=talk;Game1.dialogueUp=true;
            var page=Find("next");Check(Has("next"),"Marlon dialogue");
            talk.text="changed";f.Run("festival.next",page);Check(talk.Clicks==0,"stale dialogue");
            talk.isQuestion=true;Check(!Has("next"),"do not answer a question");talk.isQuestion=false;
            talk.characterIndexInDialogue=0;Check(!Has("next"),"wait for the full line");talk.characterIndexInDialogue=100;
            talk.characterDialogue.speaker.Name="Other";Check(!Has("next"),"unrelated conversation");
            talk.characterDialogue.speaker.Name="Marlon";Act("next");Check(talk.Clicks==1,"one dialogue page");
            Game1.dialogueUp=false;
            var board=new SpecialOrdersBoard();
            board.rightOrder.questKey.Value="Deep";
            Game1.activeClickableMenu=board;
            Check(View().GetProperty("actions").GetArrayLength()==2,"two Marlon orders");
            var first=Find("challenge");
            board.boardType="Qi";Check(!Has("challenge"),"no unrelated board");
            board.boardType="DesertFestivalMarlon";board.leftOrder.generationSeed.Value++;
            f.Run("festival.challenge",first);Check(board.Clicks==0,"generation seed changed");
            board.acceptLeftQuestButton.visible=false;
            var right=Find("challenge");
            a.team.acceptedSpecialOrderTypes.Add(board.boardType);f.Run("festival.challenge",right);
            Check(board.Clicks==0 && !Has("challenge"),"teammate took the order");
            a.team.acceptedSpecialOrderTypes.Clear();a.team.available[1]=new();
            Check(!Has("challenge"),"replaced order");
            a.team.available[1]=board.rightOrder;
            Check(Act("challenge").Contains("Deep") && board.Clicks==1 && !Has("challenge"),"accept right order once");
            Visit(new MineShaft(),"DesertFestival");
            Check(View().GetProperty("status").GetString().Contains("4/10") && !Has("challenge"),"mine progress only");
            Visit(new DesertFestival(),"DesertFestival");
            var eggs=new Item{QualifiedItemId="(O)CalicoEgg",Stack=100};
            a.Items.AddRange(new[]{eggs,null,null});
            var shop=new ShopMenu();
            var item=new Item();
            var stock=new StockEntry{TradeItem="CalicoEgg",TradeItemCount=20};
            shop.forSale.Add(item);shop.itemPriceAndStock[item]=stock;
            Game1.activeClickableMenu=shop;
            Check(!Has("buy"),"egg purchases default off");
            Budget.Eggs=20;
            Check(Has("buy"),"per purchase egg budget");
            var quote=Find("buy");
            stock.TradeItemCount=19;f.Run("festival.buy",quote);stock.TradeItemCount=20;
            stock.Stock--;f.Run("festival.buy",quote);stock.Stock++;
            eggs.Stack--;f.Run("festival.buy",quote);eggs.Stack++;
            a.Items[1]=new Item();f.Run("festival.buy",quote);a.Items[1]=null;
            Check(shop.Clicks==0,"stale price, stock, balance or slot");
            shop.safetyTimer=1;Check(!Has("buy"),"opening timer");shop.safetyTimer=0;
            stock.Stock=0;Check(!Has("buy"),"sold out");stock.Stock=3;
            shop.currency=1;Check(!Has("buy"),"no alternative currencies");shop.currency=0;
            item.IsRecipe=true;Check(!Has("buy"),"skip recipes");item.IsRecipe=false;
            item.Stack=3;Check(!Has("buy"),"skip stacks");item.Stack=1;
            shop.buyBackItems.Add(item);Check(!Has("buy"),"no buyback");shop.buyBackItems.Clear();
            shop.readOnly=true;Check(!Has("buy"),"read only shop");shop.readOnly=false;
            shop.onPurchase=new object();Check(!Has("buy"),"shop callback");shop.onPurchase=null;
            shop.forSale.AddRange(new Item[]{null,null,null,null});
            Act("scroll");f.Run("festival.buy",quote);
            Check(shop.currentItemIndex==1 && !Has("buy") && shop.Clicks==0,"stale row after scroll");
            Act("scroll");Check(shop.currentItemIndex==0 && Has("buy"),"return to first row");
            shop.forSale.RemoveRange(1,4);
            shop.heldItem=item;Check(!Has("buy"),"held item");shop.heldItem=null;
            Game1.oldKBState=new(Keys.LeftShift);Check(!Has("buy"),"never bulk buy");Game1.oldKBState=default;
            stock.Price=1;Check(!Has("buy"),"mixed currency");stock.Price=0;
            stock.TradeItem="388";Check(!Has("buy"),"unexpected currency");stock.TradeItem="CalicoEgg";
            stock.ActionsOnPurchase=new(){"extra"};Check(!Has("buy"),"extra side effects");stock.ActionsOnPurchase=null;
            Check(Act("buy").Contains("80") && eggs.Stack==80 && shop.heldItem==null && a.Items[1]==item,"native trade and put away");
            Visit(new BeachNightMarket(),"NightMarket");Game1.dayOfMonth=15;
            Game1.currentLocation.Indices[(11,10)]=70;
            Check(Has("booth"),"night market boat");
            Game1.activeClickableMenu=shop;Check(!Has("buy"),"wrong map");
            shop.ShopId="Festival_NightMarket_MagicBoat_Day1";stock.TradeItem=null;stock.TradeItemCount=null;stock.Price=50;
            Budget.Max=49;Check(!Has("buy"),"gold cap");
            Budget.Max=50;var gold=Find("buy");a.Money--;f.Run("festival.buy",gold);
            Check(a.Money==1999 && shop.Clicks==2,"stale gold");
            Game1.dayOfMonth=16;Check(!Has("buy"),"different day");
            shop.ShopId="Festival_NightMarket_DecorationBoat";
            Check(Act("buy").Contains("1949") && a.Items[2]==item && !Has("buy"),"single gold purchase and full inventory");
        }
        static void ExpeditionStairs(){
            f=new Festivals();
            var a=Game1.player=new Farmer{UniqueMultiplayerID=7,TilePoint=new(10,10),StandingPixel=new(672,672)};
            Game1.IsMultiplayer=true;Game1.timeOfDay=1200;
            var map=new MineShaft();
            Visit(map,"DesertFestival");
            var stairs=new StardewValley.Object{QualifiedItemId="(BC)71",Stack=30};
            var salad=new StardewValley.Object{QualifiedItemId="(O)196",Stack=8};
            a.Items.AddRange(new Item[]{new Pickaxe(),new MeleeWeapon(),stairs,salad});a.CurrentToolIndex=0;
            bool Offers(string s)=>Find("expedition",s).ValueKind==JsonValueKind.Object;
            Check(!Offers("座楼梯") && Offers("不放楼梯"),"no stairs without explicit budget");
            Budget.Stairs=5;
            Check(Offers("5 座楼梯") && Offers("最多 4 份"),"separate stair and food caps");
            Check(Find("delve","座楼梯").ValueKind==JsonValueKind.Undefined,"short run never places stairs");
            stairs.questItem.Value=true;Check(!Offers("座楼梯"),"protect quest stairs");stairs.questItem.Value=false;
            stairs.Quality=1;Check(!Offers("座楼梯"),"protect quality stairs");stairs.Quality=0;
            var old=Find("expedition","座楼梯");stairs.Stack--;
            f.Run("festival.expedition",old);Check(!f.Busy,"stale staircase quote");
            Budget.Stairs=999;
            Check(Offers("29 座楼梯"),"cap placement by remaining depth");
            map.mineLevel=149;Check(Offers("1 座楼梯"),"only one floor left");map.mineLevel=121;
            Budget.Stairs=1;
            f.Run("festival.expedition",Find("expedition","不放楼梯"));f.Tick();
            Check(Utility.Placed==0 && stairs.Stack==29,"no implicit stair use");f.Stop();
            map.Indices[(11,10)]=173;
            f.Run("festival.expedition",Find("expedition","座楼梯"));f.Tick();
            Check(Utility.Placed==0 && map.LastTile==173,"take adjacent ladder before consuming");f.Stop();
            map.Indices.Clear();map.Opens=0;
            map.Tiles[(10,9)]="Dirt";map.Tiles[(11,10)]="Stone";
            map.Boxes[(11,10)]=new StardewValley.Object{Stone=true};
            map.Tiles[(10,11)]="Stone";
            f.Run("festival.expedition",Find("expedition","座楼梯"));f.Tick();
            Check(Utility.Target==(10,11),"skip dirt and occupied stone before placing stairs");
            Check(Utility.Placed==1 && stairs.Stack==29 && !map.Indices.ContainsValue(173),"single native placement request without direct edits");
            for(int i=0;i<10;i++)f.Tick();
            Check(Utility.Placed==1 && map.Opens==0,"no retry before inventory and ladder agree");
            stairs.Stack--;map.Indices[Utility.Target]=173;
            for(int i=0;i<10 && map.Opens==0;i++)f.Tick();
            Check(map.Opens==1 && map.LastTile==173,"step only after verified placement");
            map=new MineShaft{mineLevel=122};map.Indices[(10,9)]=115;Visit(map,"DesertFestival");
            for(int i=0;i<12 && f.Busy;i++)f.Tick();
            Check(Utility.Placed==1 && stairs.Stack==28 && map.LastTile==115,"no second placement over budget");
            a.CurrentToolIndex=0;map.Indices.Clear();map.Tiles[(10,11)]="Stone";
            f.Run("festival.expedition",Find("expedition","座楼梯"));f.Tick();
            Booths.InputFree=false;f.Tick();Booths.InputFree=true;
            Check(!f.Busy && Utility.Placed==2,"manual stop while placement pending");
            Check(View().GetProperty("status").GetString().Contains("核对楼梯"),"warn of a pending charge");
            a.CurrentToolIndex=0;
            f.Run("festival.expedition",Find("expedition","座楼梯"));
            a.Items[1]=new MeleeWeapon();f.Tick();
            Check(Utility.Placed==2,"recheck stored sword before spending stairs");f.Stop();
            Budget.Stairs=3;
            f.Run("festival.expedition",Find("expedition","座楼梯"));f.Tick();
            Check(Utility.Placed==3,"request placement on an empty floor");
            stairs.Stack--;map.Indices[(12,10)]=173; // 原版遇到不合适的地面时会在附近改选落点。
            Booths.Move=-1;
            for(int i=0;i<12 && Booths.Move<0;i++)f.Tick();
            Check(f.Busy && Booths.Move==1 && Utility.Placed==3,"walk to a relocated ladder without spending twice");
            a.TilePoint=new(11,10);a.StandingPixel=new(736,672);map.Opens=0;
            f.Tick();f.Tick();Check(map.Opens==1 && map.LastTile==173,"use a confirmed relocated ladder");f.Stop();
            a.CurrentToolIndex=0;a.TilePoint=new(10,10);a.StandingPixel=new(672,672);map.Indices.Clear();
            f.Run("festival.expedition",Find("expedition","座楼梯"));f.Tick();
            stairs.Stack--;map.Indices[(12,10)]=174;map.Indices[(10,9)]=115;map.Opens=0;
            for(int i=0;i<110 && f.Busy;i++)f.Tick();
            Check(Utility.Placed==4 && map.Opens==1 && map.LastTile==115,"no blind retry or shaft use when a charge cannot be confirmed");
            a.CurrentToolIndex=0;map.Indices.Clear();map.Tiles.Clear();map.Tiles[(12,10)]="Stone";
            Booths.Move=-1;f.Run("festival.expedition",Find("expedition","座楼梯"));f.Tick();
            Check(f.Busy && Booths.Move==1 && Utility.Placed==4,"walk to suitable nearby ground before spending a staircase");
            a.TilePoint=new(11,10);a.StandingPixel=new(736,672);
            f.Tick();f.Tick();
            Check(Utility.Placed==5 && Utility.Target==(12,10),"place on reachable solid stone");
            f.Stop();a.CurrentToolIndex=0;map.Indices.Clear();stairs.Stack=1;
            f.Run("festival.expedition",Find("expedition","1 座楼梯"));f.Tick();
            Check(Utility.Placed==6 && a.CurrentItem==stairs,"the last eligible staircase needs a separate offer");
            a.Items[2]=null;map.Indices[Utility.Target]=173;map.Opens=0;
            f.Tick();f.Tick();
            Check(map.Opens==1 && map.LastTile==173 && Utility.Placed==6,"empty hand and a confirmed ladder settle the last staircase");
            f.Stop();Budget.Stairs=0;
        }
        static void Expedition(){
            f=new Festivals();
            var a=Game1.player=new Farmer{UniqueMultiplayerID=9,TilePoint=new(10,10),StandingPixel=new(672,672)};
            Game1.IsMultiplayer=true;Game1.timeOfDay=1200;
            var map=new MineShaft();
            Visit(map,"DesertFestival");
            a.Items.AddRange(new Item[]{new Pickaxe(),new MeleeWeapon()});a.CurrentToolIndex=0;
            Check(Has("delve") && Has("expedition"),"separate bounded expedition confirmation");
            Check(Find("expedition","不放楼梯").ValueKind==JsonValueKind.Object,"always offer a no-stairs route");
            Check(Find("expedition","普通").ValueKind==JsonValueKind.Undefined,"no meals without food");
            map.Boxes[(23,10)]=new StardewValley.Object{Stone=true};
            Booths.Move=-1;Act("explore");f.Tick();
            Check(!f.Busy && Booths.Move<0,"single-floor search keeps the small radius");
            Act("expedition");f.Tick();
            Check(f.Busy && Booths.Move==1 && a.Casts==0,"seek a reachable stone beyond eight tiles on a long run");
            f.Stop();map.Boxes.Clear();
            Act("expedition");
            for(int i=1;i<=29;i++){
                map.Indices[(11,10)]=173;map.Indices[(10,9)]=115;
                for(int j=0;j<10 && map.Opens==0;j++)f.Tick();
                Check(map.Opens==1 && map.LastTile==173 && f.Busy,"expedition single native descent "+i);
                map=new MineShaft{mineLevel=121+i};
                Visit(map,"DesertFestival");
            }
            map.Indices[(11,10)]=173;map.Indices[(10,9)]=115;
            for(int j=0;j<10 && map.Opens==0;j++)f.Tick();
            Check(map.Opens==1 && map.LastTile==115 && !f.Busy,"turn at 30 even beside a down ladder");
            Check(!Has("expedition") && Has("delve"),"do not extend target on a new request at 30");
            map.mineLevel=121;Game1.timeOfDay=2200;
            Check(!Has("expedition") && Has("delve"),"earlier last start for the longer run");
            Game1.timeOfDay=1200;
            foreach(var op in new[]{"expedition","delve"}){
                int reserve=op=="expedition"?440:100;
                map.Opens=map.LastTile=0;Act(op);
                var run=View().GetProperty("run");
                Check(run.GetProperty("seconds").GetInt32()==(op=="expedition"?480:120),"report total duration for "+op);
                f.ElapseSeconds(reserve-5);f.Tick();
                Check(map.LastTile==173 && map.Opens==1,op+" can continue before exit reserve");f.Stop();
                map.Opens=map.LastTile=0;Act(op);
                f.ElapseSeconds(reserve);f.Tick();
                Check(map.LastTile==115 && map.Opens==1,op+" uses reserved time to leave");f.Stop();
            }
        }
        static void CombatPriority(){
            f=new Festivals();
            var a=Game1.player=new Farmer{UniqueMultiplayerID=9,TilePoint=new(10,10),StandingPixel=new(672,672)};
            var map=new MineShaft();
            Game1.IsMultiplayer=true;Game1.timeOfDay=1200;
            Visit(map,"DesertFestival");
            var pick=new Pickaxe();
            var blade=new MeleeWeapon();
            a.Items.AddRange(new Item[]{pick,blade});a.CurrentToolIndex=0;
            var far=new StardewValley.Monsters.Monster{TilePoint=new(12,10)};
            var close=new StardewValley.Monsters.Monster{TilePoint=new(8,11),OffsetX=30};
            map.characters.Add(far);map.characters.Add(close);
            map.Indices[(11,10)]=173;
            Act("delve");f.Tick();
            Check(map.Opens==0 && a.Casts==1 && a.CurrentTool==blade && a.FacingDirection==3,
                "defend against the reachable enemy before using a ladder, even when the first enemy has a nearer tile");
            a.UsingTool=false;close.Health=0;
            for(int i=0;i<14;i++)f.Tick();
            Check(map.Opens==1 && map.LastTile==173 && a.Casts==1,"descend once when only the distant enemy remains");
            f.Stop();a.CurrentToolIndex=0;map.Indices.Clear();map.LastTile=0;Booths.Move=-1;
            map.Boxes[(9,10)]=new StardewValley.Object{Stone=true};
            Act("delve");f.Tick();
            Check(a.CurrentTool==pick && a.Casts==2 && a.FacingDirection==3 && Booths.Move==-1,
                "keep mining in place instead of waiting for or chasing a distant enemy");
            close.Health=10;
            f.Tick();Check(a.CurrentTool==pick && a.Casts==2,"finish the native pick animation first");
            a.UsingTool=false;
            for(int i=0;i<14 && !a.UsingTool;i++)f.Tick();
            Check(a.CurrentTool==blade && a.Casts==3 && a.FacingDirection==3,"recheck melee range before the next pick");
            f.Stop();a.UsingTool=false;a.CurrentToolIndex=0;close.Health=0;map.Boxes.Clear();
            map.Indices[(7,10)]=173;
            Act("delve");f.Tick();
            Check(Booths.Move==3 && a.Casts==3,"continue toward an existing ladder away from the enemy");
            map.Indices[(10,9)]=173;a.Moving=true;Booths.Move=-1;f.Tick();
            Check(Booths.Move==-1 && map.LastTile==0,"wait for footing before taking the new adjacent ladder");
            a.Moving=false;f.Tick();
            Check(map.LastTile==173 && map.Opens==2,"prefer adjacent ladder to an old route while a monster is distant");
            f.Stop();map.LastTile=0;
            Act("guard");f.Tick();
            Check(f.Busy && map.LastTile==0 && a.Casts==3 && Booths.Move==-1,"guard holds position without mining or descending");
            f.Stop();map.Indices[(10,9)]=115;close.Health=10;
            Act("delve");a.health=45;f.Tick();
            Check(map.LastTile==115 && a.Casts==3,"an adjacent escape takes priority even during melee");
            a.health=100;map.LastTile=0;f.Stop();
            Act("delve");Game1.timeOfDay=2430;f.Tick();
            Check(map.LastTile==115 && a.Casts==3,"escape time takes priority over fighting or descending");
            Game1.timeOfDay=1200;f.Stop();

            void AtPickLimit(string op,int swings,bool nearby,int ladder){
                map.Indices.Clear();map.Indices[(10,9)]=115;map.LastTile=0;
                map.Boxes[(9,10)]=new StardewValley.Object{Stone=true};
                close.Health=0;a.CurrentToolIndex=0;
                int start=a.Casts;
                Act(op);
                for(int i=0;i<swings*14 && f.Busy && a.Casts<start+swings;i++){f.Tick();a.UsingTool=false;}
                Check(a.Casts==start+swings && map.LastTile==0,op+" reaches pick count "+swings);
                map.Indices[(11,10)]=173;
                if(nearby)close.Health=10;
                for(int i=0;i<14 && f.Busy && map.LastTile==0;i++)f.Tick();
                Check(a.Casts==start+swings && map.LastTile==ladder,op+" correct ladder at "+swings+" picks");
                f.Stop();
            }
            AtPickLimit("expedition",36,false,173);
            AtPickLimit("expedition",120,false,115);
            AtPickLimit("delve",36,true,115);
            map.Indices.Clear();map.Indices[(10,7)]=115;map.Boxes.Clear();Booths.Move=-1;
            close.TilePoint=new(11,10);close.OffsetX=0;close.Health=100;
            int prior=a.Casts;
            Act("expedition");
            for(int i=0;i<1100 && f.Busy && Booths.Move<0;i++){
                f.Tick();if(a.UsingTool)close.Health--;a.UsingTool=false;
            }
            Check(a.Casts==prior+72 && Booths.Move==0,"long run covers retreat but never exceeds its own attack budget");
            f.Stop();
        }
        static void DepotCases(){
            var a=Game1.player=new Farmer{UniqueMultiplayerID=1,TilePoint=new(10,11),FacingDirection=0};
            var farm=Game1.farm=new Farm{NameOrUniqueName="Farm"};
            Visit(farm,null);
            var tile=new Vector2(10,10);
            var chest=new Chest{QualifiedItemId="(BC)130",Location=farm,TileLocation=tile};
            chest.playerChest.Value=true;
            farm.Objects[tile]=chest;
            var salad=new StardewValley.Object{QualifiedItemId="(O)196",Stack=4};
            var quest=new StardewValley.Object{QualifiedItemId="(O)196",Stack=7};
            quest.questItem.Value=true;
            chest.Items.AddRange(new Item[]{salad,null,quest,new Pickaxe(),
                new StardewValley.Object{QualifiedItemId="(O)390",Stack=20},
                new StardewValley.Object{QualifiedItemId="(O)390",Stack=40}});
            farm.players.Add(new(10,11));
            farm.blocked.Add(new(10,9));
            farm.Tiles[(9,10)]="warp";
            var depot=Depot.Select(10,10);
            JsonElement Read()=>JsonSerializer.SerializeToElement(depot.Read());
            var view=Read();
            string stamp=view.GetProperty("stamp").GetString();
            Check(stamp.Length>0 && view.GetProperty("map").GetString()=="Farm" &&
                view.GetProperty("x").GetInt32()==10 && view.GetProperty("y").GetInt32()==10,
                "bind one regular farm chest");
            Check(view.GetProperty("stand").GetRawText()=="[11,10]" && view.GetProperty("stands").GetArrayLength()==2,
                "stand avoids active players, blocked tiles and touch actions");
            Check(view.GetProperty("items").GetArrayLength()==5 && view.GetProperty("capacity").GetInt32()==36 &&
                view.GetProperty("space").GetInt32()==31 && view.GetProperty("items")[1].GetProperty("slot").GetInt32()==2,
                "capacity counts occupied slots including tools and gaps");
            Check(view.GetProperty("stock").GetProperty("(O)196").GetInt32()==4 &&
                view.GetProperty("stock").GetProperty("(O)390").GetInt32()==60 &&
                !view.GetProperty("items")[1].GetProperty("safe").GetBoolean(),"aggregate only ordinary stock");
            farm.players.Add(new(11,10));
            Check(Read().GetProperty("stand").ValueKind==JsonValueKind.Null && Read().GetProperty("stands").GetArrayLength()==2,
                "standing slots survive the assistant's arrival");
            salad.Stack--;
            var updated=Read();
            Check(updated.GetProperty("stock").GetProperty("(O)196").GetInt32()==3 && updated.GetProperty("stamp").GetString()==stamp &&
                updated.GetProperty("items")[0].GetProperty("stamp").GetString()==view.GetProperty("items")[0].GetProperty("stamp").GetString(),
                "fresh counts retain the identities of unchanged objects");
            chest.mutex.Locked=true;
            Check(Depot.Select(10,10)==null && Read().GetProperty("locked").GetBoolean(),"report a locked chest without requesting the lock");
            chest.mutex.Locked=false;
            var facing=Depot.Select(90,40);
            Check(facing!=null && JsonSerializer.SerializeToElement(facing.Read()).GetProperty("stamp").GetString()!=stamp,
                "fresh grant for facing the same chest");
            a.FacingDirection=1;a.TilePoint=new(13,10);
            Check(Depot.Select(10,10)==null,"cannot remotely bind a chest");
            a.TilePoint=new(10,11);
            StardewModdingAPI.Context.IsMainPlayer=false;
            Check(Depot.Select(10,10)==null,"only host may select");
            StardewModdingAPI.Context.IsMainPlayer=true;
            StardewModdingAPI.Context.IsPlayerFree=false;
            Check(Depot.Select(10,10)==null,"no selection in a menu");
            StardewModdingAPI.Context.IsPlayerFree=true;
            chest.SpecialChestType=Chest.SpecialChestTypes.JunimoChest;
            Check(Depot.Select(10,10)==null,"no shared inventories");chest.SpecialChestType=Chest.SpecialChestTypes.None;
            chest.fridge.Value=true;Check(Depot.Select(10,10)==null,"no fridge");chest.fridge.Value=false;
            chest.giftbox.Value=true;Check(Depot.Select(10,10)==null,"no giftbox");chest.giftbox.Value=false;
            chest.GlobalInventoryId="linked";Check(Depot.Select(10,10)==null,"no global chest");chest.GlobalInventoryId=null;
            chest.playerChest.Value=false;Check(Depot.Select(10,10)==null,"no dungeon chest");chest.playerChest.Value=true;
            chest.QualifiedItemId="(BC)232";Check(Depot.Select(10,10)!=null,"stone chest accepted");
            farm.Objects[tile]=new Chest{QualifiedItemId="(BC)232",Location=farm,TileLocation=tile};
            ((Chest)farm.Objects[tile]).playerChest.Value=true;
            Check(depot.Read()==null,"replacing chest at same tile invalidates permission");
            farm.Objects[tile]=chest;
            Visit(new GameLocation{NameOrUniqueName="Town"},null);
            Check(Depot.Select(10,10)==null && facing.Read()!=null,"host may travel after granting access");
            Game1.farm=new Farm{NameOrUniqueName="Farm"};
            Check(facing.Read()==null,"different farm cannot inherit depot grant");
            Check(chest.Items.Count==6 && chest.Items[1]==null && salad.Stack==3 && quest.Stack==7 && !chest.mutex.Held,
                "inspection never moves or locks items");
        }
        static void EntranceCases(){
            f=new Festivals();
            Game1.IsMultiplayer=true;Game1.timeOfDay=1200;Game1.locationRequest=null;Game1.Fade=false;
            Game1.dialogueUp=Game1.eventUp=Game1.IsChatting=false;
            var a=Game1.player=new Farmer{UniqueMultiplayerID=9,TilePoint=new(3,4),StandingPixel=new(224,288)};
            var stairs=new StardewValley.Object{QualifiedItemId="(BC)71",Stack=29};
            var meal=new StardewValley.Object{QualifiedItemId="(O)196",Stack=5};
            a.Items.AddRange(new Item[]{new Pickaxe(),new MeleeWeapon(),stairs,meal});a.CurrentToolIndex=0;
            var room=new GameLocation{NameOrUniqueName="SkullCave"};
            Visit(room,"DesertFestival");Budget.Stairs=0;
            room.Tiles[(3,3)]="SkullDoor";
            Check(f.Read()!=null && Has("enterguard") && Has("enterdelve") && Has("enterexpedition"),"confirm entry before reaching a hostile first floor");
            Check(!Has("enterheal") && !Has("enterretreat") && !Has("expedition") && !Has("delve"),"only entry plans at the entrance");
            Check(Find("enterexpedition","座楼梯").ValueKind==JsonValueKind.Undefined && Find("enterexpedition","不放楼梯").ValueKind==JsonValueKind.Object,"zero stair allowance at entrance");
            var open=Find("enterdelve");
            Check(open.GetProperty("noSupplies").GetBoolean(),"machine-readable no consumables");
            Check(open.GetProperty("food").ValueKind==JsonValueKind.Null && open.GetProperty("stairs").ValueKind==JsonValueKind.Null,
                "no implicit food or stairs on the original button");
            var snack=new StardewValley.Object{QualifiedItemId="(O)403",Stack=3};
            a.Items.Add(snack);
            var option=Find("enterdelve","(O)403");
            var info=option.GetProperty("food");
            var routeReader=new Excursion();
            JsonElement Route()=>JsonSerializer.SerializeToElement(routeReader.Read(a));
            a.Items.Add(null);
            var route=Route();
            Check(route.GetProperty("freeToolbar").GetRawText()=="[5]" &&
                route.GetProperty("foods").GetArrayLength()==2 && route.GetProperty("canEat").GetBoolean() &&
                route.GetProperty("foods")[1].GetProperty("stamp").GetString()==info.GetProperty("stamp").GetString(),
                "route and real button identify the same stack, tools are occupied");
            a.team.NoFood=true;
            Check(!Route().GetProperty("canEat").GetBoolean() && Route().GetProperty("foods").GetArrayLength()==0 &&
                Find("enterdelve","(O)403").ValueKind==JsonValueKind.Undefined,"meal prohibition blocks preview and button");
            a.team.NoFood=false;
            a.Nausea=true;
            Check(!Route().GetProperty("canEat").GetBoolean(),"nausea blocks supply pickup");a.Nausea=false;
            snack.modData.Modified=true;
            Check(Route().GetProperty("foods").GetArrayLength()==1 &&
                Find("enterdelve","(O)403").ValueKind==JsonValueKind.Undefined,"skip modified food");
            snack.modData.Modified=false;
            a.Items.RemoveAt(5);
            Check(!option.GetProperty("noSupplies").GetBoolean() && option.GetProperty("stairs").ValueKind==JsonValueKind.Null &&
                info.GetProperty("slot").GetInt32()==4 && info.GetProperty("count").GetInt32()==3 &&
                info.GetProperty("id").GetString()=="(O)403" && info.GetProperty("limit").GetInt32()==2 &&
                !string.IsNullOrEmpty(info.GetProperty("stamp").GetString()),"bind each candidate stack and limit");
            Check(Find("enterguard","(O)196").GetProperty("food").GetProperty("limit").GetInt32()==1,
                "guard retains one serving");
            a.Items[4]=new StardewValley.Object{QualifiedItemId="(O)403",Stack=3};
            f.Run("festival.enterdelve",option);
            Check(!f.Busy && room.Opens==0 && Find("enterdelve","(O)403").GetProperty("food").GetProperty("stamp").GetString()!=
                info.GetProperty("stamp").GetString(),"replacing the stack invalidates the offer even when id and amount match");
            a.Items.RemoveAt(4);
            Utility.Day=null;
            Check(f.Read()==null,"locked door on a regular day");
            a.hasSkullKey=true;
            Check(f.Read()==null,"leave the first door unlock dialogue to the player");
            a.hasUnlockedSkullDoor=true;
            Check(Has("enterdelve"),"previously unlocked regular-day door");
            a.hasSkullKey=a.hasUnlockedSkullDoor=false;
            Utility.Day="DesertFestival";
            room.Tiles[(3,3)]="none";f.Run("festival.enterdelve",open);
            Check(!f.Busy && room.Opens==0 && !Has("enterdelve"),"only SkullDoor is eligible");
            room.Tiles[(3,3)]="SkullDoor";a.TilePoint=new(3,5);
            Check(!Has("enterdelve"),"stand beside the real entrance");a.TilePoint=new(3,4);
            room.Boxes[(3,3)]=new StardewValley.Object();Check(!Has("enterdelve"),"object covers door");room.Boxes.Clear();
            room.farmers.Add(new Farmer{StandingPixel=new(224,224)});
            Check(!Has("enterdelve"),"do not interact with another player at the door");room.farmers.RemoveAt(1);
            Game1.activeClickableMenu=new object();Check(!Has("enterguard"),"leave other menus alone");Game1.activeClickableMenu=null;
            Game1.timeOfDay=2200;Check(!Has("enterexpedition") && Has("enterdelve"),"entrance observes long-route cutoff");Game1.timeOfDay=1200;
            Budget.Stairs=5;
            var supplies=Find("enterexpedition","5 座楼梯");
            Check(Route().GetProperty("stairLimit").GetInt32()==5 && Route().GetProperty("stairs").GetProperty("stamp").GetString()==
                supplies.GetProperty("stairs").GetProperty("stamp").GetString(),"route mirrors staircase cap and identity");
            Check(supplies.ValueKind==JsonValueKind.Object && Find("enterexpedition","4 份").ValueKind==JsonValueKind.Object,"entry inherits food and stair limits");
            Check(!supplies.GetProperty("noSupplies").GetBoolean() && supplies.GetProperty("food").ValueKind==JsonValueKind.Null &&
                supplies.GetProperty("stairs").GetProperty("slot").GetInt32()==2 &&
                supplies.GetProperty("stairs").GetProperty("limit").GetInt32()==5 &&
                supplies.GetProperty("stairs").GetProperty("count").GetInt32()==29,"binding stair-only grants");
            int combinations=0;
            foreach(var action in View().GetProperty("actions").EnumerateArray())
            {
                if(action.GetProperty("op").GetString()!="festival.enterexpedition") continue;
                var args=action.GetProperty("args");
                if(args.GetProperty("food").ValueKind==JsonValueKind.Object && args.GetProperty("stairs").ValueKind==JsonValueKind.Object)
                    Check(args.GetProperty("food").GetProperty("limit").GetInt32()==4 &&
                        args.GetProperty("stairs").GetProperty("stamp").GetString()==supplies.GetProperty("stairs").GetProperty("stamp").GetString(),
                        "food and staircase confirmations stay independent");
                combinations++;
            }
            Check(combinations==4,"offer neither, food, stairs, and both");
            Budget.Stairs=4;f.Run("festival.enterexpedition",supplies);
            Check(!f.Busy && room.Opens==0,"revalidate the seat's stair limit");Budget.Stairs=5;
            a.health=49;f.Run("festival.enterdelve",open);Check(room.Opens==0,"low HP blocks a stale entry plan");a.health=100;
            room.Interact=()=>{Game1.activeClickableMenu=new DialogueBox();return true;};
            Act("enterdelve");f.Tick();
            Check(!f.Busy && room.Opens==1 && ((DialogueBox)Game1.activeClickableMenu).Clicks==0,"never accept or dismiss a native door dialogue");Game1.activeClickableMenu=null;
            room.Interact=()=>true;
            Act("enterguard");Check(!f.Busy && room.Opens==2,"no automatic retry when door starts no transfer");
            room.Interact=()=>{Game1.locationRequest=new(){Name="UndergroundMine121"};return true;};
            Act("enterdelve");Game1.Fade=true;f.Tick();
            Check(f.Busy && room.Opens==3 && a.Casts==0,"pending entrance never double-clicks");
            Game1.locationRequest.Name="UndergroundMine122";f.Tick();
            Check(!f.Busy && a.Casts==0,"changed transfer destination cancels entry");Game1.Fade=false;Game1.locationRequest=null;
            Act("enterdelve");Game1.activeClickableMenu=new object();f.Tick();
            Check(!f.Busy && a.Casts==0,"unexpected menu cancels a pending entrance");Game1.activeClickableMenu=null;Game1.locationRequest=null;
            Act("enterdelve");Game1.Fade=true;Booths.InputFree=false;f.Tick();Booths.InputFree=true;
            Check(!f.Busy && a.Casts==0,"manual takeover cancels the entrance");Game1.Fade=false;Game1.locationRequest=null;
            Act("enterdelve");f.Stop();
            var first=new MineShaft();first.characters.Add(new StardewValley.Monsters.Monster{TilePoint=new(4,4)});
            first.Indices[(3,3)]=115;Game1.locationRequest=null;Visit(first,"DesertFestival");f.Tick();
            Check(!f.Busy && a.Casts==0 && first.Opens==0,"stopped entry cannot resume on arrival");
            foreach(var op in new[]{"enterguard","enterdelve","enterexpedition"}){
                Visit(room,"DesertFestival");a.CurrentToolIndex=0;a.UsingTool=false;
                int count=a.Casts;
                Check(Act(op).Contains("已开始") && f.Busy,"confirmed "+op);
                Game1.currentLocation=null;Game1.Fade=true;
                Check(f.ExpectedMineChange(null),"expected mapless first-floor transition");f.Tick();
                Game1.locationRequest=null;Visit(first,"DesertFestival");
                Check(f.ExpectedMineChange(null),"verify exact first floor");f.Tick();
                Check(f.Busy && a.Casts==count,"no input before native fade ends");
                Game1.Fade=false;f.Tick();
                var run=View().GetProperty("run");
                Check(a.Casts==count+1 && a.CurrentTool==a.Items[1] && first.Opens==0,"first available tick defends against an entrance monster");
                Check(run.GetProperty("target").GetInt32()==(op=="enterexpedition"?30:op=="enterdelve"?4:1) &&
                    run.GetProperty("allowance").GetInt32()==0 && run.GetProperty("stairLimit").GetInt32()==0,"preserve the chosen target and no-spend plan");
                f.Stop();
            }
            Visit(room,"DesertFestival");a.CurrentToolIndex=0;a.UsingTool=false;
            f.Run("festival.enterexpedition",Find("enterexpedition","5 座楼梯"));
            Game1.locationRequest=null;Visit(first,"DesertFestival");f.Tick();
            Check(View().GetProperty("run").GetProperty("stairLimit").GetInt32()==5 && stairs.Stack==29 && meal.Stack==5,"entry carries the precise allowance without consuming supplies");
            f.Stop();Budget.Stairs=0;a.UsingTool=false;Game1.locationRequest=null;
            Visit(room,null);Check(f.Read()==null,"outside the desert festival no automatic entry");
        }
        static void MinePartners(){
            var a=new Farmer{Name="Miner",UniqueMultiplayerID=11,TilePoint=new(10,10),StandingPixel=new(672,672)};
            var b=new Farmer{Name="Cover",UniqueMultiplayerID=12,TilePoint=new(12,10),StandingPixel=new(800,672)};
            var map=new MineShaft();Game1.IsMultiplayer=true;Game1.timeOfDay=1200;
            var first=new Festivals {Partner=Actions.MinePartner};
            var second=new Festivals {Partner=Actions.MinePartner};
            void Active(Farmer who,Festivals controls){Game1.player=who;f=controls;}
            foreach(var who in new[]{a,b}){
                who.Items.AddRange(new Item[]{new Pickaxe(),new MeleeWeapon(),new StardewValley.Object{QualifiedItemId="(BC)71",Stack=2}});
                who.CurrentToolIndex=0;Game1.player=who;Visit(map,"DesertFestival");
            }
            Active(b,second);Check(!Has("cover"),"never offer an unregistered remote player");
            Actions.Local[11]=("p2",first,a);Actions.Local[12]=("p3",second,b);
            var choice=Find("cover","掩护 P2");
            Check(choice.ValueKind==JsonValueKind.Object && choice.GetProperty("coverSeat").GetString()=="p2","cover names the exact ally");
            var ownA=new Farmer{Name="Miner",UniqueMultiplayerID=11,health=59,maxHealth=130};
            Actions.Local[11]=("p2",first,ownA);
            var peer=View().GetProperty("allies")[0];
            Check(peer.GetProperty("health").GetInt32()==59 && peer.GetProperty("maxHealth").GetInt32()==130,
                  "other screens can see a full-health replica, read actual local farmer instead");
            ownA.health=0;Check(!Has("cover"),"ignore a knocked-out partner even if the replica looks fine");
            Actions.Local[11]=("p2",first,a);
            a.Online=false;f.Run("festival.cover",choice);Check(!f.Busy,"departed ally invalidates consent");a.Online=true;
            a.health=0;Check(!Has("cover"),"do not assist an unconscious player");a.health=100;
            a.TilePoint=new(40,10);Check(!Has("cover"),"do not chase distant teammates");a.TilePoint=new(10,10);
            a.currentLocation=new MineShaft{mineLevel=122};Check(!Has("cover"),"no cross-floor cover");a.currentLocation=map;
            Booths.Move=-1;Act("cover");f.Tick();
            Check(f.Busy && Booths.Move==3 && a.Casts==0 && b.Casts==0,"walk towards the confirmed player only");
            b.TilePoint=new(11,10);b.StandingPixel=new(736,672);f.Tick();
            map.characters.Add(new StardewValley.Monsters.Monster{TilePoint=new(8,10)});
            map.obstacles.UnionWith(new Point[]{new(9,10),new(7,10),new(8,9),new(8,11)});
            Booths.Move=-1;f.Tick();
            Check(f.Busy && Booths.Move==-1 && View().GetProperty("run").GetProperty("returning").ValueKind==JsonValueKind.Null,
                "stay beside the ally when a flying monster is behind walls");
            map.characters.Clear();map.obstacles.Clear();
            var enemy=new StardewValley.Monsters.Monster{TilePoint=new(11,11)};map.characters.Add(enemy);
            f.Tick();Check(b.CurrentTool is MeleeWeapon && b.UsingTool && b.Casts==1 && a.Casts==0,"cover interrupts its walk to defend");
            b.UsingTool=false;map.characters.Clear();a.Online=false;map.Indices[(11,9)]=115;
            for(int i=0;i<18 && f.Busy;i++)f.Tick();
            Check(map.LastTile==115 && !f.Busy && a.health==100 && a.CurrentTool is Pickaxe,"withdraw on lost partner without moving them");
            b.CurrentToolIndex=0;a.Online=true;map.Indices.Clear();map.Opens=0;
            Act("cover");Booths.InputFree=false;f.Tick();Booths.InputFree=true;
            Check(!f.Busy && map.Opens==0,"manual takeover releases cover without auto-exit");
            b.TilePoint=a.TilePoint;b.StandingPixel=a.StandingPixel;
            map.Boxes[(10,9)]=new StardewValley.Object{Stone=true};
            map.Boxes[(11,10)]=new StardewValley.Object{Stone=true};
            Active(a,first);Act("delve");f.Tick();Active(b,second);Act("delve");f.Tick();
            Check(a.UsingTool && b.UsingTool && a.FacingDirection!=b.FacingDirection,"two miners choose distinct nearby rocks");
            a.UsingTool=b.UsingTool=false;first.Stop();second.Stop();map.Boxes.Clear();
            Budget.Stairs=2;int placed=Utility.Placed;map.Tiles[(11,10)]="Stone";
            Active(a,first);
            Check(View().GetProperty("status").GetString().Contains("至少 27 层"),"plan accounts for available stair and distance limits");
            f.Run("festival.expedition",Find("expedition","座楼梯"));f.Tick();
            Active(b,second);f.Run("festival.expedition",Find("expedition","座楼梯"));f.Tick();
            Check(Utility.Placed==placed+1 && second.Busy && b.Items[2].Stack==2,"wait for the other miner's submitted staircase");
            map.Indices[(11,10)]=173;
            for(int i=0;i<10 && map.Opens==0;i++)f.Tick();
            Check(map.Opens==1 && map.LastTile==173 && Utility.Placed==placed+1,"reuse the teammate ladder without a second placement");
            first.Stop();second.Stop();Actions.Local.Clear();Budget.Stairs=0;
        }
        static void CavernBlocker(){
            var a=Game1.player=new Farmer{UniqueMultiplayerID=9,TilePoint=new(10,10),StandingPixel=new(672,672)};
            Game1.IsMultiplayer=true;Game1.timeOfDay=1200;
            a.Items.AddRange(new Item[]{new Pickaxe(),new MeleeWeapon()});a.CurrentToolIndex=0;
            var map=new MineShaft();Visit(map,"DesertFestival");f=new Festivals();
            var mummy=new StardewValley.Monsters.Mummy{TilePoint=new(11,10),Health=260};
            map.characters.Add(mummy);
            mummy.reviveTimer.Value=9000;
            map.Indices[(10,11)]=173;
            Act("expedition");f.Tick();
            Check(map.LastTile==173 && a.Casts==0,"a collapsed mummy has full health but cannot be hit");
            f.Stop();map.Indices.Clear();map.Opens=0;
            map.Indices[(10,8)]=115;map.tileBeneathLadder=new Vector2(10,9);
            Point[] exits={new(10,9),new(11,10),new(10,11),new(9,10)};
            foreach(var p in exits)map.obstacles.Add(p);
            Act("retreat");f.Tick();
            Check(f.Busy && a.Casts==0 && map.Opens==0,"briefly wait for a blocked exit while still defending");
            mummy.reviveTimer.Value=0;
            f.Tick();Check(a.Casts==1 && a.CurrentTool is MeleeWeapon,"defend as soon as the blocker revives");
            a.UsingTool=false;map.characters.Clear();map.obstacles.Clear();Booths.Move=-1;
            for(int i=0;i<50 && Booths.Move<0;i++)f.Tick();
            Check(f.Busy && Booths.Move==0,"recheck the exit from the current position");
            a.TilePoint=new(10,9);a.StandingPixel=new(672,608);f.Tick();
            Check(map.LastTile==115 && map.Opens==1,"take the upward ladder as soon as the path clears");f.Stop();
            a.TilePoint=new(10,10);a.StandingPixel=new(672,672);a.CurrentToolIndex=0;map.Opens=0;
            map.characters.Add(mummy);mummy.reviveTimer.Value=9000;
            foreach(var p in exits)map.obstacles.Add(p);
            Act("retreat");f.Tick();Booths.InputFree=false;f.Tick();Booths.InputFree=true;
            Check(!f.Busy && map.Opens==0,"manual input overrides the exit wait");
            Act("retreat");
            for(int i=0;i<950 && f.Busy;i++)f.Tick();
            Check(!f.Busy && map.Opens==0 && a.Casts==1,"a permanently blocked exit has a bounded wait");
        }
        static void RetreatPriority(){
            Farmer a=null;
            MineShaft map=null;
            StardewValley.Object salad=null;
            StardewValley.Monsters.Monster enemy=null;
            void At(int y){
                a.TilePoint=new(10,y);
                a.StandingPixel=new(672,y*64+32);
            }
            void Start(int exitY=8){
                f=new Festivals();
                a=Game1.player=new Farmer{UniqueMultiplayerID=9};
                At(10);
                salad=new StardewValley.Object{QualifiedItemId="(O)196",Stack=3};
                a.Items.AddRange(new Item[]{new Pickaxe(),new MeleeWeapon(),salad});
                a.CurrentToolIndex=0;
                map=new MineShaft();Visit(map,"DesertFestival");
                map.Indices[(10,exitY)]=115;map.tileBeneathLadder=new Vector2(10,exitY+1);
                enemy=new StardewValley.Monsters.Monster{TilePoint=new(11,10)};
                Game1.IsMultiplayer=true;Game1.timeOfDay=1200;Booths.Move=-1;
            }
            void Block(){
                map.characters.Add(enemy);
                foreach(var p in new Point[]{new(10,9),new(11,10),new(10,11),new(9,10)})
                    map.obstacles.Add(p);
            }
            void Feed(){
                Check(a.Meals==1 && a.isEating,"request exactly one authorized serving");
                a.isEating=false;salad.Stack--;a.health=90;
                for(int i=0;i<8;i++)f.Tick();
            }
            Start();map.Indices[(11,10)]=173;
            f.Run("festival.delve",Find("delve","普通"));a.health=60;f.Tick();Feed();f.Tick();
            Check(f.Busy && map.Opens==0 && Booths.Move==0 && a.Meals==1,
                "a meal cannot erase an unexplained hit or send the player deeper");
            Start(9);map.Indices[(11,10)]=173;a.health=60;
            f.Run("festival.delve",Find("delve","普通"));f.Tick();Feed();a.health=80;f.Tick();
            Check(map.LastTile==115,"compare new damage with the healed health reading");
            Start(9);a.health=60;f.Run("festival.delve",Find("delve","普通"));
            salad.QualifiedItemId="(O)403";f.Tick();f.Tick();
            Check(a.Meals==0 && map.LastTile==115,"even another permitted food cannot replace the approved item in place");
            Start(9);map.Boxes[(9,10)]=new StardewValley.Object{Stone=true};
            enemy.TilePoint=new(14,10);map.characters.Add(enemy);
            Act("delve");a.health=75;f.Tick();
            Check(map.LastTile==115 && a.Casts==0,"a distant monster does not explain a hit in melee");
            Start(9);map.characters.Add(enemy);
            f.Run("festival.delve",Find("delve","普通"));f.ElapseSeconds(119);a.health=55;f.Tick();
            Check(a.Meals==0 && map.LastTile==115 && a.Casts==0,"use the nearby exit before eating on a timed retreat");
            Start(9);map.characters.Add(enemy);
            f.Run("festival.delve",Find("delve","普通"));a.health=55;f.Tick();Feed();
            Check(map.Opens==0,"ordinary healing remains available before a retreat");
            a.health=45;Game1.timeOfDay=2430;Booths.InputFree=false;f.Tick();Booths.InputFree=true;f.Tick();
            Check(!f.Busy && map.Opens==0 && a.Meals==1,"manual input cancels before both eating and escaping");
            Start();Block();enemy.TilePoint=new(13,10);Act("retreat");f.Tick();
            map.obstacles.Clear();At(9);enemy.TilePoint=new(11,9);f.Tick();
            Check(map.LastTile==115 && a.Casts==0,"take a newly adjacent exit during a blocked-path delay");
            Start();Act("retreat");f.Tick();At(9);a.Moving=true;f.Tick();
            Check(map.Opens==0,"wait for stable footing before opening the exit");
            At(10);a.Moving=false;Booths.Move=-1;f.Tick();f.Tick();
            Check(f.Busy && Booths.Move==0 && map.Opens==0,"recover from a shove while stopping at the ladder");
            At(9);a.StandingPixel=new(672,633);Booths.Move=-1;map.characters.Add(enemy);f.Tick();
            Check(map.LastTile==115 && Booths.Move==-1,"an adjacent ladder needs no extra step to the tile center");
            Start();enemy.TilePoint=new(13,10);map.characters.Add(enemy);Act("retreat");
            for(int i=0;i<950 && f.Busy;i++){
                At(9);a.Moving=true;f.Tick();
                At(10);a.Moving=false;f.Tick();
            }
            Check(!f.Busy && map.Opens==0,"being shoved away before every exit attempt remains bounded");
            Start();Block();Act("retreat");
            for(int i=0;i<100;i++){f.Tick();a.UsingTool=false;}
            Check(f.Busy && a.Casts==4,"do not keep swinging at an unchanged target");
            a.health=75;f.Tick();
            Check(a.Casts==5 && a.CurrentTool is MeleeWeapon,"a fresh melee hit during a blocked retreat restores defense");
            for(int i=0;i<250 && f.Busy;i++){a.UsingTool=false;f.Tick();}
            Check(a.Casts==8,"repeated misses still stop the renewed defense");
            foreach(bool blocked in new[]{false,true}){
                Start(7);
                map.characters.Add(new StardewValley.Monsters.Mummy{TilePoint=new(10,9),reviveTimer={Value=9000}});
                Act("retreat");
                // 寻路时通行，原生移动时才受阻，连续两段超过 75 帧。
                for(int i=0;i<190 && f.Busy;i++)f.Tick();
                Check(f.Busy && map.Opens==0 && a.Casts==0,"retry a second temporary blockage without hitting a fallen mummy");
                if(blocked){
                    for(int i=0;i<1000 && f.Busy;i++)f.Tick();
                    Check(!f.Busy && map.Opens==0,"repeated short stalls share one finite wait budget");
                }else{
                    map.characters.Clear();At(9);f.Tick();At(8);f.Tick();
                    Check(map.LastTile==115,"open the exit once the moving blocker is gone");
                }
            }
        }
        static void Survival(){
            f=new Festivals();
            var pick=new Pickaxe();
            var blade=new MeleeWeapon();
            var salad=new StardewValley.Object{QualifiedItemId="(O)196",Stack=3};
            var a=Game1.player=new Farmer{UniqueMultiplayerID=9,TilePoint=new(10,10),StandingPixel=new(672,672)};
            var map=new MineShaft();
            Game1.IsMultiplayer=true;Game1.timeOfDay=1200;
            Visit(map,"DesertFestival");
            Check(View().GetProperty("rating").GetInt32()==a.team.calicoEggSkullCavernRating.Value+1,"mine HUD adds one");
            a.Items.AddRange(new Item[]{pick,blade,salad});a.CurrentToolIndex=0;
            var enemy=new StardewValley.Monsters.Monster{TilePoint=new(11,10)};
            map.characters.Add(enemy);
            Check(Has("guard") && Has("delve") && Has("retreat") && !Has("explore"),"opt in to defending against an existing threat");
            Check(!Has("heal"),"no healing at full health");
            var guard=Find("guard");a.Items[1]=new MeleeWeapon();f.Run("festival.guard",guard);
            Check(!f.Busy,"sword identity bound");a.Items[1]=blade;blade.Scythe=true;
            Check(!Has("guard") && !Has("delve"),"scythe is not a sword");blade.Scythe=false;
            blade.type.Value=1;Check(!Has("guard"),"dagger not offered");blade.type.Value=3;
            Act("guard");f.Tick();
            Check(a.CurrentTool==blade && a.FacingDirection==1 && a.Casts==1 && enemy.Health==10,"swing at nearest live monster, no direct damage");
            f.Tick();Check(a.Casts==1,"respect native animation");f.Stop();a.UsingTool=false;
            Act("guard");Booths.InputFree=false;f.Tick();Booths.InputFree=true;
            Check(!f.Busy && a.Casts==1,"manual override during combat");
            Act("guard");a.CurrentToolIndex=0;f.Tick();
            Check(!f.Busy && a.Casts==1,"manual tool change during combat");
            Act("delve");f.Tick();a.health=40;a.UsingTool=false;
            for(int i=0;i<20 && f.Busy;i++)f.Tick();
            Check(a.Meals==0 && salad.Stack==3,"default run never eats");f.Stop();a.UsingTool=false;
            map.characters.Clear();a.CurrentToolIndex=0;
            Check(Has("heal") && Has("retreat"),"survival controls still available at low health");
            var heal=Find("heal");salad.Stack--;f.Run("festival.heal",heal);
            Check(!f.Busy && a.Meals==0,"meal count changed");salad.Stack++;
            salad.Quality=1;Check(!Has("heal"),"no quality food");salad.Quality=0;
            salad.QualifiedItemId="(O)773";Check(!Has("heal"),"no elixir");salad.QualifiedItemId="(O)196";
            salad.questItem.Value=true;Check(!Has("heal"),"quest food");salad.questItem.Value=false;
            a.team.NoFood=true;Check(!Has("heal"),"honor no-food rule");a.team.NoFood=false;
            a.Nausea=true;Check(!Has("heal"),"honor nausea");a.Nausea=false;
            Act("heal");f.Tick();
            Check(a.Meals==1 && a.health==40 && salad.Stack==3 && a.isEating,"request native food, no forced benefit or consumption");
            for(int i=0;i<8;i++)f.Tick();
            Check(a.Meals==1,"only one meal while eating");a.isEating=false;salad.Stack--;a.health=90;
            for(int i=0;i<20 && f.Busy;i++)f.Tick();
            Check(!f.Busy && a.Meals==1,"complete only after game resolves meal");
            Act("heal");f.Tick();salad.Stack--;f.CancelMine("F7");
            string interrupted=View().GetProperty("status").GetString();
            Check(!f.Busy && interrupted.Contains("进食可能继续") && !interrupted.Contains("进食 0 份"),"an interrupted native meal may still resolve");
            a.isEating=false;f.Tick();Check(a.Meals==2,"no second meal after cancel");
            a.CurrentToolIndex=0;a.health=100;
            Game1.timeOfDay=2400;Check(!Has("delve") && Has("retreat"),"no starting a run at midnight");
            Game1.timeOfDay=1200;
            a.Items[1]=null;Check(!Has("delve") && Has("retreat"),"escape without a weapon");a.Items[1]=blade;
            a.health=60;
            var mealPlan=Find("delve","普通");
            Check(mealPlan.ValueKind==JsonValueKind.Object,"meal limit explicitly offered");
            f.Run("festival.delve",mealPlan);a.team.NoFood=true;f.Tick();
            Check(a.Meals==2,"no-food rule rechecked");a.team.NoFood=false;f.Stop();
            f.Run("festival.delve",Find("delve","普通"));a.Items[2]=new StardewValley.Object{QualifiedItemId="(O)196",Stack=salad.Stack};
            f.Tick();Check(a.Meals==2,"no identical replacement stack");f.Stop();a.Items[2]=salad;
            salad.Stack=4;f.Run("festival.delve",Find("delve","普通"));
            for(int n=0;n<2;n++){
                a.health=60;f.Tick();
                Check(a.isEating && a.Meals==n+3,"accepted meal "+n);
                a.isEating=false;a.health=90;salad.Stack--;
                for(int k=0;k<8;k++)f.Tick();
            }
            a.health=60;f.Tick();Check(a.Meals==4 && salad.Stack==2,"two meals total, no third serving");f.Stop();
            a.health=100;a.CurrentToolIndex=0;
            map.Indices[(10,9)]=115;
            var rock=map.Boxes[(11,10)]=new StardewValley.Object{Stone=true};
            int oldCasts=a.Casts;
            Act("delve");
            for(int i=0;i<600 && f.Busy;i++){f.Tick();a.UsingTool=false;}
            Check(!f.Busy && a.Casts==oldCasts+36 && map.LastTile==115,"36-pick budget and return");
            map.LastTile=0;
            Act("delve");Game1.timeOfDay=2430;f.Tick();
            Check(!f.Busy && map.LastTile==115 && a.Casts==oldCasts+36,"reserve midnight exit time");
            Game1.timeOfDay=1200;map.LastTile=0;
            Act("delve");a.health=50;f.Tick();
            Check(!f.Busy && map.LastTile==115,"low HP triggers an exit without consent to eat");
            a.health=100;map.LastTile=0;
            Act("delve");a.Stamina=22;f.Tick();a.Stamina=200;
            Check(!f.Busy && map.LastTile==115,"low energy exit");
            Act("delve");f.Tick();map.characters.Add(enemy);f.Tick();
            Check(a.CurrentTool==pick,"wait for pick before taking over");
            a.UsingTool=false;
            for(int i=0;i<15 && !a.UsingTool;i++)f.Tick();
            Check(a.CurrentTool==blade && a.UsingTool,"interrupt digging to defend");
            a.UsingTool=false;enemy.Health=0;
            for(int i=0;i<15 && !a.UsingTool;i++)f.Tick();
            Check(a.CurrentTool==pick && a.UsingTool,"resume with the same pick when safe");f.Stop();a.UsingTool=false;
            enemy.Health=50;map.Indices.Clear();
            oldCasts=a.Casts;Act("guard");
            for(int i=0;i<500 && f.Busy;i++){f.Tick();if(a.UsingTool)enemy.Health--;a.UsingTool=false;}
            Check(!f.Busy && a.Casts==oldCasts+24,"24 strikes including those covering retreat");
            enemy.TilePoint=new(11,11);enemy.OffsetX=14;
            oldCasts=a.Casts;Act("guard");f.Tick();Check(a.FacingDirection==1,"aim by bounding box on diagonals");
            for(int i=0;i<120 && f.Busy;i++){a.UsingTool=false;f.Tick();}
            Check(!f.Busy && a.Casts==oldCasts+4,"withdraw early on repeated misses");
            map.characters.Clear();a.CurrentToolIndex=0;map.Boxes.Clear();map.Indices[(10,9)]=115;
            DialogueBox exit=null;
            map.Interact=()=>{exit=Ask("ExitMine","Leave","Do");return true;};
            Act("retreat");f.Tick();
            Check(exit!=null && exit.Clicks==0,"open native mine exit first");
            Game1.activeClickableMenu=Ask("ExitMine","Leave","Do");f.Tick();
            Check(!f.Busy && ((DialogueBox)Game1.activeClickableMenu).Clicks==0,"do not answer a replacement exit");
            Game1.activeClickableMenu=null;Act("retreat");f.Tick();
            map.lastQuestionKey="Shaft";f.Tick();Check(exit.Clicks==0,"never answer shaft");f.Stop();
            Game1.activeClickableMenu=null;Act("retreat");f.Tick();exit.safetyTimer=5;f.Tick();
            Check(exit.Clicks==0 && f.Busy,"wait for dialogue safety timer");f.Stop();
            exit.safetyTimer=0;f.Tick();Check(exit.Clicks==0,"stop suppresses outstanding leave choice");
            Game1.activeClickableMenu=null;Act("retreat");f.Tick();f.Tick();f.Tick();
            Check(exit.Clicks==1 && exit.selectedResponse==0,"one native leave choice");
            Game1.activeClickableMenu=null;f.Stop();
            map.Interact=null;map.Indices[(11,10)]=173;
            map.LastTile=0;enemy.TilePoint=new(14,10);enemy.OffsetX=0;map.characters.Add(enemy);
            Act("delve");f.Tick();
            Check(map.LastTile==173,"take an adjacent ladder if the only monster is distant");f.Stop();
            a.health=100;map.LastTile=0;Act("delve");a.health=45;f.Tick();
            Check(map.LastTile==115,"prioritize escape over a down ladder at low health");f.Stop();
            a.health=100;map.characters.Clear();
            int opens=map.Opens;
            Act("delve");f.Tick();Check(map.Opens==opens+1,"delve uses the ladder");
            Game1.Fade=true;f.Tick();Check(f.Busy && map.Opens==opens+1,"no input during expected fade");
            Game1.currentLocation=null;Game1.locationRequest=new(){Name="UndergroundMine122"};
            Check(f.ExpectedMineChange(null),"co-op request in transit without a map");f.Tick();
            Check(f.Busy && map.Opens==opens+1,"wait without input during network transition");
            Game1.locationRequest.Name="UndergroundMine123";
            Check(!f.ExpectedMineChange(null),"reject unexpected transfer");Game1.locationRequest=null;
            Game1.Fade=false;Visit(new MineShaft{mineLevel=123},"DesertFestival");f.Tick();
            Check(!f.Busy,"wrong destination cancels run");
            Visit(map,"DesertFestival");Act("delve");f.Tick();Booths.InputFree=false;Game1.Fade=true;f.Tick();
            Check(!f.Busy,"manual takeover during descent");Booths.InputFree=true;Game1.Fade=false;
            Visit(map,"DesertFestival");Act("delve");f.Tick();f.Stop();
            Visit(new MineShaft{mineLevel=122},"DesertFestival");f.Tick();
            Check(!f.Busy,"stop cannot resume after descent");
            Visit(map,"DesertFestival");Act("delve");
            for(int i=1;i<=3;i++){
                int n=map.Opens;
                for(int t=0;t<10 && map.Opens==n;t++)f.Tick();
                Check(map.Opens==n+1,"single descent "+i);
                map=new MineShaft{mineLevel=121+i};
                map.Indices[(11,10)]=173;map.Indices[(10,9)]=115;
                Visit(map,"DesertFestival");
            }
            for(int i=0;i<10 && map.Opens==0;i++)f.Tick();
            Check(map.Opens==1 && map.LastTile==115 && !f.Busy,"three-floor cap and no retry on unverified exit");
            map.Indices.Clear();map.Indices[(49,10)]=115;Booths.Move=-1;
            Act("retreat");f.Tick();Check(f.Busy && Booths.Move==1,"do not strand the player beyond the search radius");
            f.Stop();map.Indices.Clear();map.Indices[(25,10)]=173;
            map.Boxes[(10,11)]=rock;Booths.Move=-1;Act("delve");f.Tick();
            Check(f.Busy && Booths.Move==1 && !a.UsingTool,"find an existing ladder across an explored room");
            f.Stop();
        }
        static void Cavern(){
            f=new Festivals();
            var pick=new Pickaxe();
            var a=Game1.player=new Farmer{UniqueMultiplayerID=8,TilePoint=new(10,10),StandingPixel=new(672,672)};
            var map=new MineShaft();
            Visit(map,"DesertFestival");
            string Status()=>View().GetProperty("status").GetString();
            var eggs=new Item{QualifiedItemId="(O)CalicoEgg",Stack=5};a.Items.Add(eggs);
            var order=new SpecialOrder();
            a.team.specialOrders.Add(order);a.team.acceptedSpecialOrderTypes.Add("DesertFestivalMarlon");
            Check(Status().Contains("50 枚") && Status().Contains("4/10"),"reward and progress");
            order.questState.Value=SpecialOrderStatus.Complete;
            a.team.specialOrders.Clear();
            eggs.Stack+=50;
            Check(Status().Contains("已完成") && Status().Contains("5 → 55"),"keep observed egg balance after order disappears");
            eggs.Stack=12;Check(Status().Contains("5 → 55"),"receipt never changes with later spending");
            Game1.dayOfMonth++;a.team.acceptedSpecialOrderTypes.Clear();
            Check(!Status().Contains("已完成"),"no old reward next day");
            var next=new SpecialOrder();a.team.specialOrders.Add(next);Status();
            next.questState.Value=SpecialOrderStatus.Failed;a.team.specialOrders.Clear();
            Check(Status().Contains("失败") && !Status().Contains("已完成"),"failed challenge not paid");
            var unfinished=new SpecialOrder();a.team.specialOrders.Add(unfinished);Status();
            a.team.specialOrders.Clear();Check(!Status().Contains("已完成"),"removed order alone is not completion");
            var full=new SpecialOrder();a.team.specialOrders.Add(full);Status();
            full.questState.Value=SpecialOrderStatus.Complete;full.unclaimedRewards[a.UniqueMultiplayerID]=true;
            Check(Status().Contains("等待") && !Status().Contains("→"),"wait for native reward");
            full.unclaimedRewards.Clear();
            Check(Status().Contains("核对") && !Status().Contains("→"),"no invented egg grant");
            a.team.specialOrders.Clear();

            Check(!Has("explore"),"pickaxe required");a.CurrentTool=pick;
            var rock=map.Boxes[(11,10)]=new StardewValley.Object{Stone=true};
            Check(Has("explore"),"pickaxe can search");
            var action=Find("explore");a.CurrentTool=new Pickaxe();f.Run("festival.explore",action);
            Check(!f.Busy,"stale pickaxe");a.CurrentTool=pick;
            a.Stamina=21;Check(!Has("explore"),"save stamina");a.Stamina=200;
            a.health=50;Check(!Has("explore"),"save health");a.health=100;
            a.Space=0;Check(!Has("explore"),"no bag space");a.Space=1;
            Game1.timeOfDay=2500;Check(!Has("explore"),"late night");Game1.timeOfDay=1200;
            var enemy=new StardewValley.Monsters.Monster{TilePoint=new(14,10)};
            map.characters.Add(enemy);Check(!Has("explore"),"nearby monster");
            map.characters.Clear();Act("explore");map.characters.Add(enemy);f.Tick();
            Check(!f.Busy && a.Casts==0 && Game1.activeClickableMenu==null,"abort on approach with no multiplayer pause");map.characters.Clear();
            Game1.IsMultiplayer=false;Act("explore");map.characters.Add(enemy);f.Tick();map.characters.Clear();
            Check(!f.Busy && Game1.activeClickableMenu is GameMenu,"open inventory to pause solo danger");Game1.activeClickableMenu=null;
            Act("explore");Booths.InputFree=false;map.characters.Add(enemy);f.Tick();map.characters.Clear();Booths.InputFree=true;
            Check(!f.Busy && Game1.activeClickableMenu==null,"no unexpected inventory when human takes control");
            Game1.IsMultiplayer=true;
            Act("explore");a.health--;f.Tick();Check(!f.Busy && a.Casts==0,"abort on damage");
            Act("explore");Game1.activeClickableMenu=new object();f.Tick();Game1.activeClickableMenu=null;
            Check(!f.Busy && a.Casts==0,"stop at menus");
            Act("explore");Booths.InputFree=false;f.Tick();Booths.InputFree=true;
            Check(!f.Busy && a.Casts==0,"player takes over before strike");
            Act("explore");rock.Stone=false;f.Tick();
            Check(!f.Busy && a.Casts==0,"stone changed");rock.Stone=true;
            Act("explore");for(int i=0;i<5;i++)f.Tick();
            Check(a.Casts==1 && a.FacingDirection==1 && a.UsingTool && a.Stamina==200 && map.Boxes.Count==1,"one native swing only");
            f.Stop();a.UsingTool=false;
            Act("explore");Game1.currentLocation=new MineShaft();f.Tick();
            Check(!f.Busy && a.Casts==1,"no floor hopping");Game1.currentLocation=map;
            map.Boxes.Clear();map.Indices[(10,11)]=174;
            Check(!Has("descend"),"never treat a shaft as stairs");
            map.Indices[(10,11)]=173;
            var down=Find("descend");Check(Has("descend") && !Has("explore"),"adjacent ladder");
            map.Indices[(10,11)]=174;f.Run("festival.descend",down);Check(map.Opens==0,"stale ladder");
            map.Indices[(10,11)]=173;Act("descend");Check(map.Opens==1,"one native ladder interaction");
            map.Indices.Clear();map.Indices[(12,10)]=173;
            map.Boxes[(10,11)]=rock;
            Act("explore");Booths.Move=-1;f.Tick();
            Check(f.Busy && Booths.Move==1 && a.Casts==1,"prefer open ladder over stone");
            a.TilePoint=new(11,10);a.StandingPixel=new(736,672);f.Tick();
            Check(!f.Busy && Has("descend") && map.Opens==1,"stop before using found stairs");
            Game1.IsMultiplayer=false;a.TilePoint=new(10,10);a.StandingPixel=new(672,672);
            Act("explore");a.TilePoint=new(11,10);a.StandingPixel=new(736,672);f.Tick();
            Check(!f.Busy && Game1.activeClickableMenu is GameMenu && Has("descend"),"hold at found ladder in solo inventory");
            var rest=(GameMenu)Game1.activeClickableMenu;
            var underMenu=Find("descend");
            rest.Ready=false;f.Run("festival.descend",underMenu);
            Check(map.Opens==1 && Game1.activeClickableMenu==rest,"never close inventory with held item");
            rest.Ready=true;rest.currentTab=2;Check(!Has("descend"),"other tab");rest.currentTab=0;
            Act("descend");Check(Game1.activeClickableMenu==null && map.Opens==2,"explicit descent closes the assistant inventory only");
            Game1.activeClickableMenu=new GameMenu();Check(!Has("descend"),"never touch player-opened menu");
            Game1.activeClickableMenu=null;Game1.IsMultiplayer=true;
            map.Indices.Clear();a.TilePoint=new(10,10);a.StandingPixel=new(672,672);
            int before=a.Casts;
            Act("explore");
            for(int i=0;i<250 && f.Busy;i++){f.Tick();a.UsingTool=false;}
            Check(!f.Busy && a.Casts==before+12 && Status().Contains("上限"),"12-swing limit on persistent rock");
            Act("explore");f.Tick();a.CurrentTool=null;a.UsingTool=false;f.Tick();
            Check(!f.Busy && a.Casts==before+13,"abort after tool change");
            a.CurrentTool=pick;Act("explore");f.Tick();
            for(int i=0;i<160;i++)f.Tick();
            Check(!f.Busy && a.Casts==before+14 && a.UsingTool,"never repeat a stuck swing");a.UsingTool=false;
            Act("explore");a.team.In=new Proposal();f.Tick();a.team.In=null;
            Check(!f.Busy && a.Casts==before+14,"player interaction interrupts mining");
            Act("explore");Utility.Day=null;f.Tick();Check(!f.Busy && f.Read()==null,"festival ended");
            Utility.Day="DesertFestival";map.mineLevel=100;Check(f.Read()==null,"no ordinary mine");
            MineReplan();
        }
        static void MineReplan(){
            Game1.IsMultiplayer=true;Game1.timeOfDay=1200;
            var a=Game1.player=new Farmer{UniqueMultiplayerID=8};
            a.Items.AddRange(new Item[]{new Pickaxe(),new MeleeWeapon()});a.CurrentToolIndex=0;
            void At(int x){a.TilePoint=new(x,10);a.StandingPixel=new(x*64+32,672);}
            MineShaft Start(string op){
                f=new Festivals();At(10);
                var m=new MineShaft();Visit(m,"DesertFestival");
                m.Indices[(10,9)]=115;
                m.Boxes[(12,10)]=new StardewValley.Object{Stone=true};
                Booths.Move=-1;Act(op);f.Tick();
                Check(f.Busy && Booths.Move==1 && a.Casts==0,"plan a short walk to a stone");
                return m;
            }
            foreach(string op in new[]{"delve","explore"}){
                var m=Start(op);
                At(11);a.Moving=true;f.Tick(); // 最后一步走完，停稳前被挤离目标。
                At(10);a.Moving=false;f.Tick();
                Check(f.Busy==(op=="delve") && a.Casts==0 && m.Opens==0,"lost adjacency preserves only an authorized retreat");
                f.Tick();
                Check(m.LastTile==(op=="delve"?115:0),"do not mine from a displaced position");
            }
            var map=Start("delve");
            map.Boxes.Clear();map.Indices[(11,10)]=173;map.Indices[(10,11)]=174;
            f.Tick();f.Tick();
            Check(map.Opens==1 && map.LastTile==173 && a.Casts==0,"teammate exposes stairs during a walk, never jump into a shaft");
            map=Start("explore");
            map.Indices[(10,11)]=173;f.Tick();f.Tick();
            Check(!f.Busy && Has("descend") && map.Opens==0 && a.Casts==0,"a new adjacent ladder ends single-floor search without clicking");
            map=Start("delve");
            map.Indices[(11,8)]=173;At(11);Booths.Move=-1;f.Tick();f.Tick();
            Check(f.Busy && Booths.Move==0 && map.Opens==0 && a.Casts==0,"fresh stairs elsewhere take priority before swinging after a walk");
            map=Start("delve");
            map.Boxes[(12,10)]=new StardewValley.Object{Stone=true};At(11);
            map.Indices[(11,9)]=115;f.Tick();f.Tick();
            Check(map.LastTile==115 && a.Casts==0,"never strike a replacement object");
            map=Start("delve");
            map.Boxes.Clear();map.Boxes[(10,12)]=new StardewValley.Object{Stone=true};
            Booths.Move=-1;f.Tick();f.Tick();
            Check(f.Busy && Booths.Move==2 && map.Opens==0,"replan once after a teammate mines the target");
            map.Boxes.Clear();map.Boxes[(12,10)]=new StardewValley.Object{Stone=true};
            f.Tick();f.Tick();
            Check(map.Opens==1 && map.LastTile==115 && a.Casts==0,"second lost target ends search and takes the authorized exit");
            map=Start("explore");
            map.Boxes.Clear();map.Indices[(10,11)]=173;
            map.characters.Add(new StardewValley.Monsters.Monster{TilePoint=new(11,10)});
            f.Tick();Check(!f.Busy && map.Opens==0 && a.Casts==0 && Game1.activeClickableMenu==null,"danger overrides replanning on a single floor");
            map=Start("delve");
            map.Boxes.Clear();map.Indices[(10,11)]=173;
            Booths.InputFree=false;f.Tick();Booths.InputFree=true;f.Tick();
            Check(!f.Busy && map.Opens==0 && a.Casts==0,"manual control suppresses reroute and retreat");
            f=new Festivals();At(10);map=new MineShaft();Visit(map,"DesertFestival");
            map.Indices[(12,10)]=115;Act("retreat");f.Tick();
            At(8);Booths.Move=-1;f.Tick();f.Tick();
            Check(f.Busy && Booths.Move==1 && map.Opens==0,"replan an obstructed return from the player's actual tile");
            At(6);f.Tick();Check(!f.Busy && map.Opens==0,"do not loop on a second obstruction");
        }
        static void MoreEvents(){
            f=new Festivals();
            var a=Game1.player=new Farmer{Name="A",UniqueMultiplayerID=1,TilePoint=new(10,10)};
            var map=new GameLocation();
            Visit(map,null);
            var e=Game1.CurrentEvent=new Event{id="summer11",playerControlSequenceID="luau"};
            map.Tiles[(10,11)]="LuauSoup";
            Act("pot");Check(e.Opens==1,"nearby pot");
            var food=new Item{Quality=2,Stack=3};
            a.Items.AddRange(new[]{food,new Item{IsRecipe=true},new Item{QualifiedItemId="(O)789"}});
            var menu=new ItemGrabMenu{context=e, inventory=new InventoryMenu(a.Items,0),behaviorFunction=e.clickToAddItemToLuauSoup};
            Game1.activeClickableMenu=menu;
            Check(!Has("soup"),"wrong filter");
            menu.inventory.highlightMethod=Utility.highlightLuauSoupItems;
            Check(View().GetProperty("actions").GetArrayLength()==1,"exclude quest item and recipe");
            var put=Find("soup");food.Quality=1;f.Run("festival.soup",put);
            Check(menu.Clicks==0,"quality changed");food.Quality=2;
            menu.heldItem=food;Check(!Has("soup"),"held item");menu.heldItem=null;
            menu.behaviorFunction+=e.clickToAddItemToLuauSoup;Check(!Has("soup"),"extra callback");menu.behaviorFunction=e.clickToAddItemToLuauSoup;
            menu.Notice=new DialogueBox();Game1.dialogueUp=true;
            Check(Act("soup").Contains("已投入") && menu.Clicks==1 && food.Stack==2 && !Has("pot"),"native one ingredient");
            Check(Has("next"),"continue the soup confirmation");
            var receipt=Find("next");Game1.activeClickableMenu=new DialogueBox();
            f.Run("festival.next",receipt);Check(!Has("next") && menu.Notice.Clicks==0,"never advance unrelated notice");
            Game1.dialogueUp=false;menu.Notice=null;
            Game1.activeClickableMenu=menu;Check(!Has("soup"),"already contributed");Game1.activeClickableMenu=null;
            e.Actor=new NPC{Name="Lewis",TilePoint=new(10,9)};
            StardewModdingAPI.Context.IsMainPlayer=false;Check(!Has("mayor"),"Luau host only");
            StardewModdingAPI.Context.IsMainPlayer=true;Act("mayor");Check(e.Opens==2,"talk to Lewis after soup");
            e.playerControlSequence=false;e.playerControlSequenceID=null;
            e.Actor=new NPC{Name="Governor"};
            Game1.activeClickableMenu=new DialogueBox{characterDialogue=new(){speaker=new(){Name="Governor"}}};
            Game1.dialogueUp=true;
            Check(Has("next") && !Has("leave") && View().GetProperty("status").GetString().Contains("品汤"),"follow tasting");
            e.playerControlSequenceID="luau";e.Actor=new NPC{Name="Lewis"};Check(!View().GetProperty("status").GetString().Contains("再找镇长"),"no stale mayor directions in cutscene");
            var verdict=new DialogueBox{text="Tasting result"};
            Game1.activeClickableMenu=verdict;
            Check(Has("next") && View().GetProperty("status").GetString().Contains("Tasting result"),"show native tasting notice");
            verdict.isQuestion=true;Check(!Has("next"),"no click on tasting choice");verdict.isQuestion=false;
            Act("next");Check(verdict.Clicks==1,"advance only the current tasting notice");
            verdict.text="Head home";View();View();
            Check(View().GetProperty("status").GetString().Contains("Tasting result\nHead home"),"departure cannot overwrite tasting result");
            Game1.CurrentEvent=null;Check(View().GetProperty("status").GetString().Contains("Tasting result"),"keep tasting on exit");
            Game1.dialogueUp=false;Game1.activeClickableMenu=null;
            var npc=new NPC{Name="Aster",TilePoint=new(10,9)};
            e=Game1.CurrentEvent=new Event{id="winter25",playerControlSequenceID="christmas",secretSantaRecipient=npc,Actor=npc};
            Check(View().GetProperty("status").GetString().Contains("Aster"),"recipient read from event");
            Act("recipient");Check(e.Opens==1,"adjacent recipient");
            var ask=Ask("secretSanta","Yes","No");Act("offer");Check(ask.Clicks==1,"open gift selection");
            Game1.activeClickableMenu=menu;menu.context=e;
            menu.inventory.highlightMethod=Utility.highlightSantaObjects;menu.behaviorFunction=e.chooseSecretSantaGift;
            var gift=Find("gift");e.secretSantaRecipient=new NPC{Name="Other"};f.Run("festival.gift",gift);
            Check(menu.Clicks==1,"recipient changed");e.secretSantaRecipient=npc;
            Check(Act("gift").Contains("已送出") && food.Stack==1 && menu.Clicks==2,"one gift");
            e.mySecretSanta=new NPC{Name="Secret"};Game1.dialogueUp=true;
            var giftBox=new DialogueBox{text="Gift notice"};Game1.activeClickableMenu=giftBox;
            Check(!Has("next") && !View().GetProperty("status").GetString().Contains("Secret"),"no early giver or generic click");
            e.playerControlSequence=false;e.playerControlSequenceID=null;e.doingSecretSanta=true;Game1.activeClickableMenu=null;
            Check(View().GetProperty("status").GetString().Contains("收礼"),"Winter Star cutscene");
            a.Items.Add(new(){QualifiedItemId="(O)336",Stack=5});
            Game1.activeClickableMenu=giftBox;
            var advance=Find("next");Check(Has("next") && View().GetProperty("status").GetString().Contains("×5"),"notice and actual inventory gain");
            giftBox.isQuestion=true;f.Run("festival.next",advance);Check(giftBox.Clicks==0,"do not confirm a changed question");
            giftBox.isQuestion=false;Act("next");Check(giftBox.Clicks==1,"one click on gift notice");
            Game1.activeClickableMenu=null;Game1.dialogueUp=false;e.playerControlSequenceID="christmas2";e.playerControlSequence=true;
            Check(View().GetProperty("status").GetString().Contains("×5") && !Has("gift"),"retain actual reward after cutscene");
            e=Game1.CurrentEvent=new Event{id="fall27",playerControlSequenceID="halloween"};
            Check(!View().GetProperty("status").GetString().Contains("×5"),"clear gifts after event");
            var chest=new Chest();chest.Items.Add(new Item{QualifiedItemId="(O)373"});map.Boxes[(33,13)]=chest;
            Game1.year=1;Check(!Has("chest") && View().GetProperty("status").GetString().Contains("33, 13"),"odd maze");
            a.StandingPixel=new(672,672);
            map.obstacles.Add(new(11,10));
            Check(Has("walk"),"walk available from outside the maze");
            Act("walk");f.Tick();Check(f.Busy && Booths.Move!=1 && Booths.Move!=-1 && !Has("walk"),"walk around wall");
            Booths.InputFree=false;f.Tick();Check(!f.Busy,"user input takes over");Booths.InputFree=true;
            Act("walk");Game1.activeClickableMenu=new object();f.Tick();Check(!f.Busy,"menu stops walking");Game1.activeClickableMenu=null;
            Act("walk");chest.playerChest.Value=true;f.Tick();Check(!f.Busy,"stop if chest changed");chest.playerChest.Value=false;
            Act("walk");for(int i=0;i<100;i++)f.Tick();Check(!f.Busy,"stop if blocked");
            Act("walk");a.TilePoint=new(33,14);f.Tick();Check(!f.Busy && e.Opens==0 && !Has("walk"),"stop before opening");
            a.TilePoint=new(10,10);
            map.obstacles.UnionWith(new Point[]{new(9,10),new(10,9),new(10,11)});
            Check(Act("walk").Contains("找不到") && !f.Busy,"no path does not start movement");
            map.obstacles.Clear();Act("walk");f.Stop();Booths.Move=-1;f.Tick();
            Check(!f.Busy && Booths.Move==-1,"no input after cancellation");
            a.TilePoint=new(33,14);var open=Find("chest");chest.playerChest.Value=true;f.Run("festival.chest",open);
            Check(e.Opens==0,"never open player chest");chest.playerChest.Value=false;
            a.Space=0;Check(!Has("chest"),"maze full bag");a.Space=1;Act("chest");Check(e.Opens==1,"open near maze chest");
            map.Boxes.Remove((33,13));Check(!View().GetProperty("status").GetString().Contains("背包已增加"),"do not assume a reward");
            a.Items.Add(new(){QualifiedItemId="(O)373"});
            Check(View().GetProperty("status").GetString().Contains("背包已增加"),"verified chest reward");
            Game1.year=2;a.TilePoint=new(62,16);map.Boxes[(63,16)]=chest;
            Check(!Has("chest"),"wrong maze reward");chest.Items[0].QualifiedItemId="(O)PrizeTicket";
            Act("chest");Check(e.Opens==2,"even maze ticket");
            e=Game1.CurrentEvent=new Event{id="summer28",playerControlSequenceID="jellies",Actor=new NPC{Name="Lewis",TilePoint=new(62,17)}};
            StardewModdingAPI.Context.IsMainPlayer=false;Check(!Has("mayor"),"host only");
            StardewModdingAPI.Context.IsMainPlayer=true;Act("mayor");Check(e.Opens==1,"open mayor dialogue only");
            Game1.activeClickableMenu=new DialogueBox{characterDialogue=new(){speaker=new(){Name="Lewis"}}};
            Game1.dialogueUp=true;Check(Has("next"),"mayor page");
            ((DialogueBox)Game1.activeClickableMenu).isQuestion=true;
            Check(!Has("next"),"never vote to start a show");
        }
        static void IceAwards()
        {
            f=new Festivals();
            var me=Game1.player=new Farmer{Name="P4",UniqueMultiplayerID=4,TilePoint=new(5,5)};
            Game1.activeClickableMenu=null;
            var e=Game1.CurrentEvent=new Event{id="winter8",playerControlSequenceID="iceFestival",
                Actor=new NPC{Name="Lewis",TilePoint=new(5,4)}};
            StardewModdingAPI.Context.IsMainPlayer=false;Check(!Has("mayor"),"ice start is host only");
            StardewModdingAPI.Context.IsMainPlayer=true;Act("mayor");Check(e.Opens==1,"ask to open ice ceremony");
            e.playerControlSequenceID="iceFishing";e.festivalTimer=3000;me.festivalScore=4;
            Check(!Has("mayor"),"no ice mayor while fishing");
            me.mailReceived.Add("Ice Festival");
            var prize=new Item{QualifiedItemId="(H)17"};
            var ok=new Slot(new Rectangle(10,20,24,24));
            var ice=new ItemGrabMenu{source=0,context=e,essential=true,inventory=new InventoryMenu(me.Items,0),
                reverseGrab=false,showReceivingMenu=true,okButton=ok,
                ItemsToGrabMenu=new InventoryMenu(new List<Item>{prize,new(){QualifiedItemId="(O)687"},
                    new(){QualifiedItemId="(O)691"},new(){QualifiedItemId="(O)703"}},1)};
            Game1.activeClickableMenu=ice;
            Check(!Has("prize"),"no award before ceremony");
            e.playerControlSequence=false;e.festivalTimer=0;
            Check(!Has("prize"),"no winners announced");
            e.Award(4);
            Check(!Has("prize") && !View().GetProperty("won").GetBoolean(),"below five the NPC wins even with top player score");
            me.festivalScore=5;e.Award(2);
            Check(!Has("prize") && !View().GetProperty("won").GetBoolean(),"other player won");
            e.Award(2,4);StardewModdingAPI.Context.IsMainPlayer=false;
            Check(View().GetProperty("won").GetBoolean() && Has("prize"),"tied winner can collect on own seat");
            ice.context=new Event();Check(!Has("prize"),"wrong event");ice.context=e;
            ice.essential=false;Check(!Has("prize"),"not essential");ice.essential=true;
            ice.source=ItemGrabMenu.source_gift;Check(!Has("prize"),"not an ice prize");ice.source=0;
            ice.inventory=new InventoryMenu(new List<Item>(),0);Check(!Has("prize"),"wrong player bag");ice.inventory=new InventoryMenu(me.Items,0);
            me.mailReceived.Clear();Check(!Has("prize"),"first prize has not been registered");me.mailReceived.Add("Ice Festival");
            me.Space=0;Check(!Has("prize"),"no room left");me.Space=1;
            me.team.In=new Proposal();Check(!Has("prize"),"proposal pending");me.team.In=null;
            Game1.Fade=true;Check(!Has("prize"),"ice ceremony transition");Game1.Fade=false;
            var pick=Find("prize");
            ice.ItemsToGrabMenu.actualInventory[0]=new Item{QualifiedItemId="(H)17"};
            f.Run("festival.prize",pick);Check(ice.Clicks==0,"ice prize replaced");ice.ItemsToGrabMenu.actualInventory[0]=prize;
            e.Award(2);f.Run("festival.prize",pick);Check(ice.Clicks==0,"stale winner");e.Award(2,4);
            Act("prize");f.Run("festival.prize",pick);
            Check(ice.Clicks==1 && me.Items[0]==prize && Has("prize"),"ice hat once, other prizes still pending");
            Check(!Has("finishPrize"),"no OK before all ice prizes collected");
            Act("prize");Act("prize");Act("prize");
            Check(ice.Clicks==4 && me.Items.Count==4 && !Has("prize"),"four ice stacks, each separately confirmed");
            Check(Has("finishPrize"),"confirm native OK after ice prizes");
            var finish=Find("finishPrize");
            ice.heldItem=prize;Check(!Has("finishPrize"),"ice held item");ice.heldItem=null;
            ice.Ready=false;Check(!Has("finishPrize"),"ice cannot close yet");ice.Ready=true;
            ice.Child=new object();Check(!Has("finishPrize"),"child on ice menu");ice.Child=null;
            ice.okButton=null;Check(!Has("finishPrize"),"no native OK button");ice.okButton=ok;
            ok.visible=false;Check(!Has("finishPrize"),"hidden ice OK button");ok.visible=true;
            ice.okButton=new Slot(new Rectangle(1,1,1,1));Check(!Has("finishPrize"),"OK overlaps a prize slot");ice.okButton=ok;
            ice.context=new Event();Check(!Has("finishPrize"),"do not close a different event");ice.context=e;
            e.Award(2);Check(!Has("finishPrize"),"do not close for another winner");e.Award(2,4);
            Booths.InputFree=false;Check(!Has("finishPrize"),"user input during awards");Booths.InputFree=true;
            ice.ItemsToGrabMenu.actualInventory[3]=prize;
            f.Run("festival.finishPrize",finish);Check(ice.Clicks==4,"stale OK when prize reappears");
            ice.ItemsToGrabMenu.actualInventory[3]=null;
            ice.Notice=new DialogueBox { characterDialogue=new(){speaker=new(){Name="Lewis"}} };
            Act("finishPrize");f.Run("festival.finishPrize",finish);
            Check(ice.Clicks==5 && Game1.activeClickableMenu==ice.Notice && me.Items.Count==4,"single native OK resumes ice dialogue");
            Game1.dialogueUp=true;
            Check(Has("next"),"advance ice ceremony");
            ((DialogueBox)Game1.activeClickableMenu).isQuestion=true;
            Check(!Has("next"),"ice questions stay manual");
            Game1.activeClickableMenu=null;Game1.dialogueUp=false;Game1.CurrentEvent=null;
            Check(View().GetProperty("lastResult").GetProperty("won").GetBoolean(),"retain ice result on exit");
            StardewModdingAPI.Context.IsMainPlayer=true;
        }
        public static int Run()
        {
            var a=Game1.player=new Farmer{Name="A",UniqueMultiplayerID=1,TilePoint=new(10,10),StandingPixel=new(672,672)};
            var b=new Farmer{Name="B",UniqueMultiplayerID=2,TilePoint=new(10,11)};
            Game1.currentLocation.farmers.AddRange(new[]{a,b});
            Check(f.Read()==null,"no festival");
            var e=Game1.CurrentEvent=new Event{id="spring24",playerControlSequenceID="flowerFestival"};
            var invite=Find("dance");
            Check(invite.GetRawText()==Find("dance").GetRawText(),"stable invitation");
            b.hidden.Value=true; Check(!Has("dance"),"hidden"); b.hidden.Value=false;
            b.dancePartner.Value=a; Check(!Has("dance"),"already paired"); b.dancePartner.Value=null;
            b.Online=false; Check(!Has("dance"),"offline"); b.Online=true;
            b.TilePoint=new(10,12); f.Run("festival.dance",invite);
            Check(b.Asks==0,"stale distance"); b.TilePoint=new(10,11);
            Game1.player=b; f.Run("festival.dance",invite); Check(a.Asks==0 && b.Asks==0,"wrong screen"); Game1.player=a;
            Act("dance"); f.Run("festival.dance",invite);
            Check(b.Asks==1 && a.team.Out==null && a.dancePartner.Value==null,"one local question only");
            Game1.activeClickableMenu=null;
            var proposal=a.team.In=new Proposal();
            proposal.sender.Value=b;proposal.receiver.Value=a;proposal.proposalType.Value=ProposalType.Dance;
            Act("accept");
            Check(!Has("dance") && proposal.response.Value==ProposalResponse.None,"no remote consent");
            a.team.In=null;a.team.Out=proposal;
            Check(!Has("dance"),"pending"); Check(!Has("leave"),"proposal blocks departure"); a.team.Out=null;
            Check(Has("leave"),"each player can ready up at the dance");
            a.dancePartner.Value=b;
            e.Actor=new NPC{Name="Lewis",TilePoint=new(10,8)};
            Check(!Has("mayor") && View().GetProperty("status").GetString().Contains("10, 8"),"find the mayor after pairing");
            e.Actor.TilePoint=new(10,9);
            StardewModdingAPI.Context.IsMainPlayer=false;Check(!Has("mayor"),"farmhand cannot open dance");
            StardewModdingAPI.Context.IsMainPlayer=true;
            a.team.Out=proposal;Check(!Has("mayor"),"pending proposal blocks mayor");a.team.Out=null;
            var mayor=Find("mayor");e.Actor.TilePoint=new(12,9);f.Run("festival.mayor",mayor);
            Check(e.Opens==0,"mayor moved");e.Actor.TilePoint=new(10,9);
            Act("mayor");Check(e.Opens==1 && a.dancePartner.Value==b,"mayor conversation preserves partner");
            var hello=new DialogueBox{characterDialogue=new(){speaker=new(){Name="Lewis"}}};
            Game1.activeClickableMenu=hello;Game1.dialogueUp=true;
            Check(Has("next"),"dance mayor greeting");
            hello.isQuestion=true;Check(!Has("next") && !Has("mayor"),"host confirms dance start in game");
            hello.isQuestion=false;hello.characterDialogue.speaker.Name="Other";Check(!Has("next"),"not the mayor");
            Game1.activeClickableMenu=null;Game1.dialogueUp=false;
            e.playerControlSequence=false;Check(!Has("mayor") && !Has("leave"),"watch dance without interference");
            a.dancePartner.Value=null;
            e=Game1.CurrentEvent=new Event{id="spring13",playerControlSequenceID="eggFestival"};
            var leave=Find("leave");
            e.playerControlSequenceID="eggHunt";f.Run("festival.leave",leave);
            Check(!Has("leave") && e.Leaves==0,"no leaving the egg hunt");
            e.festivalTimer=28500;a.festivalScore=3;
            Check(View().GetProperty("score").GetInt32()==3 && View().GetProperty("remainingMs").GetInt32()==28500,"native egg count and clock");
            e.festivalTimer=0;a.festivalScore=0;
            e.playerControlSequenceID="eggFestival";Act("leave");
            Check(e.Leaves==1,"one local ready request");
            e=Game1.CurrentEvent=new Event{id="fall16",playerControlSequenceID="fair"};
            var open=Find("open");
            a.team.grangeMutex.Locked=true; f.Run("festival.open",open);
            Check(e.Opens==0 && !Has("leave"),"someone else's lock");
            a.team.grangeMutex.Locked=false; Act("open"); Check(e.Opens==1,"native open");
            var stack=new Item{Stack=3,Quality=2};
            a.Items.AddRange(new[]{stack,new Item{IsRecipe=true},new Item{QualifiedItemId="(T)Rod"}});
            var menu=new StorageContainer(a); Game1.activeClickableMenu=menu;
            Check(!Has("put"),"lock required"); a.team.grangeMutex.Held=true;
            Check(View().GetProperty("actions").GetArrayLength()==2,"only stack and close");
            var put=Find("put");
            a.Items[0]=new Item{Stack=3,Quality=2}; f.Run("festival.put",put); Check(menu.Clicks==0,"identical replacement");
            a.Items[0]=stack; stack.Quality=4; f.Run("festival.put",put); Check(menu.Clicks==0,"quality change"); stack.Quality=2;
            Game1.oldKBState=new KeyboardState(Keys.LeftShift); Check(!Has("put"),"shift"); Game1.oldKBState=default;
            menu.heldItem=stack; Check(!Has("put"),"held item"); menu.heldItem=null;
            menu.ItemsToGrabMenu.actualInventory[1]=stack;Check(!Has("put"),"sync mismatch");menu.ItemsToGrabMenu.actualInventory[1]=null;
            Act("put");f.Run("festival.put",put);
            Check(stack.Stack==2 && menu.Clicks==2 && a.team.grangeDisplay[0]?.Stack==1 && menu.heldItem==null,"one from stack");
            e.grangeScore=15;Check(!Has("take") && !Has("put") && !Has("leave"),"judging");
            e.grangeJudged=true;Check(Has("take") && !Has("put"),"collect only after judging");
            e.grangeScore=-1000;e.grangeJudged=false;
            var take=Find("take"); Game1.activeClickableMenu=null; a.team.grangeMutex.Held=false;
            Check(!Has("leave"),"collect before leaving");
            a.team.grangeMutex.Held=true;Game1.activeClickableMenu=menu;stack.Stack=999;
            f.Run("festival.take",take); Check(menu.Clicks==2 && !Has("take"),"no room");
            stack.Stack=2; Act("take"); Check(stack.Stack==3 && a.team.grangeDisplay[0]==null && menu.Clicks==4,"merge back");
            menu.IgnoreSecond=true;Check(Act("put").Contains("未确认") && menu.heldItem!=null && !Has("put"),"partial move");
            menu.receiveLeftClick(0,0);menu.IgnoreSecond=false;menu.receiveLeftClick(0,0);
            Act("close");Check(Game1.activeClickableMenu==null,"close");
            a.team.grangeMutex.Held=false;
            e.grangeJudged=true;e.grangeScore=86; Check(View().GetProperty("score").GetInt32()==86,"native score");
            e.grangeScore=-100;a.festivalScore=17;var result=View();
            Check(result.GetProperty("score").GetInt32()==86 && result.GetProperty("tokens").GetInt32()==17,"settlement keeps actual score");
            Act("leave");Check(e.Leaves==1,"leave cleared");
            Game1.CurrentEvent=null;Check(View().GetProperty("phase").GetString()=="left","exit");
            e=Game1.CurrentEvent=new Event{id="winter8",playerControlSequenceID="iceFishing",festivalTimer=18000};
            Check(!Has("leave"),"no leaving ice fishing");
            a.festivalScore=0;
            var rod=new FishingRod();a.CurrentTool=rod;
            Check(!Has("cast"),"personal rod blocked");a.TemporaryItem=rod;
            Check(!Has("cast") && View().GetProperty("nearestHole").GetProperty("y").GetInt32()==12,"locate ice hole, reject bad aim");
            a.FacingDirection=2;
            var cast=Find("cast");
            a.Moving=true; Check(!Has("cast"),"moving"); a.Moving=false;
            a.Stamina=1; Check(!Has("cast"),"exhausted");a.Stamina=200;
            Game1.currentLocation.Fishable=false;f.Run("festival.cast",cast);
            Check(a.Casts==0,"nonfishable");Game1.currentLocation.Fishable=true;
            Game1.currentMinigame=new object();Check(f.Read()==null,"not the fair booth");Game1.currentMinigame=null;
            Act("cast");Check(f.Busy && a.Casts==1,"cast once");
            f.Tick();Check(rod.Hooks==0,"wait");
            rod.isNibbling=rod.isFishing=true;
            f.Tick();f.Tick();Check(rod.Hooks==1 && a.festivalScore==0,"one hook, no score injection");
            Game1.activeClickableMenu=new BobberBar();f.Tick();Check(Booths.Frames==1,"bar input");
            f.Stop(); f.Tick();Check(!f.Busy && Booths.Frames==1,"cancel");
            Act("reel");f.Tick();Check(Booths.Frames==2,"assist current bar");
            Game1.activeClickableMenu=new BobberBar();f.Tick();Check(!f.Busy && Booths.Frames==2,"menu replaced");
            Act("reel");a.TemporaryItem=new FishingRod();f.Tick();Check(!f.Busy && Booths.Frames==2,"rod changed");
            a.TemporaryItem=rod;Act("reel");Game1.CurrentEvent=null;f.Tick();
            Check(!f.Busy && Booths.Frames==2,"festival changed");Game1.CurrentEvent=e;Act("reel");
            e.festivalTimer=0;f.Tick();Check(!f.Busy && Booths.Frames==2,"timer expiry");
            Game1.activeClickableMenu=null; a.festivalScore=1;
            Check(View().GetProperty("score").GetInt32()==1 && !Has("cast"),"festival count after timer");
            var awards=new DialogueBox { characterDialogue=new(){speaker=new Farmer{Name="Lewis"}},text="winner" };
            Game1.activeClickableMenu=awards;View();View();
            awards.text="";View();awards.text="prize";a.festivalScore=0;
            Check(View().GetProperty("announcement").GetString()=="winner\nprize","keep both announcements once");
            Game1.CurrentEvent=null; Check(View().GetProperty("lastResult").GetProperty("score").GetInt32()==1,"retained result");
            Check(View().GetProperty("status").GetString().Contains("winner"),"keep announcement after leaving");
            IceAwards();
            FestivalDays();
            FishingTakeover();
            Challenges();
            Cavern();
            Survival();
            CombatPriority();
            Expedition();
            ExpeditionStairs();
            CavernBlocker();
            RetreatPriority();
            MinePartners();
            DepotCases();
            EntranceCases();
            MoreEvents();
            FairStalls();
            return checks;
        }
    }
}
'@

$tests = [Microsoft.CodeAnalysis.CSharp.CSharpSyntaxTree]::ParseText($fixture+$NativeCases)
$mock = [Microsoft.CodeAnalysis.CSharp.CSharpCompilation]::Create('FestivalsOffline',
    [Microsoft.CodeAnalysis.SyntaxTree[]]@($src[0],$src[1],$src[2],$src[3],$src[4],$src[5],$src[6],$src[7],$src[8],$src[9],$tests),[Microsoft.CodeAnalysis.MetadataReference[]]$refs[0..9],$options)
$buffer = [IO.MemoryStream]::new()
$result = $mock.Emit($buffer)
if (!$result.Success) {
    $result.Diagnostics | ForEach-Object { $_.ToString() }
    throw 'Festivals offline test compilation failed'
}
[void][Reflection.Assembly]::LoadFrom((Join-Path $Game 'MonoGame.Framework.dll'))
$cases = [Reflection.Assembly]::Load($buffer.ToArray()).GetType('StardewBridge.FestivalChecks')
if($NativeCases) { Write-Output "$($cases::Native()) native festival checks passed." }
else { Write-Output "$($cases::Run()) festival checks passed." }
