using System;
using System.Collections.Generic;
using System.Runtime.CompilerServices;
using Microsoft.Xna.Framework;
using StardewModdingAPI;
using StardewValley;
using StardewValley.Locations;
using StardewValley.Menus;
using StardewValley.Objects;
using StardewValley.TerrainFeatures;
using StardewValley.Tools;

namespace StardewBridge;

internal sealed record FreeChoice(string text=null,string ticket=null,string menu=null,int width=0,int height=0,
    int amount=0,int slot=-1,string stamp=null,string face=null);
internal sealed record ChatLine(long seq,int day,string text);
internal sealed record FreeView(ChatLine[] messages,string menuStamp,string[] emotes);

internal sealed class FreeActions : IJobAction
{
    private sealed class Feed
    {
        public long sequence;
        public int day;
        public readonly Queue<ChatLine> lines=new();
        public readonly ConditionalWeakTable<ChatMessage,object> seen=new();
    }
    private static readonly Dictionary<long,Feed> feeds=new();
    private sealed record Token(IClickableMenu Page,string Value);
    private static readonly ConditionalWeakTable<IClickableMenu,Token> menus=new();
    private static string session;

    public static string MenuStamp()
    {
        var m=Game1.activeClickableMenu;
        IClickableMenu page=null;
        if (!Context.IsWorldReady || Context.IsMainPlayer || Game1.player is not {IsLocalPlayer:true} ||
            m==null || m.exitFunction!=null || m.GetParentMenu()!=null || m.GetChildMenu()!=null ||
            Game1.player.CursorSlotItem!=null || Game1.player.TemporaryItem!=null) return null;
        if (m.GetType()==typeof(ShopMenu))
        {
            if (((ShopMenu)m).heldItem!=null) return null;
        }
        else if (m.GetType()==typeof(GameMenu))
        {
            page=((GameMenu)m).GetCurrentPage();
            if (page==null || page.exitFunction!=null || page.GetChildMenu()!=null) return null;
        }
        else return null;
        if (!m.readyToClose()) return null;
        if (menus.TryGetValue(m,out var prior) && prior.Page!=page) menus.Remove(m);
        return menus.GetValue(m,_=>new(page,Guid.NewGuid().ToString("N"))).Value;
    }

    private static bool PublicLine(ChatBox box,string text)
    {
        // 使用本机语言和在线角色的原版公开聊天格式。颜色可由发言者修改，不能单凭颜色认定。
        foreach (var player in Game1.getOnlineFarmers())
        {
            string format=box.formatMessage(player.UniqueMultiplayerID,ChatBox.chatMessage,"\uE000");
            int at=format.LastIndexOf('\uE000');
            if (at>=0 && text.StartsWith(format[..at],StringComparison.Ordinal) &&
                text.EndsWith(format[(at+1)..],StringComparison.Ordinal)) return true;
        }
        return false;
    }

    // 原版保留的是已排版的聊天行。按行对象去重，同样的话重新发送仍有新的序号。
    public static FreeView Read(string currentSession)
    {
        if (!Context.IsWorldReady || Context.IsMainPlayer || Game1.player is not {IsLocalPlayer:true} p ||
            string.IsNullOrEmpty(currentSession)) return null;
        if (session!=currentSession) { feeds.Clear(); session=currentSession; }
        if (!feeds.TryGetValue(p.UniqueMultiplayerID,out var feed)) feeds[p.UniqueMultiplayerID]=feed=new();
        int day=Game1.Date.TotalDays;
        if (feed.day!=day) { feed.day=day; feed.lines.Clear(); }
        if (Game1.chatBox is {} box)
        {
            foreach (var row in box.messages)
            {
                if (feed.seen.TryGetValue(row,out _)) continue;
                feed.seen.Add(row,new object());
                if (row.color==box.messageColor(ChatBox.privateMessage) || row.color==box.messageColor(ChatBox.errorMessage) ||
                    row.color==box.messageColor(ChatBox.userNotificationMessage)) continue;
                string text=ChatMessage.makeMessagePlaintext(row.message,true);
                if (string.IsNullOrWhiteSpace(text) || !PublicLine(box,text)) continue;
                feed.lines.Enqueue(new(++feed.sequence,day,text.Length>240 ? text[..240] : text));
                if (feed.lines.Count>16) feed.lines.Dequeue();
            }
        }
        var names=new List<string>();
        foreach (var e in Farmer.EMOTES) if (!e.hidden) names.Add(e.emoteString);
        return new(feed.lines.ToArray(),MenuStamp(),names.ToArray());
    }

