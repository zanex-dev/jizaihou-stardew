param([string]$Game = "${env:ProgramFiles(x86)}\Steam\steamapps\common\Stardew Valley")
$ErrorActionPreference = 'Stop'
$trees = foreach ($name in 'Budget.cs','Seats.cs','House.cs','Delivery.cs') {
    $path = Join-Path $PSScriptRoot $name
    [Microsoft.CodeAnalysis.CSharp.CSharpSyntaxTree]::ParseText(
        [IO.File]::ReadAllText($path), [Microsoft.CodeAnalysis.CSharp.CSharpParseOptions]::Default, $path)
}
$refs = foreach ($name in 'System.Private.CoreLib','netstandard','mscorlib','System.Runtime',
    'System.Collections','System.ObjectModel','System.Text.Json','System.Memory','System.Xml.ReaderWriter','System.Private.Xml',
    'MonoGame.Framework','Stardew Valley','StardewValley.GameData','StardewModdingAPI',
    'smapi-internal\SMAPI.Toolkit.CoreInterfaces') {
    [Microsoft.CodeAnalysis.MetadataReference]::CreateFromFile((Join-Path $Game "$name.dll"))
}
$options = [Microsoft.CodeAnalysis.CSharp.CSharpCompilationOptions]::new(
    [Microsoft.CodeAnalysis.OutputKind]::DynamicallyLinkedLibrary)
$build = [Microsoft.CodeAnalysis.CSharp.CSharpCompilation]::Create('HomeCheck',
    [Microsoft.CodeAnalysis.SyntaxTree[]]$trees,[Microsoft.CodeAnalysis.MetadataReference[]]$refs,$options)
$result = $build.Emit([IO.Stream]::Null)
$result.Diagnostics | Where-Object Severity -ne 'Hidden' | ForEach-Object { $_.ToString() }
if (!$result.Success) { throw 'House / Delivery compilation failed' }
Write-Output 'House and Delivery compiled against installed game and SMAPI.'

# 仅以替身推进游戏状态。真实游戏 DLL 只在上一步作为编译引用。
$fixture = @'
using System;
using System.Collections.Generic;
using System.Text.Json;
using Microsoft.Xna.Framework;
using StardewValley;
using StardewValley.Menus;
using StardewValley.Locations;

