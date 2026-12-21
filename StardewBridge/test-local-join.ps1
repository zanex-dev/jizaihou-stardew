param([string]$Game)
$ErrorActionPreference = 'Stop'
$fixture = @'
using System;
using System.Collections.Generic;
using System.IO;
using Microsoft.Xna.Framework;
using StardewModdingAPI;
using StardewValley;
using StardewValley.Locations;
using StardewValley.Menus;

namespace Microsoft.Xna.Framework { public enum PlayerIndex { One, Two, Three, Four } }
namespace StardewModdingAPI {
    public static class Constants { public static string SaveFolderName=>"Fixture_"+Game1.uniqueIDForThisGame; }
    public enum LogLevel { Info, Warn }
    public sealed class IMonitor {
        public readonly List<string> Messages = new();
        public void Log(string text, LogLevel level) => Messages.Add(text);
    }
    public record Peer(long PlayerID, int? ScreenID, bool IsHost=false);
    public sealed class IModHelper {
        public IModHelper ConsoleCommands => this;
        public IModHelper Multiplayer => this;
        public IModHelper Events => this;
        public Action<string,string[]> Run;
        public Action<object,IModHelper> PeerDisconnected;
        public Peer Peer;
        public Dictionary<long,Peer> Peers = new();
        public Peer GetConnectedPlayer(long id) => Peers.GetValueOrDefault(id);
        public void Add(string name,string desc,Action<string,string[]> handler) {
            if(name!="jz_join") throw new Exception(name);
            Run=handler;
        }
    }
    public static class Context {
        public static bool IsMainPlayer => ScreenId==0;
        public static int ScreenId => Game1.game1.instanceId;
        public static bool IsWorldReady => Game1.game1.Ready;
        public static bool IsSplitScreen => GameRunner.instance.gameInstances.Count>1;
        public static bool IsPlayerFree=true;
    }
}
namespace StardewValley.Locations {
    public sealed class Cabin {
        public long OwnerId;
        public bool Locked;
        public bool isInventoryOpen() => Locked;
    }
}
namespace StardewValley.Network {
    public class LidgrenClient {
        public string address="localhost";
        public bool timedOut;
        public List<Farmer> availableFarmhands=new();
    }
}
namespace StardewValley.Menus {
    public sealed class FarmhandMenu {
        public class FarmhandSlot(Farmer farmer) {
            public Farmer Farmer=farmer;
            public int Calls;
            public bool Taken, Fail;
            public bool BelongsToAnotherPlayer()=>Taken;
            public void Activate() { Calls++; if(Fail) throw new InvalidOperationException("failed activation"); }
        }
        public List<object> MenuSlots=new();
        public Network.LidgrenClient client=new();
        public bool gettingFarmhands, approvingFarmhand, loading;
        public int selected=-1;
        public FarmhandSlot Add(Farmer who) {
            var item=new FarmhandSlot(who);
            MenuSlots.Add(item); client.availableFarmhands.Add(who);
            return item;
        }
    }
}
namespace StardewValley {
    public record Field<T>(T Value);
    public class Farmer(long id,string name) {
        public long UniqueMultiplayerID=id;
        public string Name=name;
        public Field<string> homeLocation=new(id.ToString());
        public Field<bool> isCustomized=new(true);
        public bool Online, IsLocalPlayer=true;
        public bool isActive()=>Online;
        public bool isUnclaimedFarmhand=>!isCustomized.Value;
    }
    public class GameRunner {
        public static GameRunner instance=new();
        public List<Game1> gameInstances=new(), gameInstancesToRemove=new();
        public int Calls;
        public int GetMaxSimultaneousPlayers()=>4;
        public void AddGameInstance(PlayerIndex pad) {
            Calls++;
            gameInstances.Add(new Game1 { instanceId=Calls+6, instancePlayerOneIndex=pad });
        }
    }
    public class Game1 {
        public static Game1 game1;
        public static Farmer MasterPlayer;
        public static Farmer player=>game1.Actor;
        public static bool exitToTitle, paused, HostPaused;
        public static object serverHost=new();
        public static ulong uniqueIDForThisGame=123;
        public static Game1 Multiplayer=new();
        public static Game1 Date=new();
        public int TotalDays;
        public static List<Farmer> All=new();
        public static Dictionary<string,Cabin> Cabins=new();
        public static Cabin getLocationFromName(string home)=>Cabins.GetValueOrDefault(home);
        public static List<Farmer> getAllFarmhands()=>All;
        public static List<Farmer> getOnlineFarmers()=>All.FindAll(f=>f.Online);
        public long Leaving;
        public bool isDisconnecting(long id)=>Leaving==id;
        public static bool Focused=true, Overlay;
        public bool IsActive=>Focused;
        public bool IsActiveNoOverlay=>IsActive && !Overlay;
        public bool Ready;
        public Farmer Actor;
        public int instanceId;
        public PlayerIndex instancePlayerOneIndex;
        public bool IsLocalCoopJoinable()=>GameRunner.instance.gameInstances.Count<4;
        public object Menu;
        public static object activeClickableMenu=>game1.Menu;
        public static object currentMinigame;
        public static bool IsFading()=>false;
    }
}