    private readonly SeatBinding binding;
    private readonly JobLedger ledger;
    private readonly JobRequest job;
    private readonly FreeChoice choice;
    private readonly Func<string,bool> validTicket;
    private readonly Func<string,long?> assistantId;
    private readonly long? partner;
    private readonly Func<int,int,bool> reserved;
    private readonly int[] plot;
    private readonly int x,y;
    private readonly Farmer actor;
    private readonly GameLocation origin;
    private readonly long deadline;
    private readonly Dictionary<string,object> facts=new();
    private long sample;
    private SeatWalk walk;
    private Travel travel;
    private object held;
    private int cell;
    private StardewValley.Object expectedDebris;
    private readonly List<int[]> cleared=new(),tilled=new(),skipped=new();
    private FishingRod rod;
    private BobberBar bar;
    private bool hooked,castSeen,emoted;
    private Cabin home;
    private BedFurniture bed;
    private Point? entering;
    private int restAt=-1;
    private float energy;
    private bool right,declined,leaving;
    public string Status { get; private set; }="running";
    public string Reason { get; private set; }="checking";
    public string Outcome { get; private set; }="unknown";
    public object Evidence=>facts;
    public (int X,int Y)? NextTile=>Status!="running" ? null : travel?.NextTile ?? walk?.NextTile ??
        (entering is Point p ? (p.X,p.Y) : null);
    public string NextMap=>NextTile==null ? null : travel?.NextMap ?? job.args.map;

    public FreeActions(SeatBinding binding,JobLedger ledger,JobRequest cmd,long beforeSample,long deadlineMs,
        int[] ownerPlot,FreeChoice choice,Func<string,bool> validTicket=null,Func<int,int,bool> reserved=null,
        Func<string,long?> assistantId=null)
    {
        this.binding=binding;
        this.ledger=ledger;
        this.choice=choice;
        this.validTicket=validTicket;
        this.assistantId=assistantId;
        this.reserved=reserved;
        plot=ownerPlot;
        job=cmd;
        sample=beforeSample;
        deadline=deadlineMs;
        actor=Game1.player;
        origin=Game1.currentLocation;
        if (cmd.op=="emote" && choice?.face!=null) partner=PartnerId();
        var p=cmd.args.tile;
        (x,y)=(p[0],p[1]);
        facts["map"]=cmd.args.map;
        facts["tile"]=p;
        facts["beforeSample"]=beforeSample;
        facts["attempted"]=false;
    }

    public void ReleaseFrame()
    {
        walk?.ReleaseFrame();
        travel?.ReleaseFrame();
        if (held==null || Context.ScreenId!=binding.Screen) return;
        if (ReferenceEquals(held,Game1.input) && (ledger.Active==null || ledger.Active==job)) Booths.ReleaseFrame();
        held=null;
    }

    public void Stop()
    {
        walk?.Stop();
        travel?.Stop();
        ReleaseFrame();
        if (Status=="running") End("cancelled","stopped");
    }

    private string End(string status,string reason,string outcome="unknown")
    {
        Reason=reason;
        Outcome=outcome;
        return Status=status;
    }

    private string Confirm(bool ok,string reason)
    {
        facts["actorConfirmed"]=ok;
        facts["afterSample"]=sample;
        return ok ? End("completed",reason,"done") : End("unknown","effect_unconfirmed");
    }

