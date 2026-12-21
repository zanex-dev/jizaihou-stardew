param([string]$Game = "${env:ProgramFiles(x86)}\Steam\steamapps\common\Stardew Valley")
$ErrorActionPreference = 'Stop'
# 聊天、界面、操作和时间都只使用内存样本。真实引用只用于编译。
$cases=@'
using System;
using System.Collections.Generic;
using System.Linq;
using System.Text.Json;
using Microsoft.Xna.Framework;
using StardewValley;
using StardewValley.Menus;
using StardewValley.Locations;
using StardewValley.Objects;
using StardewValley.Tools;
using StardewModdingAPI;
namespace StardewModdingAPI {
    static class Context {
        public static int ScreenId=1;
        public static bool IsWorldReady=true,IsSplitScreen=true,IsPlayerFree=true,IsMainPlayer;
    }
}
namespace StardewValley.Menus {
    class ChatMessage {
        public int color;
        public string message;
        public static string makeMessagePlaintext(string message,bool includeEmoji)=>message;
    }
    class ChatBox {
        public const int chatMessage=0,privateMessage=3,userNotificationMessage=2,errorMessage=1;
        public List<ChatMessage> messages=new();
        public int messageColor(int type)=>type;
        public string formatMessage(long farmer,int type,string text)=>(farmer==22?"P1 ":"P2 ")+text;
        public int Calls;
        public void textBoxEnter(string line){
            if(line.TrimStart().StartsWith("/") || line.Contains('\n')) throw new Exception("would execute a command");
            Calls++;messages.Add(new(){message="P2 "+line});
        }
    }
    class IClickableMenu {
        public object exitFunction;
        public IClickableMenu Child,Parent;
        public bool Ready=true;
        public IClickableMenu GetChildMenu()=>Child;
        public IClickableMenu GetParentMenu()=>Parent;
        public bool readyToClose()=>Ready;
        public void exitThisMenuNoSound(){ Game1.Closed++;Game1.activeClickableMenu=null; }
    }
    class ShopMenu:IClickableMenu { public object heldItem; }
    class GameMenu:IClickableMenu { public IClickableMenu Page=new();public IClickableMenu GetCurrentPage()=>Page; }
    class ItemGrabMenu:IClickableMenu {}
    class LetterViewerMenu:IClickableMenu {}
    class PendingProposalDialog:IClickableMenu {}
    class CustomShop:ShopMenu {}
    class DialogueBox:IClickableMenu { public bool Sleep; }
    class BobberBar:IClickableMenu { public bool fadeOut,handledFishResult; }
}
namespace StardewValley.Tools {
    class Axe:Tool {}
    class Pickaxe:Tool {}
    class Hoe:Tool {}
    class FishingRod:Tool {
        public bool isTimingCast,isCasting,castedButBobberStillInAir,isFishing,isReeling,hit,isNibbling,
            pullingOutOfWater,fishCaught,showingTreasure,treasureCaught,fromFishPond;
        public int recastTimerMs,numberOfFishCaught=1;
        public float castingPower;
        public Item whichFish;
        public void doneHoldingFish(Farmer p,bool b){
            if(!fishCaught) throw new Exception("no fish");
            if(!Game1.Fail) p.Items.Add(new Item{QualifiedItemId=whichFish.QualifiedItemId,Stack=numberOfFishCaught});
            fishCaught=false;p.UsingTool=false;
        }
    }
}
namespace StardewValley.Locations {
    class Cabin:GameLocation {
        public Point Spot=new(3,4);
        public BedFurniture Bed=new();
        public Point GetPlayerBedSpot()=>Spot;
        public BedFurniture GetPlayerBed()=>Bed;
    }
}
namespace StardewValley.Objects {
    class BedFurniture {
        public Rectangle GetBoundingBox()=>new Rectangle(3*64,3*64,64,128);
        public static BedFurniture GetBedAtTile(Cabin home,int x,int y)=>home.Spot==new Point(x,y) ? home.Bed : null;
    }
}
namespace StardewValley {
    class Net<T> { public T Value; }
    class Item {
        public string QualifiedItemId,Stamp=Guid.NewGuid().ToString("N");
        public int Stack=1;
    }
    class Object:Item {
        public bool Protected;
        public bool IsWeeds()=>QualifiedItemId=="weed";
        public bool IsTwig()=>QualifiedItemId=="twig";
        public bool IsBreakableStone()=>QualifiedItemId=="stone";
    }
    class Tool:Item { public Farmer User; public Farmer getLastFarmerToUse()=>User; }
    [Flags] enum CollisionMask { Farmers=1,Characters=2,Objects=4,Furniture=8,Buildings=16,TerrainFeatures=32,LocationSpecific=64,All=127 }
    class GameLocation {
        public string NameOrUniqueName="Farm";
        public Dictionary<Vector2,Object> Objects=new();
        public Dictionary<Vector2,object> terrainFeatures=new();
        public HashSet<Vector2> Blocked=new(),Water=new();
        public bool canFishHere()=>Water.Count>0;
        public bool isTileFishable(int x,int y)=>Water.Contains(new(x,y));
        public bool isTileBuildingFishable(int x,int y)=>false;
        public bool isTileOnMap(int x,int y)=>x>=0 && x<30 && y>=0 && y<30;
        public bool IsTileOccupiedBy(Vector2 pos,CollisionMask mask,CollisionMask ignore=0,bool useFarmerTile=false)=>Blocked.Contains(pos);
        public string doesTileHaveProperty(int x,int y,string key,string layer)=>key=="Bed" ? "T" : null;
        public List<Farmer> farmers=new();
    }
    class Farm:GameLocation {}
    class Farmer {
        public class EmoteType { public string emoteString; public int emoteIconIndex=1; public bool hidden; }
        public static EmoteType[] EMOTES={new(){emoteString="hi"},new(){emoteString="heart"},new(){emoteString="secret",hidden=true}};
        public bool CanEmote()=>!isEmoting;
        public bool isEmoteAnimating,isEmoting,UsingTool,IsLocalPlayer=true,CanMove=true,isEating,passedOut,Full;
        public long UniqueMultiplayerID=-99;
        public int CurrentEmote,Calls,health=100,CurrentToolIndex,FacingDirection=1,MaxStamina=270,Turns,EmoteDirection=-1;
        public bool Moving,NoTurn;
        public Net<bool> isInBed=new();
        public Net<int> toolPower=new();
        public object toolOverrideFunction,controller;
        public Item CursorSlotItem,TemporaryItem;
        public Vector2 lastClick;
        public Point TilePoint=new(2,4);
        public Point StandingPixel=>new(TilePoint.X*64+32,TilePoint.Y*64+32);
        public GameLocation currentLocation;
        public float Stamina=30;
        public List<Item> Items=new(){new Axe(),new Pickaxe(),new Hoe(),new FishingRod()};
        public Tool CurrentTool=>Items[CurrentToolIndex] as Tool;
        public Vector2 GetToolLocation()=>lastClick;
        public void faceDirection(int dir){Turns++;if(!NoTurn) FacingDirection=dir;}
        public bool isMoving()=>Moving;
        public bool isRidingHorse()=>false;
        public bool IsSitting()=>false;
        public int freeSpotsInInventory()=>Full ? 0 : 3;
        public void netDoEmote(string name){ Calls++;isEmoting=true;CurrentEmote=1;EmoteDirection=FacingDirection; }
        public static void useTool(Farmer who){
            var map=who.currentLocation;
            var tile=new Vector2((int)who.lastClick.X/64,(int)who.lastClick.Y/64);
            who.Calls++; who.CurrentTool.User=who;
            if(Game1.Fail) return;
            if(who.CurrentTool is Hoe){
                if(map.Objects.ContainsKey(tile)) throw new Exception("hoe must never clear");
                map.terrainFeatures[tile]=new TerrainFeatures.HoeDirt(); Game1.stats.DirtHoed++;
            }else {
                if((map.Objects[tile].IsBreakableStone() ? typeof(Pickaxe) : typeof(Axe))!=who.CurrentTool.GetType()) throw new Exception("wrong tool");
                map.Objects.Remove(tile);
            }
        }
    }
    class State { public int TotalDays=7; public uint DirtHoed; public bool IsActiveNoOverlay=true; }
    static class Game1 {
        public static Farmer player, MasterPlayer;
        public static GameLocation currentLocation=>player.currentLocation;
        public static Farm Farm;
        public static Farm getFarm()=>Farm;
        public static IEnumerable<Farmer> getOnlineFarmers()=>currentLocation.farmers;
        public static bool IsChatting;
        public static object textEntry;
        public static State Date=new(),stats=new(),game1=new();
        public static int timeOfDay=900,Closed;
        public static bool Fail,dialogueUp,paused,HostPaused,eventUp,freezeControls;
        public static object input=new(),currentMinigame,CurrentEvent,locationRequest;
        public static IClickableMenu activeClickableMenu;
        public static ChatBox chatBox=new();
        public static bool IsFading()=>false;
    }
}
namespace StardewValley.TerrainFeatures { class HoeDirt { public object crop; } }
namespace StardewBridge {
    class SeatBinding {
        public int Screen=1; public string Seat="p2";
        public (long Host,string Save) Farm=(22,"farm");
        public bool Owns(int s,long id)=>s==Screen && id==-99;
    }
    class JobRequest {
        public string op,seat="p2",session="session"; public int day=7;
        public (string owner,string map,int[] tile) args;
    }
    class JobLedger { public bool Valid=true; public JobRequest Active; public bool Owns(JobRequest cmd)=>Valid && cmd==Active; }
    static class Depot {
        public static string Stamp(Item item)=>item.Stamp;
        public static bool Plain(Item item)=>item is StardewValley.Object o && !o.Protected;
    }
    static class FarmRoutine {
        public static bool Bare(Farm farm,int x,int y)=>!farm.terrainFeatures.ContainsKey(new(x,y)) && !farm.Objects.ContainsKey(new(x,y));
        public static int ToolSlot<T>(Farmer p)=>p.Items.FindIndex(i=>i?.GetType()==typeof(T));
    }
    class SeatWalk {
        public SeatWalk(SeatBinding b,JobLedger l,JobRequest c,long s,long d,int reach=0,Func<int,int,bool> reserved=null,
            int searchBudget=4096,(string Map,int X,int Y)? waypoint=null){
            if(waypoint is {} point) Game1.player.TilePoint=new(point.X-reach,point.Y);
        }
        public (int X,int Y)? NextTile=>null;
        public string Reason=>"arrived";
        public string Tick(long s,long now)=>"completed";
        public void Stop(){}
        public void ReleaseFrame(){}
    }
    class Travel {
        public static Cabin House;
        public static Cabin Home(Farmer p)=>House;
        public Travel(SeatBinding b,JobLedger l,JobRequest c,long s,long d,Func<int,int,bool> reserved=null,string enterOnly=null){}
        public (int X,int Y)? NextTile=>null;
        public string NextMap=>null;
        public string Reason=>"home";
        public string Tick(long s,long now){ Game1.player.currentLocation=House;return "completed"; }
        public void ReleaseFrame(){}
        public void Stop(){}
    }
    static class Bedtime { public static bool SleepPrompt()=>Game1.activeClickableMenu is DialogueBox { Sleep:true }; }
    static class Festivals {
        public static int Clicked;
        public static bool Question(DialogueBox box,string name,params string[] args)=>box.Sleep && name=="Sleep";
        public static bool Click(DialogueBox box,int k){ Clicked=k;Game1.activeClickableMenu=null;return true; }
    }
    static class Booths {
        public static int Left,Moves,Releases;
        public static bool CanMoveInput(bool allowFade=false)=>true;
        public static bool HoldMove(int dir){ Moves++;return true; }
        public static bool HoldLeft(){ Left++;return true; }
        public static bool PressBar(BobberBar bar){ Left++;return true; }
        public static void ReleaseFrame(){ Releases++; }
    }
    public static class FreeChecks {
        public static int Run(){
            int checks=0;
            var chat=Game1.chatBox;
            var rng=new[]{3,4,8,9};
            var tile=new Vector2(3,4);
            ChatMessage Msg(string line,int color=0)=>new(){message=line,color=color};
            Farmer p=null,host=null,peer=null;Farm farm=null;FreeActions work=null;JobLedger ledger=null;bool valid=true;
            long? bound=null;
            void Check(bool ok,string test){if(!ok)throw new Exception(test+" "+work?.Status+" "+work?.Reason);checks++;}
            void Reset(){
                Game1.Fail=false;Game1.Date.TotalDays=7;Game1.activeClickableMenu=null; Game1.timeOfDay=900;
                Game1.Farm=farm=new();Game1.player=p=new(){currentLocation=farm}; Context.IsPlayerFree=true;
                Game1.IsChatting=false;Game1.textEntry=null;
                Game1.MasterPlayer=host=new(){UniqueMultiplayerID=22,currentLocation=farm,TilePoint=new(2,3)};
                peer=new(){UniqueMultiplayerID=33,currentLocation=farm,TilePoint=new(0,4)};
                farm.farmers.AddRange(new[]{p,host,peer});
                bound=peer.UniqueMultiplayerID;
                Travel.House=new(){NameOrUniqueName="Cabin_P2"};Game1.Closed=Booths.Left=Booths.Moves=Booths.Releases=0;
                Festivals.Clicked=-1;valid=true;
            }
            void Start(string op,FreeChoice choice,int x=3,int y=4,string owner="p2"){
                if(op is "say" or "emote" or "close_menu") (x,y)=(p.TilePoint.X,p.TilePoint.Y);
                var job=new JobRequest{op=op,args=(owner,op=="rest" ? Travel.House.NameOrUniqueName : "Farm",new[]{x,y})};
                ledger=new(){Active=job};work=new FreeActions(new(),ledger,job,1,5000,rng,choice,id=>id=="help" && valid,
                    assistantId:seat=>seat=="p3" ? bound : seat=="p4" ? 44L : null);
            }
            void Tick(int n){work.Tick(n,n*20);work.ReleaseFrame();}
            void Act(){Tick(2);Tick(3);Tick(4);}
            Reset();chat.messages.AddRange(new[]{Msg("P1 hi"),Msg("private",3),Msg("notice",2),Msg("err",1),Msg("local error")});
            var lines=FreeActions.Read("session").messages;
            Check(lines.Length==1 && lines[0].text=="P1 hi","public messages only");
            Check(FreeActions.Read("session").messages.Single().seq==lines[0].seq,"same message object has one sequence");
            chat.messages.Add(Msg("P1 hi"));Check(FreeActions.Read("session").messages.Last().seq>lines[0].seq,"equal new messages have separate sequences");
            chat.messages.Add(Msg("P2 colored",9));Check(FreeActions.Read("session").messages.Last().text=="P2 colored","colored public line");
            Game1.Date.TotalDays++;Check(FreeActions.Read("session").messages.Length==0,"day changed");
            Reset();foreach(var text in new[]{"/help","   /pause","hi\n/debug","hey\rbye","",new string('a',113)}){
                Start("say",new(text:text));Act();Check(chat.Calls==0 && work.Status=="blocked","not a command or multiline input");
            }
            Start("say",new(text:"一起出发"));Act();Check(chat.Calls==1 && work.Outcome=="done","one local echo");
            Start("say",new(text:"hello",ticket:"help"));valid=false;Act();Check(chat.Calls==1,"withdrawn help");
            Reset();Start("say",new(text:"hello",ticket:"another"));Act();Check(chat.Calls==1,"wrong help request");
            Reset();Start("say",new(text:"hello"));Context.ScreenId=2;Act();Context.ScreenId=1;
            Check(chat.Calls==1,"foreign update cannot act");
            Reset();Start("say",new(text:"ok"));work.Tick(2,5000);Act();Check(chat.Calls==1,"late reply");
            Start("say",new(text:"ok"));ledger.Valid=false;Act();Check(chat.Calls==1,"revoked");
            Start("say",new(text:"ok"));Game1.Date.TotalDays++;Act();Check(chat.Calls==1,"day changed after decision");
            Reset();Start("emote",new(text:"hi"));Act();Check(p.Calls==1 && work.Outcome=="done","emote hi");
            Check(p.Turns==0 && !JsonSerializer.SerializeToElement(work.Evidence).TryGetProperty("faced",out _),
                "plain emote never turns");
            Reset();Start("emote",new(text:"heart",ticket:"help",face:"p1"));Act();
            var facing=JsonSerializer.SerializeToElement(work.Evidence);
            Check(p.Turns==1 && p.Calls==1 && p.EmoteDirection==0 && host.Turns==0 && work.Outcome=="done" &&
                facing.GetProperty("faced").GetString()=="p1" && facing.GetProperty("facing").GetInt32()==0,
                "turn to host before the authorized emote, leave host alone");
            foreach(var (dx,dy,dir) in new[]{(-2,0,3),(2,-1,1),(0,1,2),(-1,-2,0),(1,1,1)}){
                Reset();peer.TilePoint=new(p.TilePoint.X+dx,p.TilePoint.Y+dy);peer.UsingTool=true;
                Start("emote",new(text:"hi",face:"p3"));Act();
                Check(p.Turns==1 && p.EmoteDirection==dir && peer.Turns==0 && peer.Calls==0 &&
                    JsonSerializer.SerializeToElement(work.Evidence).GetProperty("faced").GetString()=="p3",
                    "face nearby peer by dominant axis without affecting their tool");
            }
            Reset();Start("emote",new(text:"hi",face:"p3"));peer.TilePoint=new(2,5);Act();
            Check(p.EmoteDirection==2,"refresh target tile at actual execution");
            Reset();Start("emote",new(text:"hi",face:"p4"));farm.farmers.Add(new Farmer{
                UniqueMultiplayerID=44,currentLocation=farm,TilePoint=new(2,6)});Act();
            Check(p.EmoteDirection==2,"fourth seat by identity");
            void Skips(string why){
                Act();Check(p.Turns==0 && p.Calls==0 && !JsonSerializer.SerializeToElement(work.Evidence).TryGetProperty("faced",out _),why);
            }
            foreach(var invalid in new[]{"","p2","P1","p0","p5","33","p3 "}) {
                Reset();Start("emote",new(text:"hi",face:invalid));Skips("invalid seat "+invalid);
            }
            Reset();Start("say",new(text:"hello",face:"p1"));Skips("say cannot turn");Check(chat.Calls==1,"no extra chat");
            Reset();Start("emote",new(text:"hi",face:"p1",ticket:"help"));valid=false;Skips("withdrawn help");
            Reset();Start("emote",new(text:"hi",face:"p1",ticket:"other"));Skips("wrong help");
            Reset();Start("emote",new(text:"secret",face:"p1"));Skips("hidden emote cannot turn");
            Reset();Start("emote",new(text:"hi",face:"p3"));ledger.Valid=false;Skips("revoked");
            Reset();Start("emote",new(text:"hi",face:"p1"));host.UniqueMultiplayerID=55;Skips("changed host");
            Reset();Start("emote",new(text:"hi",face:"p3"));bound=null;Skips("unbound target");
            Reset();Start("emote",new(text:"hi",face:"p3"));peer.UniqueMultiplayerID=44;bound=44;Skips("replaced target");
            Reset();Start("emote",new(text:"hi",face:"p3"));peer.currentLocation=new Farm();Skips("other farm instance");
            Reset();Start("emote",new(text:"hi",face:"p3"));farm.farmers.Remove(peer);Skips("gone offline");
            Reset();Start("emote",new(text:"hi",face:"p3"));farm.farmers.Add(peer);Skips("ambiguous identity");
            Reset();Start("emote",new(text:"hi",face:"p3"));peer.TilePoint=p.TilePoint;Skips("same tile");
            Reset();Start("emote",new(text:"hi",face:"p3"));peer.TilePoint=new(2,7);Skips("too far away");
            Reset();Start("emote",new(text:"hi",face:"p3"));p.UsingTool=true;Skips("using tool");
            Reset();Start("emote",new(text:"hi",face:"p3"));p.Moving=true;Skips("moving");
            Reset();Start("emote",new(text:"hi",face:"p3"));Game1.activeClickableMenu=new ShopMenu();Skips("open menu");
            Reset();Start("emote",new(text:"hi",face:"p3"));p.NoTurn=true;Act();
            Check(p.Turns==1 && p.Calls==0 && work.Outcome!="done","refused turn is never a greeting");
            Reset();Start("emote",new(text:"secret"));Act();Check(p.Calls==0,"hidden emote");
            foreach(var menu in new IClickableMenu[]{new ItemGrabMenu(),new LetterViewerMenu(),new PendingProposalDialog(),
                new CustomShop(),new ShopMenu{heldItem=new object()},new GameMenu{Child=new()},new GameMenu{Ready=false},
                new ShopMenu{exitFunction=new object()},new GameMenu{Page=new(){exitFunction=new object()}}}){
                Reset();Game1.activeClickableMenu=menu;Start("close_menu",new(menu:"forged"));Act();
                Check(Game1.Closed==0 && FreeActions.Read("session").menuStamp==null,"unsafe menu "+menu.GetType().Name);
            }
            foreach(var menu in new IClickableMenu[]{new ShopMenu(),new GameMenu()}){
                Reset();Game1.activeClickableMenu=menu;Context.IsPlayerFree=false;
                Start("close_menu",new(menu:FreeActions.Read("session").menuStamp));Act();
                Check(Game1.Closed==1 && work.Outcome=="done","close original "+menu.GetType().Name);
            }
            Reset();Game1.activeClickableMenu=new ShopMenu();Start("close_menu",new(menu:FreeActions.Read("session").menuStamp));
            Game1.activeClickableMenu=new ShopMenu();Act();Check(Game1.Closed==0,"changed menu identity");
            Reset();var game=new GameMenu();Game1.activeClickableMenu=game;Start("close_menu",new(menu:FreeActions.Read("session").menuStamp));
            game.Page=new();Act();Check(Game1.Closed==0,"changed page");
            Reset();Start("say",new(text:"hello"));Game1.activeClickableMenu=new GameMenu();Act();Check(chat.Calls==1,"unexpected menu");
            void Debris(string id="weed"){farm.Objects[tile]=new(){QualifiedItemId=id};}
            foreach(var id in new[]{"twig","weed","stone"}){
                Reset();Debris(id);Start("clear_area",new(width:1,height:1));Act();
                Check(p.Calls==1 && !farm.Objects.ContainsKey(tile) && work.Outcome=="done","single "+id);
            }
            foreach(var invalid in new[]{new FreeChoice(width:0,height:1),new FreeChoice(width:5,height:6),new FreeChoice(width:int.MaxValue,height:1)}){
                Reset();Debris();Start("clear_area",invalid);Act();Check(p.Calls==0,"width or area cap");
            }
            Reset();Debris();Start("clear_area",new(width:1,height:1),owner:"p3");Act();Check(p.Calls==0,"other owner");
            Reset();Debris();Start("clear_area",new(width:1,height:1),x:2);Act();Check(p.Calls==0,"outside field");
            Reset();Debris();Start("till",new(width:1,height:1));Act();Check(p.Calls==0,"daily till never clears");
            Reset();Debris();Start("till_area",new(width:1,height:1));for(int i=2;i<9;i++)Tick(i);
            Check(p.Calls==2 && work.Outcome=="done" && farm.terrainFeatures.ContainsKey(tile),"clear then hoe only with area permission");
            Reset();Debris();Start("till_area",new(width:1,height:1));Tick(2);Debris("twig");Tick(3);Tick(4);
            Check(p.Calls==1 && farm.Objects[tile].IsTwig(),"never strike replacement debris");
            Reset();Debris("chest");Start("till_area",new(width:1,height:1));Act();Check(p.Calls==0,"protect non-debris");
            Reset();Debris();farm.Objects[tile].Protected=true;Start("clear_area",new(width:1,height:1));Act();Check(p.Calls==0,"protected debris");
            Reset();Debris();Game1.Fail=true;Start("clear_area",new(width:1,height:1));Act();Check(p.Calls==1 && work.Status=="unknown","no second strike");
            Reset();for(int i=3;i<8;i++)for(int j=4;j<9;j++)farm.Objects[new(i,j)]=new(){QualifiedItemId="twig"};
            farm.Objects[new(8,9)]=new(){QualifiedItemId="twig"};Start("clear_area",new(width:5,height:5));
            for(int i=2;i<=30;i++) Tick(i);
            Check(work.Outcome=="done" && p.Calls==25 && farm.Objects.Count==1 && farm.Objects.ContainsKey(new(8,9)),
                "exact authorized 25 tiles");
            Reset();Debris();farm.Objects[new(4,4)]=new(){QualifiedItemId="twig"};Start("clear_area",new(width:2,height:1));
            Tick(2);work.Stop();Tick(3);Check(p.Calls==1 && farm.Objects.Count==1,"stop partway");
            void Fish(int count=1){
                Reset();farm.Water.Add(tile);Start("fish",new(amount:count,slot:3,stamp:p.Items[3].Stamp),2,4);
            }
            Fish(2);Act();Check(Booths.Left==0,"one cast maximum");
            Fish();farm.Water.Clear();Act();Check(Booths.Left==0,"no water");
            Fish();p.Items[3]=new FishingRod();Act();Check(Booths.Left==0,"rod changed");
            Fish();p.Full=true;Act();Check(Booths.Left==0,"full inventory");
            Fish();Tick(2);var rod=(FishingRod)p.Items[3];rod.User=p;rod.isFishing=true;p.UsingTool=true;Tick(3);rod.isNibbling=true;Tick(4);Tick(5);
            Check(Booths.Left==2,"one cast one hook");
            Game1.activeClickableMenu=new BobberBar();Tick(6);Tick(7);Game1.activeClickableMenu=null;
            rod.isFishing=rod.isNibbling=false;rod.fishCaught=true;rod.whichFish=new(){QualifiedItemId="(O)128"};Tick(8);Tick(9);
            Check(work.Outcome=="done" && p.Items.Last().QualifiedItemId=="(O)128" && Booths.Left==4,"catch with real inventory delta");
            Fish();Tick(2);rod=(FishingRod)p.Items[3];rod.User=p;rod.isFishing=true;p.UsingTool=true;Tick(3);
            rod.isFishing=false;rod.isReeling=true;Game1.activeClickableMenu=new BobberBar();Tick(4);
            Check(Booths.Left==2,"auto hook from our rod");
            Game1.activeClickableMenu=new BobberBar();Tick(5);Check(Booths.Left==2,"no input to a replaced bar");
            Fish();Tick(2);rod=(FishingRod)p.Items[3];rod.User=p;rod.isFishing=true;p.UsingTool=true;Tick(3);
            rod.fishCaught=true;rod.whichFish=new(){QualifiedItemId="(O)128"};Game1.Fail=true;Tick(4);
            Check(work.Outcome=="unknown","animation without inventory change");
            Fish();Tick(2);rod=(FishingRod)p.Items[3];rod.User=new();rod.isFishing=true;rod.isNibbling=true;Tick(3);
            Check(Booths.Left==1,"no input for wrong farmer");
            Fish();Tick(2);work.Stop();Tick(3);Check(Booths.Left==1 && Booths.Releases==1,"cancelled cast");
            Fish();Tick(2);Game1.activeClickableMenu=new ItemGrabMenu();Tick(3);Check(Game1.Closed==0 && Booths.Left==1,"do not close loot");
            Reset();Start("rest",new(amount:31));Act();Check(Booths.Moves==0 && Festivals.Clicked<0,"rest time cap");
            Reset();p.currentLocation=Travel.House;p.TilePoint=new(3,4);p.isInBed.Value=true;
            Game1.activeClickableMenu=new DialogueBox{Sleep=true};Start("rest",new(amount:30));Tick(2);
            Check(Festivals.Clicked==1,"decline overnight sleep");
            Tick(3);Game1.timeOfDay=920;p.Stamina=39;Tick(4);Check(Booths.Moves==0,"remain in bed");
            Game1.timeOfDay=930;Tick(5);Check(Booths.Moves==1,"leave at 30 minutes");
            p.TilePoint=new(2,4);p.isInBed.Value=false;Tick(6);Check(work.Outcome=="done","rest and leave bed");
            Reset();p.currentLocation=Travel.House;p.TilePoint=new(3,4);p.isInBed.Value=true;
            Start("rest",new(amount:30));Tick(2);Game1.timeOfDay=930;Tick(3);
            p.TilePoint=new(2,4);p.isInBed.Value=false;Tick(4);
            Check(work.Outcome=="unknown","no recovery evidence");
            Reset();p.currentLocation=Travel.House;p.TilePoint=new(3,4);p.isInBed.Value=true;
            Game1.activeClickableMenu=new DialogueBox();Start("rest",new(amount:30));Act();
            Check(Festivals.Clicked<0 && Booths.Moves==0,"unrelated question");
            return checks;
        }
    }
}
'@
$files='IJobAction.cs','FreeActions.cs'
$refs='System.Private.CoreLib','mscorlib','netstandard','System.Runtime','System.Collections','System.ObjectModel','System.Text.Json','System.Memory','System.Linq','MonoGame.Framework'
function Test-FreeCompilation([string]$Fixture,[IO.Stream]$Stream) {
    $references=foreach($name in $refs){[Microsoft.CodeAnalysis.MetadataReference]::CreateFromFile((Join-Path $Game "$name.dll"))}
    $trees=foreach($file in $files){
        $path=Join-Path $PSScriptRoot $file
        [Microsoft.CodeAnalysis.CSharp.CSharpSyntaxTree]::ParseText([IO.File]::ReadAllText($path),[Microsoft.CodeAnalysis.CSharp.CSharpParseOptions]::Default,$path)
    }
    $trees=[Microsoft.CodeAnalysis.SyntaxTree[]]@($trees;[Microsoft.CodeAnalysis.CSharp.CSharpSyntaxTree]::ParseText($Fixture))
    $opts=[Microsoft.CodeAnalysis.CSharp.CSharpCompilationOptions]::new([Microsoft.CodeAnalysis.OutputKind]::DynamicallyLinkedLibrary)
    $build=[Microsoft.CodeAnalysis.CSharp.CSharpCompilation]::Create('FreeActionChecks',$trees,[Microsoft.CodeAnalysis.MetadataReference[]]$references,$opts)
    $result=$build.Emit($Stream)
    if(!$result.Success){throw (($result.Diagnostics | Where-Object Severity -eq 'Error') -join [Environment]::NewLine)}
}
$stream=[IO.MemoryStream]::new()
Test-FreeCompilation $cases $stream
[void][Reflection.Assembly]::LoadFrom((Join-Path $Game 'MonoGame.Framework.dll'))
$type=[Reflection.Assembly]::Load($stream.ToArray()).GetType('StardewBridge.FreeChecks')
Write-Output "$($type::Run()) free action checks passed in simulated frames."
$files+='Bedtime.cs','Travel.cs','SeatBinding.cs','SeatWalk.cs','RouteSearch.cs','JobLedger.cs','Depot.cs','FarmRoutine.cs','Budget.cs','CommunityNeeds.cs','Seats.cs'
$refs+='System.Xml.ReaderWriter','System.Private.Xml','xTile','Stardew Valley','StardewValley.GameData','StardewModdingAPI','smapi-internal\SMAPI.Toolkit.CoreInterfaces'
$signatures=@'
using StardewValley.Menus;
namespace StardewBridge;
static class Booths {
    public static bool CanMoveInput(bool allowFade=false)=>throw new System.NotSupportedException();
    public static bool HoldMove(int direction)=>throw new System.NotSupportedException();
    public static bool HoldLeft()=>throw new System.NotSupportedException();
    public static bool PressBar(BobberBar b)=>throw new System.NotSupportedException();
    public static void ReleaseFrame()=>throw new System.NotSupportedException();
}
static class Festivals {
    public static bool Question(DialogueBox box,string name,params string[] keys)=>throw new System.NotSupportedException();
    public static bool Click(DialogueBox box,int k)=>throw new System.NotSupportedException();
}
'@
Test-FreeCompilation $signatures ([IO.Stream]::Null)
Write-Output 'FreeActions, FarmRoutine, Travel and Bedtime compiled against game and SMAPI assemblies.'