namespace Microsoft.Xna.Framework
{
    public record struct Vector2(int X,int Y);
    public record struct Rectangle(int X,int Y,int Width,int Height)
    {
        public int Left => X; public int Top => Y; public int Right => X + Width; public int Bottom => Y + Height;
        public bool Intersects(Rectangle b) => Left < b.Right && Right > b.Left && Top < b.Bottom && Bottom > b.Top;
    }
}
namespace StardewModdingAPI
{
    public interface IModHelper { T ReadConfig<T>(); }
    public static class Context { public static bool IsWorldReady=true, IsPlayerFree=true, IsMainPlayer=true, IsSplitScreen=true; }
}
namespace StardewValley
{
    public class Field<T> { public T Value; }
    public enum ProposalType { Gift }
    public enum ProposalResponse { None, Accepted, Rejected }
    public class Proposal { public Field<bool> canceled=new(); public Field<ProposalResponse> response=new(); }
    public class Team
    {
        public Proposal Out;
        public Proposal GetOutgoingProposal()=>Out;
        public Proposal GetIncomingProposal()=>null;
        public void SendProposal(Farmer to, ProposalType kind, Item gift)
        {
            if (gift.Stack!=1 || Out!=null) throw new Exception("unexpected proposal");
            Out=new Proposal();
        }
    }
    public class Item
    {
        public string QualifiedItemId="(O)24", DisplayName="防风草";
        public int Quality=2, Stack=1;
    }
    public class Object:Item
    {
        public Field<bool> questItem=new();
        public bool canBeGivenAsGift()=>true;
        public Item getOne()=>new Object{QualifiedItemId=QualifiedItemId,Quality=Quality};
        public Rectangle GetBoundingBox()=>new(64,64,64,64);
    }
    public class Farmer
    {
        public string Name="屋主";
        public int HouseUpgradeLevel=2, Money=300, CurrentToolIndex;
        public long UniqueMultiplayerID=998877665544332211;
        public bool IsLocalPlayer=true, Full;
        public HashSet<string> mailReceived=new();
        public Team team=new();
        public GameLocation currentLocation;
        public Vector2 TilePoint;
        public Field<bool> hidden=new();
        public List<Item> Items=new();
        public Item TemporaryItem;
        public Object ActiveObject=>Items[CurrentToolIndex] as Object;
        public bool isActive()=>true;
        public bool isRidingHorse()=>false;
        public bool couldInventoryAcceptThisItem(string id,int amount,int quality)=>!Full;
    }
    public enum CollisionMask { All,None }
    public class GameLocation
    {
        public string NameOrUniqueName="FarmHouse";
        public List<Farmer> farmers=new();
        public List<Object> furniture=new();
        public bool Block;
        public Farmer isTileOccupiedByFarmer(Vector2 tile)=>null;
        public bool IsTileOccupiedBy(Vector2 tile,CollisionMask a,CollisionMask b,bool c)=>Block;
    }
    public class HouseRenovation
    {
        public GameLocation location;
        public int Price=100;
        public string Name="room",RoomId="room",DisplayName="增设房间",animationType="Build";
        public string getDescription()=>"一间新房";
        public List<List<Rectangle>> renovationBounds=new(){new(){new(1,1,3,3)}};
        public Func<HouseRenovation,int,bool> validate=(p,i)=>true;
        public static List<HouseRenovation> Available=new();
        public static List<HouseRenovation> GetAvailableRenovations()=>Available;
    }
    public class Date { public int TotalDays=4; }
    public class Clock { public TimeSpan TotalGameTime; }
    public static class Game1
    {
        public static bool globalFade;
        public static object CurrentEvent;
        public static Clock currentGameTime=new();
        public static Date Date=new();
        public static Farmer player=new();
        public static Farmer MasterPlayer=new(){Name="Host"};
        public static Farmer[] getOnlineFarmers()=>new[]{player};
        public static Menu activeClickableMenu;
        public static GameLocation currentLocation;
    }
}
namespace StardewValley.Locations { public class FarmHouse:GameLocation { public long OwnerId; } }
namespace StardewValley.Menus
{
    public class Menu { public virtual bool readyToClose()=>true; }
    public class ShopMenu:Menu
    {
        public string ShopId="HouseRenovations"; public Item heldItem;
        public List<HouseRenovation> forSale=HouseRenovation.Available;
    }
    public class RenovateMenu:Menu
    {
        protected HouseRenovation _renovation;
        protected int _selectedIndex=-1, _animatingIndex=-1;
        public override bool readyToClose()=>_animatingIndex<0;
        public RenovateMenu(HouseRenovation plan) { _renovation=plan; Game1.currentLocation=plan.location; }
        public void CompleteRenovation(int area)
        {
            if (_renovation.validate?.Invoke(_renovation,area)==false) return;
            Game1.player.Money-=_renovation.Price;
            _animatingIndex=_selectedIndex;
        }
        public void SetupForReturn()=>Game1.activeClickableMenu=null;
    }
    public class PendingProposalDialog:Menu {}
}