    private bool Valid()
    {
        if (choice==null || job.args.owner!=job.seat || job.seat is not ("p2" or "p3" or "p4")) return false;
        return job.op switch {
            "say" or "emote"=>choice==new FreeChoice(choice.text,choice.ticket,face:choice.face) &&
                (choice.face==null || job.op=="emote" && choice.face!=job.seat &&
                    choice.face is "p1" or "p2" or "p3" or "p4") &&
                !string.IsNullOrWhiteSpace(choice.text) && choice.text.Length<=(job.op=="say" ? 112 : 22) &&
                !choice.text.TrimStart().StartsWith("/",StringComparison.Ordinal) && !HasControl(choice.text),
            "close_menu"=>choice.menu!=null && choice==new FreeChoice(menu:choice.menu),
            "clear_area" or "till_area"=>choice==new FreeChoice(width:choice.width,height:choice.height) &&
                choice.width is >=1 and <=25 && choice.height is >=1 and <=25 && choice.width*choice.height<=25 &&
                origin!=null && origin==Game1.getFarm() && job.args.map=="Farm" && plot is {Length:4} &&
                x>=plot[0] && y>=plot[1] && (long)x+choice.width-1<=plot[2] && (long)y+choice.height-1<=plot[3] &&
                origin.isTileOnMap(x,y) && origin.isTileOnMap(x+choice.width-1,y+choice.height-1),
            "fish"=>choice.slot>=0 && choice.stamp!=null && choice==new FreeChoice(amount:1,slot:choice.slot,stamp:choice.stamp),
            "rest"=>choice==new FreeChoice(amount:30),
            _=>false
        };
    }

    private static bool HasControl(string text)
    {
        foreach (char c in text) if (char.IsControl(c) || c is '\u2028' or '\u2029') return true;
        return false;
    }

    private long? PartnerId()
    {
        long host=binding.Farm.Host;
        if (host==0 || Game1.MasterPlayer?.UniqueMultiplayerID!=host) return null;
        if (choice.face=="p1") return host;
        if (choice.face is not ("p2" or "p3" or "p4") || choice.face==job.seat) return null;
        long? id=assistantId?.Invoke(choice.face);
        return id!=host ? id : null;
    }

    // 只在原有表情动作执行前转动本席。固定接单时的身份，位置取本屏这一帧。
    private bool FacePartner()
    {
        if (partner is not long id || id==0 || id==actor.UniqueMultiplayerID || PartnerId()!=id ||
            actor.isMoving() || actor.isInBed.Value || actor.toolPower.Value!=0 || actor.toolOverrideFunction!=null ||
            Game1.IsChatting || Game1.textEntry!=null) return false;
        Farmer other=null;
        foreach (var farmer in Game1.getOnlineFarmers())
        {
            if (farmer.UniqueMultiplayerID!=id) continue;
            if (other!=null) return false;
            other=farmer;
        }
        if (other==null || other.currentLocation!=origin || other.passedOut || other.health<=0) return false;
        var tile=other.TilePoint;
        int dx=tile.X-x, dy=tile.Y-y;
        if (!origin.isTileOnMap(tile.X,tile.Y) || Math.Max(Math.Abs(dx),Math.Abs(dy)) is <1 or >2) return false;
        int direction=Math.Abs(dx)>=Math.Abs(dy) ? dx>0 ? 1 : 3 : dy>0 ? 2 : 0;
        actor.faceDirection(direction);
        if (actor.FacingDirection!=direction) return false;
        facts["faced"]=choice.face;
        facts["facing"]=direction;
        return true;
    }