namespace StardewBridge {
    public static class JoinCases {
        static int checks;
        static void Check(bool ok,string label) {
            if(!ok) throw new Exception(label);
            checks++;
        }
        public static int Run() {
            var runner=GameRunner.instance;
            var host=Game1.game1=new Game1{ Ready=true, Actor=Game1.MasterPlayer=new Farmer(101,"房主") };
            var people=Game1.All;
            var a=new Farmer(202,"甲");
            var b=new Farmer(-9007199254740993,"乙");
            var c=new Farmer(404,"丙");
            var visitor=new Farmer(303,"访客");
            const string bId="-9007199254740993";
            var helper=new IModHelper();
            var log=new IMonitor();
            Seats.Configure(new Dictionary<string,string>{{"p2","甲"},{"p3","乙"},{"p4","丙"}});
            long ms=0;
            var join=new LocalJoin(helper,log,()=>ms);
            string session=Guid.NewGuid().ToString("N");
            string journal=Path.Combine(Path.GetTempPath(),$"stardew-trio-{session}.journal");
            join.Journal=seats=>FarmJournal.Read(session,Game1.Date.TotalDays,seats);
            var released=new List<string>();
            join.Released+=released.Add;
            uint tick=0;
            void Step(Game1 screen,bool pause=false) {
                Game1.game1=screen;
                if(screen==host) tick++;
                join.Tick(tick,pause);
            }
            void Command(params string[] args) => helper.Run("jz_join",args);
            void Ready(Game1 screen,Farmer f) {
                screen.Actor=f; screen.Menu=null; screen.Ready=f.Online=true;
                helper.Peers[f.UniqueMultiplayerID]=new(f.UniqueMultiplayerID,screen.instanceId);
            }
            void Reset() {
                join.Cancel();
                runner.gameInstances.Clear(); runner.gameInstances.Add(host);
                runner.gameInstancesToRemove.Clear();
                runner.Calls=0;
                helper.Peers.Clear(); released.Clear(); people.Clear(); Game1.Cabins.Clear();
                foreach(var f in new[]{a,b,c,visitor}) {
                    f.Online=false;
                    people.Add(f);
                    Game1.Cabins.Add(f.homeLocation.Value,new(){OwnerId=f.UniqueMultiplayerID});
                }
                Step(host);
            }
            Game1 Start() {
                Command("p2","202"); Step(host);
                return runner.gameInstances[1];
            }

            // SMAPI 先派发控制台命令，后更新房主和各副屏。
            Reset();
            Game1.Focused=false;
            Command("p2","202","p3",bId); Step(host); Step(host);
            Check(runner.Calls==0,"console join must not add a screen in the background");
            Game1.Focused=true; Step(host);
            Check(runner.Calls==1,"fresh console request must survive until focus returns");
            var waiting=runner.gameInstances[1];
            var selection=new FarmhandMenu(); waiting.Menu=selection;
            var approved=selection.Add(a);
            Game1.Focused=false; Step(waiting); Game1.Focused=true; Step(host); Step(waiting);
            Check(approved.Calls==0 && runner.Calls==1,"another focus loss cancels pending and remaining entries");

            Reset(); Command("p2","202"); Game1.Focused=false; Step(host); Game1.Focused=true; Step(host);
            Check(runner.Calls==0,"foreground request cannot wait across focus loss");
            Reset(); Game1.Overlay=true; Command("p2","202"); Step(host); Game1.Overlay=false; Step(host);
            Check(runner.Calls==0,"overlay is not a console switch");

            Reset(); Game1.Focused=false;
            Command("p3",bId); tick+=5000; ms+=14999; Step(host);
            Game1.Focused=true; Step(host);
            Check(runner.Calls==1,"elapsed time is independent of ticks");
            Reset(); Game1.Focused=false;
            Command("p2","202"); ms+=14999; Command("p2","202"); ms++;
            Game1.Focused=true; Step(host); Step(host);
            Check(runner.Calls==0,"15 second deadline without any update, duplicate cannot extend it");
            Reset(); Game1.Focused=false; Command("p2","202"); ms+=15001; Step(host);
            Game1.Focused=true; Command("p3",bId); Step(host);
            var afterTimeout=new FarmhandMenu(); runner.gameInstances[1].Menu=afterTimeout;
            var oldSlot=afterTimeout.Add(a); var freshSlot=afterTimeout.Add(b); Step(runner.gameInstances[1]);
            Check(oldSlot.Calls==0 && freshSlot.Calls==1,"timeout frees the queue for a new explicit request");

            void CancelWhileAway(Action revoke,string label) {
                Reset(); Game1.Focused=false; Command("p2","202"); Step(host);
                revoke();
                Game1.Focused=true; Step(host); Step(host);
                Check(runner.Calls==0,label);
            }
            CancelWhileAway(()=>Command("cancel"),"explicit cancel");
            CancelWhileAway(join.Cancel,"F7 or returned to title");
            CancelWhileAway(()=>{join.EndDay();join.BeginDay();},"day transition");
            CancelWhileAway(()=>Game1.Date.TotalDays++,"day changed before refocus");
            CancelWhileAway(()=>Game1.uniqueIDForThisGame++,"different save");
            CancelWhileAway(()=>{host.Ready=false;Step(host);host.Ready=true;},"lost host");
            CancelWhileAway(()=>Step(host,true),"dispatch paused");
            CancelWhileAway(()=>{Game1.paused=true;Step(host);Game1.paused=false;},"game paused");
            CancelWhileAway(()=>{Game1.HostPaused=true;Step(host);Game1.HostPaused=false;},"host paused");
            CancelWhileAway(()=>Game1.Cabins["202"].Locked=true,"occupied cabin on return");
            CancelWhileAway(()=>visitor.Name="甲","ambiguous roster on return"); visitor.Name="访客";
            CancelWhileAway(()=>Context.IsPlayerFree=false,"cannot join on return"); Context.IsPlayerFree=true;

            var manual=new Game1{instanceId=5,instancePlayerOneIndex=PlayerIndex.Two};
            void AwaitBind() {
                Reset(); runner.gameInstances.Add(manual); Ready(manual,a);
                Game1.Focused=false; Command("bind","p2","202","5"); Step(host); Step(manual);
                Check(join.GetAssistantId(5)==null && runner.Calls==0,"no background bind");
                Game1.Focused=true;
            }
            AwaitBind(); Step(host);
            Check(join.GetAssistantId(5)==null,"manual bind needs a fresh local update");
            Step(manual);
            Check(join.Current()?.Farmer==202,"return to a matching manual screen");
            Game1.game1=host; Game1.Focused=false; Command("p3",bId);
            for(int i=0;i<4;i++){Step(host);Step(manual);}
            Check(join.Current()?.Farmer==202 && runner.Calls==0,"continue checking active screens while waiting");
            Game1.Focused=true; Step(host);
            Check(runner.Calls==1 && join.GetAssistantId(5)==202,"add a second seat only after return");
            AwaitBind(); helper.Peers[202]=new(202,8); Step(host); Step(manual);
            Check(join.Current()==null,"manual peer changed");
            AwaitBind(); join.Release(5); Step(host); Step(manual);
            Check(join.Current()==null,"manual takeover cancels a pending bind before refocus");
            AwaitBind(); Game1.game1=host; helper.Peer=helper.Peers[202]; helper.PeerDisconnected(null,helper);
            Step(host); Step(manual);
            Check(join.Current()==null,"peer disconnected during wait cannot regain authority");
            AwaitBind(); Step(manual); ms+=15000; Step(host); Step(manual);
            Check(join.Current()==null,"secondary cannot dismiss the host deadline");
            AwaitBind(); manual.Actor=visitor; Step(host); Step(manual); manual.Actor=a; Step(host); Step(manual);
            Check(join.Current()==null,"local role changed before return, no automatic retry");

            // 已有真人同名、同屏时不允许自动接管，也不能额外添加实例。
            Reset();
            var real=new Game1 {instanceId=4,instancePlayerOneIndex=PlayerIndex.Two};
            runner.gameInstances.Add(real);
            Ready(real,a);
            Step(host); Step(real);
            Check(Seats.Current()==null && join.Current()==null && join.GetAssistantId(4)==null,"unapproved manual player");
            Command("bind","p2","202","4"); Step(host); Step(real);
            Check(join.Current()==null,"secondary may not authorize");
            Step(host); Command("p2","202"); Step(host); Step(real);
            Check(runner.Calls==0 && Seats.Current()==null,"occupied role");
            Step(host); Command("bind","p2","202","7"); Step(host); Step(real);
            Check(join.Current()==null,"manual screen mismatch");
            Step(host); Command("bind","p2","202","4"); Step(host);
            Check(join.GetAssistantId(4)==null,"wait for current screen");
            Step(real);
            Check(Seats.Current()=="p2" && join.Current()?.Farmer==202 && join.GetAssistantId(4)==202,"manual bind");
            join.Activity=(binding,zh)=>binding.Seat+(zh?"中文":"EN");
            join.Status=(binding,zh)=>new[]{binding.Seat,"idle",zh?"待命":"Idle",zh?"农场":"Farm"};
            join.CrewNote=zh=>zh?"结伴":"Together";
            Check(join.GetAssistantActivity(4,202,true)==null,"secondary screen cannot read the host HUD");
            Check(join.GetAssistantStatus(4,202,true)==null,"secondary screen cannot read status");
            Check(join.GetFarmJournal()==null,"secondary screen cannot open journal");
            Check(join.Current()?.Farm.Save==Constants.SaveFolderName,"binding and job must use the same save name");
            Step(host);
            Check(join.GetAssistantActivity(4,202,true)=="p2中文" && join.GetAssistantActivity(4,202,false)=="p2EN",
                "host sees only a fresh, bound screen in the requested language");
            Check(join.GetAssistantActivity(4,303,false)==null && join.GetAssistantActivity(0,202,false)==null,
                "no mismatched actor or host as farmhand");
            Check(join.GetAssistantStatus(4,202,true)?[2]=="待命" && join.GetAssistantStatus(4,202,false)?[3]=="Farm" &&
                join.GetAssistantStatus(4,303,true)==null && join.GetAssistantStatus(0,202,true)==null,"status seat and language");
            Game1.Overlay=true;
            Check(join.GetAssistantStatus(4,202,false)==null,"overlay hides status immediately");
            Check(join.GetFarmJournal()==null,"overlay hides journal");
            Game1.Overlay=false;
            Game1.HostPaused=true;
            Check(join.GetAssistantStatus(4,202,false)==null,"host paused");
            Check(join.GetFarmJournal()==null,"paused journal");
            Game1.HostPaused=false;
            Check(join.GetFarmJournal()?.Length==0,"missing journal is empty for an authorized host");
            Check(join.GetCrewNote(true)==null,"no pair note with one assistant");
            helper.Peers[202]=new(202,8);
            Check(join.GetAssistantActivity(4,202,true)==null,"old screen cannot leak a prior helper's activity");
            Check(join.GetAssistantStatus(4,202,true)==null,"changed peer cannot show status");
            Check(join.GetAssistantId(4)==null && Seats.Name("p2")==null,"peer changed between update and render");
            helper.Peers[202]=new(303,4);
            Check(join.GetAssistantId(4)==null,"same screen, different peer between update and render");
            helper.Peers[202]=new(202,4);
            Step(real);
            real.Actor=visitor;
            Check(join.Current()==null && Seats.Current()==null,"same-screen takeover between frames");
            Step(real); real.Actor=a; Step(host); Step(real);
            Check(join.Current()==null && released.Count==1,"no resurrection after takeover");

            Reset();
            Command();
            Check(runner.Calls==0 && log.Messages.Exists(s=>s.Contains(bId)), "list signed IDs without joining");
            Command("p1","101"); Command("p2","abc"); Command("p2","202","p2","202"); Step(host);
            Check(runner.Calls==0,"invalid requests");
            Command("p2","303"); Step(host);
            Check(runner.Calls==0,"wrong approved ID");
            Command("p3",bId,"p2","202","p4","404"); Command("p3",bId);
            Step(host);
            var first=runner.gameInstances[1];
            Check(runner.Calls==1 && first.instancePlayerOneIndex==PlayerIndex.Two,"only one in flight");
            Step(first); Step(host);
            Check(join.GetAssistantId(7)==null && runner.Calls==1,"no action while loading");
            var menu=new FarmhandMenu {gettingFarmhands=true};
            first.Menu=menu;
            var wrong=menu.Add(a);
            var right=menu.Add(b);
            Step(first);
            Check(right.Calls==0,"wait for farmhands");
            menu.gettingFarmhands=false;
            Step(host); Step(first); Step(host); Step(first);
            Check(wrong.Calls==0 && right.Calls==1 && join.GetAssistantId(7)==null,"select by ID once, not menu order");
            Ready(first,b);
            Step(host); Step(first);
            Check(Seats.Current()=="p3" && join.Current()?.Screen==7 && join.GetAssistantId(7)==b.UniqueMultiplayerID,
                "first screen is p3");
            Step(host); Step(first);
            Check(runner.Calls==2,"second after first approval");
            var second=runner.gameInstances[2];
            var next=new FarmhandMenu();
            second.Menu=next;
            var wrongAgain=next.Add(c);
            Step(second); Step(host); Step(first);
            Check(wrongAgain.Calls==0 && runner.Calls==3 && join.GetAssistantId(7)!=null,"partial failure keeps first");
            var third=runner.gameInstances[3];
            var last=new FarmhandMenu(); third.Menu=last; var lastSlot=last.Add(c);
            Step(third); Ready(third,c); Step(host); Step(first); Step(third);
            Check(lastSlot.Calls==1 && Seats.Current()=="p4" && join.GetAssistantId(8)==null,"third approved, blank visible");
            Step(host); Command("cancel");
            Check(join.GetAssistantId(9)==null && join.GetAssistantId(7)==null && released.Count==2
                && runner.gameInstances.Count==4,"cancel releases only automation");

            Reset();
            Game1.Cabins.Remove("202"); Command("p2","202"); Step(host);
            Check(runner.Calls==0 && !Game1.Cabins.ContainsKey("202"),"no cabin creation");
            Reset();
            Game1.Cabins["303"].OwnerId=101; Command("p2","202"); Step(host);
            Check(runner.Calls==0 && Game1.Cabins["303"].OwnerId==101,"another orphan would be reassigned by server");
            Reset();
            Game1.Cabins["202"].Locked=true; Command("p2","202"); Step(host);
            Check(runner.Calls==0,"inventory open");
            Reset();
            a.isCustomized=new(false); Command("p2","202"); Step(host); a.isCustomized=new(true);
            Check(runner.Calls==0,"unclaimed");
            visitor.Name="甲"; Command("p2","202"); Step(host); visitor.Name="访客";
            Check(runner.Calls==0,"offline namesake");
            Game1.Multiplayer.Leaving=202; Command("p2","202"); Step(host); Game1.Multiplayer.Leaving=0;
            Check(runner.Calls==0,"still disconnecting");
            a.Online=true; helper.Peers[202]=new(202,null);
            Command("bind","p2","202","1"); Step(host);
            Check(runner.Calls==0 && join.GetAssistantId(1)==null,"remote peer");

            Reset();
            var screen=Start();
            menu=new FarmhandMenu(); screen.Menu=menu; var slot=menu.Add(a);
            Command("cancel"); Step(screen);
            Check(slot.Calls==0,"cancel before menu action");
            Step(host); Command("p2","202"); Step(host);
            Check(runner.Calls==1,"repeat must not consume another gamepad while the first screen is unresolved");
            runner.gameInstances.Remove(screen);
            Command("p2","202"); Step(host);
            Check(runner.Calls==2,"retry once the blank screen is closed");
            Reset(); screen=Start(); screen.Menu=menu; Step(host,true); Step(screen);
            Check(slot.Calls==0,"pause before selection");
            Reset(); screen=Start(); screen.Menu=menu; tick+=3000; Step(host); Step(screen);
            Check(slot.Calls==0,"timeout before menu");
            Reset(); screen=Start(); screen.Menu=menu; Game1.Date.TotalDays++; Step(host); Step(screen);
            Check(slot.Calls==0,"new day cancels pending");
            Reset(); screen=Start(); screen.Menu=menu; menu.loading=true; Step(screen); menu.loading=false; Step(host); Step(screen);
            Check(slot.Calls==0,"native player already selecting");
            Reset(); screen=Start(); screen.Menu=menu; menu.client.address="other"; Step(screen); menu.client.address="localhost";
            Check(slot.Calls==0,"unexpected client");
            Reset(); screen=Start(); screen.Menu=menu; var duplicate=menu.Add(a); Step(screen);
            Check(slot.Calls==0 && duplicate.Calls==0,"duplicate menu match");
            Reset(); screen=Start(); menu=new FarmhandMenu(); screen.Menu=menu; slot=menu.Add(a);
            Step(screen); Ready(screen,visitor); Step(host); Step(screen);
            Check(slot.Calls==1 && join.Current()==null,"native admission picked different farmer");
            Reset(); screen=Start(); menu=new FarmhandMenu(); screen.Menu=menu; slot=menu.Add(a);
            slot.Fail=true;
            try { Step(screen); throw new Exception("expected selection exception"); }
            catch(InvalidOperationException ex) when(ex.Message=="failed activation") {}
            slot.Fail=false; Step(host); Step(screen);
            Check(slot.Calls==1 && join.Current()==null,"exception cannot trigger another selection");

            Reset(); screen=Start(); screen.Menu=menu; Step(screen); Ready(screen,a); Step(host); Step(screen);
            Check(join.Current()?.Farmer==202,"reissue after reset");
            Step(host); helper.Peer=helper.Peers[202]; helper.PeerDisconnected(null,helper);
            Step(screen);
            Check(join.Current()==null && released.Count==1,"disconnect revokes immediately");
            runner.gameInstances.Remove(screen);
            var reconnect=new Game1{instanceId=11,instancePlayerOneIndex=PlayerIndex.Three};
            runner.gameInstances.Add(reconnect); Ready(reconnect,a);
            Step(host); Step(reconnect);
            Check(join.Current()==null,"reconnect does not auto-bind");
            Step(host); Command("bind","p2","202","11"); Step(host); Step(reconnect);
            Check(join.Current()?.Screen==11 && join.GetAssistantId(7)==null,"rebind only new screen");
            join.Release(11); Step(host); Step(reconnect);
            Check(join.Current()==null && released.Count==2,"manual takeover");
            Step(host); Command("bind","p2","202","11"); Step(host); Step(reconnect);
            runner.gameInstancesToRemove.Add(reconnect);
            Check(join.Current()==null && join.GetAssistantId(11)==null,"queued for removal");
            Step(host); Step(reconnect);
            Check(released.Count==3,"deferred removal revokes");
            Reset(); screen=Start(); screen.Menu=menu; Step(screen); Ready(screen,a); Step(host); Step(screen);
            Game1.uniqueIDForThisGame++; Step(host); Step(screen);
            Check(join.Current()==null && released.Count==1,"different save");
            Reset(); screen=Start(); screen.Menu=menu; Step(screen); Ready(screen,a); Step(host); Step(screen);
            host.Ready=false; Step(host); host.Ready=true; Step(host); Step(screen);
            Check(join.Current()==null && released.Count==1,"title release before re-entry");
            Reset(); screen=Start(); screen.Menu=menu; Step(screen); Ready(screen,a); Step(host); Step(screen);
            join.EndDay(); Game1.Date.TotalDays++; tick+=2; Step(screen);
            Check(join.Current()==null && released.Count==0,"no authority while host is starting the new day");
            Check(join.OvernightSeat()?.Farmer==202 && join.GetAssistantId(screen.instanceId)==null,
                "only the overnight observer can identify the previous seat");
            var priorId=screen.Actor.UniqueMultiplayerID;
            screen.Actor.UniqueMultiplayerID=999;
            Check(join.OvernightSeat()==null,"replacement occupant cannot inherit overnight confirmations");
            screen.Actor.UniqueMultiplayerID=priorId;
            join.BeginDay(); Step(screen);
            Check(join.OvernightSeat()==null,"overnight observation expires when the host begins the day");
            Check(join.Current()==null,"secondary cannot confirm itself before host refresh");
            Step(host);
            Check(join.GetAssistantId(screen.instanceId)==null,"must also recheck the new local frame");
            Step(screen);
            Check(join.Current()?.Farmer==202 && released.Count==0,"same farmhand after day transition");
            join.EndDay(); tick+=3; Step(screen);join.BeginDay();helper.Peers[202]=new(202,8);Step(host);Step(screen);
            Check(join.Current()==null && released.Count==1,"changed peer during new day is not a trusted assistant");
            Game1.Date.TotalDays=40;
            Reset(); Command("p4","404","p2","202","p3",bId);
            var order=new[] {c,a,b};
            for(int i=0;i<order.Length;i++) {
                Step(host);
                var target=runner.gameInstances[i+1];
                var page=new FarmhandMenu();
                target.Menu=page;
                var chosen=page.Add(order[i]);
                for(int j=1;j<runner.gameInstances.Count;j++) Step(runner.gameInstances[j]);
                Check(chosen.Calls==1 && runner.Calls==i+1,"one new instance and one selection at a time");
                Ready(target,order[i]); Step(host);
                for(int j=1;j<runner.gameInstances.Count;j++) Step(runner.gameInstances[j]);
                Check(join.Current()?.Farmer==order[i].UniqueMultiplayerID,"sequence independent of seat numbers");
            }
            Step(host);
            Check(join.GetAssistantId(7)==404 && join.GetAssistantId(8)==202 && join.GetAssistantId(9)==b.UniqueMultiplayerID,
                "all three active");
            Check(join.GetCrewNote(false)=="Together" && join.GetCrewNote(true)=="结伴","confirmed crew can show their note");
            try {
                int today=Game1.Date.TotalDays;
                File.WriteAllText(journal,$"0 water 202 0\r\n{today} relay 202 {bId}\n{today} Town {bId} 404\n"+
                    $"{today+1} greet 202 0\n-1 follow 404 0\n0 path 303 0\n0 gate 101 0\n0 gate 0 0\n"+
                    "0 Forest 202 202\n0 relay 404 0\n0 follow 404 202\n0 Saloon 202 303\n0 greet 0202 0\n"+
                    "0 gate +202 0\n0 water 202 -0\n0 who 202 0\n0 greet 202 0 arbitrary\n0 gate 404 0\n");
                var rows=join.GetFarmJournal();
                Check(rows.Length==4 && rows[0]==$"{today} relay p2 p3" && rows[1]==$"{today} Town p3 p4" &&
                    rows[2]=="0 water p2 -" && rows[3]=="0 gate p4 -","validated rows, signed long, newest day first");
                rows[0]="changed";
                helper.Peers[202]=new(202,9);
                rows=join.GetFarmJournal();
                Check(rows.Length==2 && rows[0]==$"{today} Town p3 p4" && rows[1]=="0 gate p4 -",
                    "stale bindings suppress only affected rows");
                helper.Peers[202]=new(202,8);
                File.WriteAllText(journal,$"0 follow 404 0\n0 greet 202 0\n0 path {bId} 0\n0 BusStop 202 404\n0 Forest 404 202\n0 Saloon {bId} 202");
                Check(join.GetFarmJournal().Length==6,"refresh reads all event types, including no trailing newline");
                File.WriteAllText(journal,$"0 cast 202 0\n28 picked {bId} 0 0\n40 rainfish 404 0 39\n"+
                    $"40 welcome {bId} 202 36\n28 welcome 404 {bId} 0\n1 water 202 0\n");
                rows=join.GetFarmJournal();
                Check(rows.Length==6 && rows[0]=="40 rainfish p4 - 39" && rows[1]=="40 welcome p3 p2 36" &&
                    rows[2]=="28 picked p3 - 0" && rows[3]=="28 welcome p4 p3 0" &&
                    rows[4]=="1 water p2 -" && rows[5]=="0 cast p2 -","linked memories use both bound identities and zero-based days");
                helper.Peers[202]=new(202,9);
                rows=join.GetFarmJournal();
                Check(rows.Length==3 && rows[0]=="40 rainfish p4 - 39" && rows[1]=="28 picked p3 - 0" &&
                    rows[2]=="28 welcome p4 p3 0","missing friend invalidates the welcome");
                helper.Peers[202]=new(202,8);
                File.WriteAllText(journal,"0 cast 202 404\n1 cast 202 0 0\n1 follow 202 0 0\n1 picked 202 0\n"+
                    "1 picked 202 0 0 extra\n1 picked 202 404 0\n2 rainfish 202 404 1\n"+
                    "4 welcome 202 0 0\n4 welcome 202 202 0\n4 welcome 202 303 0\n4 welcome 303 202 0\n"+
                    "4 welcome 202 404 1\n29 welcome 202 404 0\n29 picked 202 0 0\n41 rainfish 202 0 40\n"+
                    "5 picked 202 0 -1\n5 picked 202 0 +1\n5 picked 202 0 01\n5 picked 202 0 2147483648\n"+
                    "5 picked 202 0 6\n5 rainfish 202 0 5\n5 unknown 202 404 0\n5 water 202 0 0");
                Check(join.GetFarmJournal().Length==0,"event shape, identities, date order, current date and 28-day window required");
                File.WriteAllText(journal,"0 gate 202 0\n"+new string('x',4096));
                Check(join.GetFarmJournal().Length==0,"oversized journal rejected");
                var many=new List<string>();
                for(int i=0;i<27;i++) many.Add("0 path 202 0");
                File.WriteAllLines(journal,many);
                Check(join.GetFarmJournal().Length==24,"journal entry limit");
                Check(!FarmJournal.Forget("wrong") && File.Exists(journal),"unrelated file left intact");
                Check(FarmJournal.Forget(session) && !File.Exists(journal) && FarmJournal.Forget(session),
                    "discard only the finished session snapshot");
            } finally { File.Delete(journal); }
            helper.Peers[202]=new(202,9);
            Check(join.GetCrewNote(true)==null,"suppress group note during peer mismatch");
            helper.Peers[202]=new(202,8);
            join.Cancel();
            Check(join.GetCrewNote(true)==null && join.GetAssistantActivity(7,404,true)==null,"release clears HUD access");
            Check(join.GetAssistantStatus(7,404,true)==null,"release clears status access");
            Check(released.Count==3 && runner.gameInstances.Count==4,"three releases without ejecting anyone");
            return checks;
        }
    }
}
'@