namespace StardewBridge
{
    public static class HomeCases
    {
        static void Require(bool condition,string message) { if (!condition) throw new Exception(message); }
        static JsonElement Data(object o)=>JsonSerializer.SerializeToElement(o);
        static JsonElement Action(object o,string op)
        {
            foreach (var a in Data(o).GetProperty("actions").EnumerateArray())
                if (a.GetProperty("op").GetString()==op && a.GetProperty("confirm").GetBoolean())
                    return a.GetProperty("args");
            return default;
        }
        static bool Empty(object o)=>Data(o).GetProperty("actions").GetArrayLength()==0;
        static string Status()=>Data(Delivery.Read()).GetProperty("status").GetString();
        static string Phase()=>Data(Delivery.Read()).GetProperty("phase").GetString();
        public static void Run()
        {
            var me=Game1.player;
            var home=new FarmHouse();
            var plan=new HouseRenovation{location=home};
            HouseRenovation.Available.Add(plan);
            Game1.activeClickableMenu=new ShopMenu();
            Require(Empty(House.Read()),"wrong owner");
            home.OwnerId=me.UniqueMultiplayerID;
            me.HouseUpgradeLevel=1;
            Require(Empty(House.Read()),"upgrade gate");
            me.HouseUpgradeLevel=2;
            var preview=Action(House.Read(),"house.preview");
            me.Name="Codex";
            StardewModdingAPI.Context.IsMainPlayer=false;
            Require(Empty(House.Read()) && Data(House.Read()).GetProperty("status").GetString().Contains("上限"),"no paid preview");
            Require(House.Run("house.preview",preview).Contains("上限") && Game1.activeClickableMenu is ShopMenu && me.Money==300,"old preview blocked");
            plan.Price=-50;
            Require(Action(House.Read(),"house.preview").GetProperty("cost").GetInt32()==0,"free first removal");
            me.mailReceived.Add("FirstPurchase_room");
            Require(Action(House.Read(),"house.preview").GetProperty("cost").GetInt32()==-50,"refund allowed");
            plan.Price=100;
            StardewModdingAPI.Context.IsMainPlayer=true;
            Require(House.Run("house.preview",preview).Contains("布局") && me.Money==300,"preview");
            var submit=Action(House.Read(),"house.confirm");
            StardewModdingAPI.Context.IsMainPlayer=false;
            Require(Action(House.Read(),"house.confirm").ValueKind==JsonValueKind.Undefined,"no over-budget confirmation");
            Require(House.Run("house.confirm",submit).Contains("上限") && me.Money==300,"old confirmation blocked");
            Require(House.Run("house.cancel",Action(House.Read(),"house.cancel")).Contains("退出") && me.Money==300,"exit over-budget preview");
            StardewModdingAPI.Context.IsMainPlayer=true;
            me.Name="屋主";
            Game1.activeClickableMenu=new ShopMenu();
            Require(House.Run("house.confirm",submit).Contains("变化") && me.Money==300,"confirmation rejected in shop");
            House.Run("house.preview",Action(House.Read(),"house.preview"));
            submit=Action(House.Read(),"house.confirm");
            me.Money-=1;
            Require(House.Run("house.confirm",submit).Contains("变化") && me.Money==299,"stale quote");
            me.Money++;
            home.furniture.Add(new StardewValley.Object());
            Require(House.Run("house.confirm",submit).Contains("家具") && me.Money==300,"furniture");
            home.furniture.Clear();
            home.Block=true;
            Require(House.Run("house.confirm",submit).Contains("占用"),"obstruction");
            home.Block=false;
            plan.validate=(p,i)=>false;
            Require(House.Run("house.confirm",submit).Contains("未确认") && me.Money==300,"native refusal");
            House.Run("house.cancel",Action(House.Read(),"house.cancel"));
            Require(Game1.activeClickableMenu==null && me.Money==300,"cancel");
            Game1.activeClickableMenu=new ShopMenu();
            plan.validate=(p,i)=>true;
            House.Run("house.preview",Action(House.Read(),"house.preview"));
            submit=Action(House.Read(),"house.confirm");
            Require(House.Run("house.confirm",submit).Contains("受理") && me.Money==200,"confirmed");
            House.Run("house.confirm",submit);
            Require(me.Money==200,"no duplicate cost");

            Game1.activeClickableMenu=null;
            me.currentLocation=home;
            var other=new Farmer{Name="朋友",UniqueMultiplayerID=7,currentLocation=home,TilePoint=new(2,0)};
            home.farmers.AddRange(new[]{me,other});
            var food=new StardewValley.Object{Stack=3};
            me.Items.Add(null); me.Items.Add(food);
            Require(Empty(Delivery.Read()),"too far");
            other.TilePoint=new(1,0);
            other.Full=true;
            Require(Empty(Delivery.Read()),"full");
            other.Full=false;
            food.questItem.Value=true;
            Require(Empty(Delivery.Read()),"quest item");
            food.questItem.Value=false;
            StardewModdingAPI.Context.IsWorldReady=false;
            Require(Phase()=="unavailable","not in game");
            StardewModdingAPI.Context.IsWorldReady=true;
            Require(Phase()=="idle","available");
            var offer=Action(Delivery.Read(),"delivery.offer");
            food.Stack=4;
            Delivery.Run("delivery.offer",offer);
            Require(me.team.Out==null,"stale slot");
            food.Stack=3;
            Delivery.Run("delivery.offer",offer);
            Require(me.team.Out!=null && food.Stack==3 && other.Items.Count==0 && Empty(Delivery.Read()),"proposal only");
            Require(Phase()=="waiting","awaiting answer");
            me.team.Out.response.Value=ProposalResponse.Rejected;
            me.team.Out=null; Game1.activeClickableMenu=null;
            Delivery.Tick();
            Require(Status().Contains("拒收") && food.Stack==3 && other.Items.Count==0,"declined");
            Require(Phase()=="declined","declined phase");
            Require(me.CurrentToolIndex==0,"restore previous slot");
            Delivery.Run("delivery.offer",offer);
            me.team.Out.response.Value=ProposalResponse.Accepted;
            me.team.Out=null; Game1.activeClickableMenu=null;
            Delivery.Tick();
            Require(!Status().Contains("已收下"),"no premature success");
            Require(Phase()=="waiting","wait for inventory");
            food.Stack--; other.Items.Add(food.getOne());
            Delivery.Tick();
            Require(Status().Contains("已收下") && food.Stack==2 && other.Items.Count==1,"both inventories");
            Require(Phase()=="accepted","accepted phase");
            Delivery.Run("delivery.offer",Action(Delivery.Read(),"delivery.offer"));
            me.team.Out.response.Value=ProposalResponse.Accepted;
            me.team.Out=null; Game1.activeClickableMenu=null;
            Delivery.Tick();
            Game1.currentGameTime.TotalGameTime=TimeSpan.FromSeconds(4);
            Delivery.Tick();
            Require(Status().Contains("尚未核实"),"missing inventory delta");
            Require(Phase()=="unknown","unverified phase");
            Delivery.Reset();
            Require(!Status().Contains("尚未核实"),"reset");
            Require(Phase()=="idle","reset phase");
        }
    }
}
'@
$suite = @($trees) + [Microsoft.CodeAnalysis.CSharp.CSharpSyntaxTree]::ParseText($fixture)
$mock = [Microsoft.CodeAnalysis.CSharp.CSharpCompilation]::Create('HomeOffline',
    [Microsoft.CodeAnalysis.SyntaxTree[]]$suite,[Microsoft.CodeAnalysis.MetadataReference[]]$refs[0..9],$options)
$buffer = [IO.MemoryStream]::new()
$result = $mock.Emit($buffer)
if (!$result.Success) {
    $result.Diagnostics | ForEach-Object { $_.ToString() }
    throw 'Home offline cases failed to compile'
}
$cases = [Reflection.Assembly]::Load($buffer.ToArray()).GetType('StardewBridge.HomeCases')
$cases::Run()
Write-Output 'Offline checks passed for owner, cost, obstructions, native confirmation, consent and inventory sync.'