    public string Tick(long newSample,long nowMs)
    {
        if (Status!="running" || Context.ScreenId!=binding.Screen) return Status;
        ReleaseFrame();
        if (!ledger.Owns(job)) return End("cancelled","revoked");
        if (!Context.IsWorldReady || Context.IsMainPlayer || !Context.IsSplitScreen || actor==null ||
            actor!=Game1.player || !actor.IsLocalPlayer || !binding.Owns(Context.ScreenId,actor.UniqueMultiplayerID) ||
            binding.Seat!=job.seat || Game1.Date.TotalDays!=job.day || Game1.timeOfDay>=2200 ||
            Game1.paused || Game1.HostPaused || !Game1.game1.IsActiveNoOverlay || Game1.eventUp ||
            Game1.CurrentEvent!=null || Game1.currentMinigame!=null || actor.passedOut || actor.health<=0)
            return End("interrupted","state_changed");
        if (nowMs>=deadline) return End("interrupted","timeout");
        if (!Valid()) return End("blocked","invalid_choice");
        if (choice.ticket!=null && validTicket?.Invoke(choice.ticket)!=true) return End("cancelled","ticket_changed");
        if (newSample<=sample) return Status;
        long last=sample;
        sample=newSample;
        if (job.op=="rest") return Rest(last,nowMs);
        if (origin==null || Game1.currentLocation!=origin || origin!=actor.currentLocation ||
            origin.NameOrUniqueName!=job.args.map || Game1.locationRequest!=null || Game1.IsFading() ||
            !Booths.CanMoveInput() || Game1.dialogueUp || actor.TemporaryItem!=null || actor.CursorSlotItem!=null)
            return End("interrupted","control_changed");
        if (job.op=="close_menu")
        {
            if (actor.TilePoint!=new Point(x,y) || MenuStamp()!=choice.menu) return End("blocked","menu_changed");
            facts["menu"]=choice.menu;
            facts["attempted"]=true;
            Game1.activeClickableMenu.exitThisMenuNoSound();
            return Confirm(Game1.activeClickableMenu==null,"closed");
        }
        if (rod!=null) return Fish();
        if (!Context.IsPlayerFree || Game1.activeClickableMenu!=null || actor.UsingTool || !actor.CanMove ||
            Game1.freezeControls || actor.isEating || actor.controller!=null || actor.isRidingHorse() || actor.IsSitting())
            return End("interrupted","not_free");
        if (job.op is "clear_area" or "till_area") return Area(last,nowMs);
        if (actor.TilePoint!=new Point(x,y)) return End("blocked","moved");
        if (job.op=="fish") return Fish();
        if (job.op=="say")
        {
            var box=Game1.chatBox;
            if (box==null) return End("blocked","no_chat");
            var old=box.messages.Count>0 ? box.messages[^1] : null;
            facts["attempted"]=true;
            box.textBoxEnter(choice.text);
            return Confirm(Game1.chatBox==box && box.messages.Count>0 && box.messages[^1]!=old &&
                PublicLine(box,ChatMessage.makeMessagePlaintext(box.messages[^1].message,true)),"said");
        }
        if (!emoted)
        {
            if (!actor.CanEmote() || actor.isEmoting || actor.isEmoteAnimating ||
                !Array.Exists(Farmer.EMOTES,e=>!e.hidden && e.emoteString==choice.text))
                return End("blocked","invalid_emote");
            if (choice.face!=null && !FacePartner()) return End("blocked","partner_unavailable");
            facts["emote"]=choice.text;
            facts["attempted"]=emoted=true;
            actor.netDoEmote(choice.text);
        }
        return actor.isEmoting || actor.isEmoteAnimating ? Confirm(true,"emoted") : Status;
    }