$sources = foreach ($file in 'Seats.cs','SeatBinding.cs','LocalJoin.cs','FarmJournal.cs') {
    [IO.File]::ReadAllText((Join-Path $PSScriptRoot $file))
}
$blocks = foreach ($source in $sources) {
    "namespace StardewBridge {`n" + $source.Replace('namespace StardewBridge;', '') + "`n}"
}
Add-Type -TypeDefinition ($fixture + "`n" + ($blocks -join "`n"))
$count = [StardewBridge.JoinCases]::Run()
Write-Output "Local join passed $count offline checks."

if ($Game) {
    $refs = foreach ($name in 'System.Private.CoreLib','netstandard','mscorlib','System.Runtime','System.Collections',
        'System.ObjectModel','System.Linq','System.Xml.ReaderWriter','System.Private.Xml','xTile','MonoGame.Framework',
        'Stardew Valley','StardewValley.GameData','StardewModdingAPI','smapi-internal\SMAPI.Toolkit.CoreInterfaces') {
        [Microsoft.CodeAnalysis.MetadataReference]::CreateFromFile((Join-Path $Game "$name.dll"))
    }
    $trees = foreach ($source in $sources) { [Microsoft.CodeAnalysis.CSharp.CSharpSyntaxTree]::ParseText($source) }
    $options = [Microsoft.CodeAnalysis.CSharp.CSharpCompilationOptions]::new(
        [Microsoft.CodeAnalysis.OutputKind]::DynamicallyLinkedLibrary)
    $build = [Microsoft.CodeAnalysis.CSharp.CSharpCompilation]::Create('LocalJoinCheck',
        [Microsoft.CodeAnalysis.SyntaxTree[]]$trees,[Microsoft.CodeAnalysis.MetadataReference[]]$refs,$options)
    $result = $build.Emit([IO.Stream]::Null)
    if (!$result.Success) { throw ($result.Diagnostics -join [Environment]::NewLine) }
    Write-Output 'Local join compiled against installed game and SMAPI.'
}