    private string Area(long last,long nowMs)
    {
        var farm=(Farm)origin;
        int i=x+cell%choice.width,j=y+cell/choice.width;
        var tile=new Vector2(i,j);
        if (!farm.isTileOnMap(i,j)) return End("blocked","outside_map");
        facts["cleared"]=cleared;
        facts["tilled"]=tilled;
        facts["skipped"]=skipped;
        farm.Objects.TryGetValue(tile,out var item);
        if (walk!=null && item!=expectedDebris) return End("blocked","tile_changed");
        expectedDebris=item;
        bool hoe=item==null && job.op=="till_area" && FarmRoutine.Bare(farm,i,j);
        bool debris=item!=null && (item.IsWeeds() || item.IsTwig() || item.IsBreakableStone()) &&
            Depot.Plain(item) && item.Stack==1 && !farm.terrainFeatures.ContainsKey(tile) &&
            farm.doesTileHaveProperty(i,j,"TouchAction","Back")==null &&
            !farm.IsTileOccupiedBy(tile,CollisionMask.All & ~CollisionMask.Objects);
        if (!hoe && !debris)
        {
            if (walk==null) skipped.Add(new[]{i,j});
            return Advance();
        }
        walk??=new SeatWalk(binding,ledger,job,last,deadline,1,reserved,waypoint:(job.args.map,i,j));
        var movement=walk.Tick(sample,nowMs);
        if (movement=="running") { Reason=walk.Reason;return Status; }
        if (movement!="completed") return End(movement,walk.Reason);
        if (actor.isMoving()) return Status;
        var stand=actor.TilePoint;
        if (Math.Abs(stand.X-i)+Math.Abs(stand.Y-j)!=1 || !float.IsFinite(actor.Stamina) || actor.Stamina<4 ||
            actor.toolPower.Value!=0 || actor.toolOverrideFunction!=null) return End("blocked","unsafe_tool");
        int slot=hoe ? FarmRoutine.ToolSlot<Hoe>(actor) : item.IsBreakableStone()
            ? FarmRoutine.ToolSlot<Pickaxe>(actor) : FarmRoutine.ToolSlot<Axe>(actor);
        if (slot<0) return End("blocked","missing_tool");
        var tool=(Tool)actor.Items[slot];
        actor.CurrentToolIndex=slot;
        actor.faceDirection(i>stand.X ? 1 : i<stand.X ? 3 : j>stand.Y ? 2 : 0);
        var previous=actor.lastClick;
        actor.lastClick=tile*64+new Vector2(32,32);
        var aim=actor.GetToolLocation();
        if (actor.CurrentTool!=tool || (int)aim.X/64!=i || (int)aim.Y/64!=j ||
            (hoe ? !FarmRoutine.Bare(farm,i,j) : !farm.Objects.TryGetValue(tile,out var now) || now!=item))
        {
            actor.lastClick=previous;
            return End("blocked","aim_changed");
        }
        uint hoed=Game1.stats.DirtHoed;
        facts["attempted"]=true;
        Farmer.useTool(actor);
        if (tool.getLastFarmerToUse()!=actor || farm.Objects.ContainsKey(tile) || hoe &&
            (Game1.stats.DirtHoed!=hoed+1 || !farm.terrainFeatures.TryGetValue(tile,out var dirt) ||
             dirt is not HoeDirt {crop:null})) return End("unknown","strike_unconfirmed");
        if (hoe) tilled.Add(new[]{i,j});
        else
        {
            cleared.Add(new[]{i,j});
            expectedDebris=null;
            if (job.op=="till_area") return Status;
        }
        return Advance();
    }

    private string Advance()
    {
        walk?.Stop();
        walk=null;
        if (++cell<choice.width*choice.height) return Status;
        return cleared.Count+tilled.Count>0 ? Confirm(true,"area_checked") : End("completed","nothing_to_do","skipped");
    }

    private string Hold(bool accepted)
    {
        if (!accepted) return End("interrupted","input_busy");
        held=Game1.input;
        return Status;
    }

    private string Fish()
    {
        if (actor.TilePoint!=new Point(x,y) || choice.slot>=actor.Items.Count ||
            actor.Items[choice.slot] is not FishingRod current || current.GetType()!=typeof(FishingRod) ||
            Depot.Stamp(current)!=choice.stamp) return End("blocked","rod_changed");
        if (rod==null)
        {
            if (actor.freeSpotsInInventory()<1 || actor.isMoving() || !float.IsFinite(actor.Stamina) || actor.Stamina<8 ||
                !origin.canFishHere() || current.isFishing || current.isTimingCast || current.isCasting || current.isReeling ||
                current.fishCaught || current.recastTimerMs>0 || current.pullingOutOfWater || current.castedButBobberStillInAir)
                return End("blocked","cannot_cast");
            int direction=-1;
            for (int d=0;d<4 && direction<0;d++)
            {
                int dx=d==1 ? 1 : d==3 ? -1 : 0,dy=d==2 ? 1 : d==0 ? -1 : 0;
                bool water=false,pond=false;
                for (int n=1;n<=6;n++)
                {
                    int i=x+dx*n,j=y+dy*n;
                    if (!origin.isTileOnMap(i,j)) break;
                    water|=origin.isTileFishable(i,j);
                    pond|=origin.isTileBuildingFishable(i,j);
                }
                if (water && !pond) direction=d;
            }
            if (direction<0) return End("blocked","no_water");
            actor.CurrentToolIndex=choice.slot;
            if (actor.CurrentTool!=current) return End("blocked","rod_changed");
            actor.faceDirection(direction);
            rod=current;
            facts["attempted"]=true;
            facts["casts"]=1;
            Reason="casting";
            return Hold(Booths.HoldLeft());
        }
        if (rod!=current || actor.CurrentTool!=rod || rod.fromFishPond || rod.getLastFarmerToUse()!=actor)
            return End("unknown","rod_changed");
        if (Game1.activeClickableMenu is BobberBar b)
        {
            if ((!hooked && !(castSeen && rod.isReeling)) || bar!=null && bar!=b)
                return End("interrupted","foreign_bar");
            bar=b;
            return b.fadeOut || b.handledFishResult ? Status : Hold(Booths.PressBar(b));
        }
        if (Game1.activeClickableMenu!=null) return End("interrupted","unexpected_menu");
        if (rod.fishCaught)
        {
            string id=rod.whichFish?.QualifiedItemId;
            if (id==null || !castSeen) return End("unknown","unknown_fish");
            int Count()
            {
                int total=0;
                foreach (var item in actor.Items) if (item?.QualifiedItemId==id) total+=item.Stack;
                return total;
            }
            int before=Count(),amount=Math.Max(1,rod.numberOfFishCaught);
            rod.doneHoldingFish(actor,false);
            int delta=Count()-before;
            facts["itemId"]=id;
            facts["itemDelta"]=delta;
            return Confirm(delta==amount,"caught");
        }
        castSeen|=rod.isTimingCast || rod.isCasting || rod.castedButBobberStillInAir || rod.isFishing;
        if (rod.isTimingCast) return rod.castingPower>=.86f ? Status : Hold(Booths.HoldLeft());
        if (!hooked && rod.isNibbling && !rod.hit)
        {
            hooked=true;
            Reason="hooking";
            return Hold(Booths.HoldLeft());
        }
        if (!actor.UsingTool && !rod.isFishing && !rod.isCasting && !rod.castedButBobberStillInAir &&
            !rod.hit && !rod.isReeling && !rod.pullingOutOfWater) return End("unknown","no_verified_catch");
        return Status;
    }

    private string Rest(long last,long nowMs)
    {
        if (home==null)
        {
            home=Travel.Home(actor);
            if (home==null || home.NameOrUniqueName!=job.args.map || home.GetPlayerBedSpot()!=new Point(x,y) ||
                home.GetPlayerBed()==null) return End("blocked","wrong_bed");
            if (Game1.currentLocation!=home)
                travel=new Travel(binding,ledger,job,last,deadline,reserved,home.NameOrUniqueName);
        }
        if (travel!=null)
        {
            var result=travel.Tick(sample,nowMs);
            if (result!="completed") return End(result,travel.Reason);
            travel=null;
            home=Travel.Home(actor);
            return Status;
        }
        if (home==null || Travel.Home(actor)!=home || home.NameOrUniqueName!=job.args.map ||
            actor.currentLocation!=home || Game1.currentLocation!=home || home.GetPlayerBedSpot()!=new Point(x,y) ||
            home.GetPlayerBed() is not {} current || bed!=null && bed!=current ||
            BedFurniture.GetBedAtTile(home,x,y)!=current || !Booths.CanMoveInput() || actor.UsingTool ||
            Game1.locationRequest!=null || actor.isEating || actor.controller!=null || actor.TemporaryItem!=null ||
            actor.CursorSlotItem!=null || actor.isRidingHorse() || actor.IsSitting()) return End("interrupted","bed_changed");
        bed=current;
        var p=actor.TilePoint;
        var at=BedFurniture.GetBedAtTile(home,p.X,p.Y);
        bool onBed=p==new Point(x,y) && actor.isInBed.Value;
        int minutes=Game1.timeOfDay/100*60+Game1.timeOfDay%100;
        if (onBed && restAt<0)
        {
            restAt=minutes;
            energy=actor.Stamina;
            facts["attempted"]=true;
            facts["energyBefore"]=energy;
        }
        if (Game1.activeClickableMenu is DialogueBox prompt && onBed && Bedtime.SleepPrompt())
        {
            if (declined || !Festivals.Question(prompt,"Sleep","Yes","No")) return Status;
            declined=true;
            return Festivals.Click(prompt,1) ? Status : End("unknown","decline_unconfirmed");
        }
        if (Game1.activeClickableMenu!=null || Game1.dialogueUp || !Context.IsPlayerFree || !actor.CanMove)
            return End("interrupted","control_changed");
        if (restAt>=0)
        {
            if (minutes<restAt || !leaving && !onBed) return End("interrupted","left_bed");
            if (minutes-restAt<30) { Reason="resting"; return Status; }
            leaving=true;
            if (at==null && !actor.isInBed.Value)
            {
                facts["minutes"]=minutes-restAt;
                facts["energyAfter"]=actor.Stamina;
                bool recovered=actor.Stamina>energy || actor.Stamina==energy && energy>=actor.MaxStamina;
                return Confirm(minutes-restAt==30 && recovered,"rested");
            }
        }
        var bounds=bed.GetBoundingBox();
        int side=right ? bounds.Right/64 : bounds.Left/64-1;
        if (at==null && !leaving)
        {
            walk??=new SeatWalk(binding,ledger,job,last,deadline,reserved:reserved,waypoint:(job.args.map,side,y));
            string state=walk.Tick(sample,nowMs);
            if (!right && state=="blocked" && walk.Reason is "no_path" or "invalid_target")
            { walk=null;right=true;return Status; }
            if (state!="completed") return End(state,walk.Reason);
        }
        int dir=Math.Sign((leaving ? side : x)-p.X);
        if (dir==0) return Status;
        var next=new Point(p.X+dir,p.Y);
        if (p.Y!=y || !home.isTileOnMap(next.X,next.Y) || !leaving && BedFurniture.GetBedAtTile(home,next.X,next.Y)!=bed ||
            home.doesTileHaveProperty(next.X,next.Y,"TouchAction","Back") is {} action &&
            (action!="Sleep" || next.X!=x)) return End("blocked","unsafe_bed_step");
        if (reserved?.Invoke(next.X,next.Y)==true || home.IsTileOccupiedBy(next.ToVector2(),CollisionMask.Characters))
            return Status;
        foreach (var other in home.farmers) if (other!=actor && other.TilePoint==next) return Status;
        entering=next;
        int offset=y*64+32-actor.StandingPixel.Y;
        return Hold(Booths.HoldMove(Math.Abs(offset)>3 ? offset>0 ? 2 : 0 : dir>0 ? 1 : 3));
    }
}
