using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using Microsoft.Xna.Framework;
using StardewModdingAPI;
using StardewValley;
using StardewValley.Menus;
using StardewValley.Quests;
using Stock = StardewValley.Object;

namespace StardewBridge;

internal sealed record VisitGift(string id,int slot,int quality,int count,string stamp);
internal sealed record VisitTarget(string name,VisitGift gift=null);

internal sealed class Visit : IJobAction
{
    private readonly SeatBinding binding;
    private readonly JobLedger ledger;
    private readonly JobRequest job;
    private readonly Farmer actor;
    private readonly VisitTarget target;
    private readonly Func<VisitTarget,bool> authorized;
    private readonly Func<int,int,bool> reserved;
    private readonly long deadline;
    private readonly Point tile;
    private readonly Dictionary<string,object> facts=new();
    private readonly List<Point> sides=new();
    private VisitGift Gift=>target?.gift;
    private long last;
    private NPC npc;
    private GameLocation map;
    private Travel travel;
    private SeatWalk walk;
    private Stock item;
    private bool attempted,accepted,verified;
    private int given,week,received;
    private (int Slot,string Id,string Stamp,int Quality,int Count)[] untouched;
    private DialogueBox box;
    private Dialogue dialogue;
    private (int,int)? advanced;
    public string Status { get; private set; }="running";
    public string Reason { get; private set; }="starting";
    public string Outcome=>verified ? "done" : "unknown";
    public object Evidence=>facts;
    public (int X,int Y)? NextTile=>Status=="running" ? travel?.NextTile ?? walk?.NextTile : null;
    public string NextMap=>NextTile.HasValue ? travel?.NextMap ?? job.args.map : null;

    public Visit(SeatBinding binding,JobLedger ledger,JobRequest cmd,long beforeSample,long deadlineMs,
        VisitTarget target,Func<VisitTarget,bool> authorized,Func<int,int,bool> reserved=null)
    {
        this.binding=binding;
        this.ledger=ledger;
        job=cmd;
        actor=Game1.player;
        this.target=target;
        this.authorized=authorized;
        this.reserved=reserved;
        last=beforeSample;
        deadline=deadlineMs;
        var p=cmd.args.tile;
        tile=new(p[0],p[1]);
    }

    private static bool Public(string name)=>name is "Town" or "Beach" or "Forest" or "Mountain"
        or "SeedShop" or "Blacksmith" or "Saloon" or "FishShop" or "ScienceHouse" or "AnimalShop";

    private static bool Available(Farmer who,NPC person)=>person!=null && person.IsVillager &&
        !string.IsNullOrWhiteSpace(person.Name) && person.CanSocialize && !person.IsInvisible &&
        person.canTalk() && !person.isSleeping.Value && person.currentLocation!=null &&
        who.spouse!=person.Name && !(person.Name=="Leo" && person.GetUnseenLeoEvent()!=null) &&
        !(person.Name=="Krobus" && who.hasQuest("28"));

    // 不探查未知喜好。白名单和原 Neighbors 一致，标记来自本屏物品实例。
    private static bool Eligible(Farmer who,NPC person,Stock o)=>
        o!=null && Depot.Safe(o) && !o.isLostItem && string.IsNullOrEmpty(o.SetFlagOnPickup) &&
        o.Stack is >0 and <=999 && o.Stack<=o.maximumStackSize() && o.canBeGivenAsGift() &&
        o.QualifiedItemId is "(O)18" or "(O)24" or "(O)192" or "(O)256" or "(O)260" or "(O)266"
            or "(O)272" or "(O)278" or "(O)591" &&
        person.CanReceiveGifts() && !person.isDivorcedFrom(who) && who.hasGiftTasteBeenRevealed(person,o.ItemId) &&
        person.getGiftTasteForThisItem(o) is NPC.gift_taste_love or NPC.gift_taste_like;

    // 候选只供预览，不代表已取得日程额度或允许消耗目标物资。
    public static object[] Choices()
    {
        if(!Context.IsWorldReady || Context.IsMainPlayer || !Context.IsSplitScreen ||
            Game1.player is not {IsLocalPlayer:true} who || Game1.eventUp || Game1.currentMinigame!=null ||
            Game1.CurrentEvent!=null || Game1.isFestival() || Game1.farmEvent!=null ||
            Game1.activeClickableMenu!=null || Game1.dialogueUp || Social.HasProposal(who)) return Array.Empty<object>();
        var result=new List<object>();
        foreach(var group in Utility.getAllVillagers().Where(p=>p!=null).GroupBy(p=>p.Name))
        {
            if(group.Count()!=1) continue;
            var person=group.First();
            if(!Available(who,person) || !Public(person.currentLocation.NameOrUniqueName) ||
                person.currentLocation.NameOrUniqueName=="Saloon" && Game1.timeOfDay<1200) continue;
            who.friendshipData.TryGetValue(person.Name,out var f);
            if(f?.TalkedToToday==true) continue;
            bool birthday=person.isBirthday();
            VisitGift gift=null;
            bool loved=false;
            if((f?.GiftsToday??0)==0 && (birthday || (f?.GiftsThisWeek??0)<2))
            {
                for(int i=0;i<who.Items.Count && i<who.MaxItems;i++)
                {
                    if(who.Items[i] is not Stock o || !Eligible(who,person,o)) continue;
                    loved=person.getGiftTasteForThisItem(o)==NPC.gift_taste_love;
                    if(gift==null || loved) gift=new(o.QualifiedItemId,i,o.Quality,o.Stack,Depot.Stamp(o));
                    if(loved) break;
                }
            }
            var p=person.TilePoint;
            result.Add(new {name=person.Name,label=person.displayName,map=person.currentLocation.NameOrUniqueName,
                tile=new[]{p.X,p.Y},birthday,points=f?.Points??0,given=f?.GiftsToday??0,gift,loved});
        }
        return result.ToArray();
    }

    public void ReleaseFrame()
    {
        travel?.ReleaseFrame();
        walk?.ReleaseFrame();
    }
    public void Stop()
    {
        travel?.Stop();
        walk?.Stop();
        if(Status=="running") Report("cancelled","stopped");
    }

    private string Report(string status,string reason)
    {
        Reason=reason;
        return Status=status;
    }

    private bool Local()=>Context.IsWorldReady && Context.IsSplitScreen && !Context.IsMainPlayer &&
        actor==Game1.player && actor!=null && actor.IsLocalPlayer && binding.Seat==job.seat &&
        binding.Owns(Context.ScreenId,actor.UniqueMultiplayerID) && job.day==Game1.Date.TotalDays &&
        job.farmer==actor.UniqueMultiplayerID.ToString(CultureInfo.InvariantCulture) &&
        job.save==binding.Farm.Save && job.args.owner==job.seat && !Game1.eventUp && Game1.CurrentEvent==null &&
        !Game1.isFestival() && Game1.farmEvent==null && Game1.currentMinigame==null && !Game1.HostPaused &&
        Game1.game1.IsActiveNoOverlay && !Game1.paused && !Social.HasProposal(actor) && actor.health>0 &&
        !actor.UsingTool && !actor.isEating && !actor.isRidingHorse() && !actor.IsSitting() &&
        actor.CursorSlotItem==null && actor.TemporaryItem==null && Booths.CanMoveInput(true);

    private bool SameNpc(NPC person,GameLocation place)
    {
        if(!Available(actor,person) || person.currentLocation!=place || person.Name!=target.name ||
            place.NameOrUniqueName!=job.args.map || person.TilePoint!=tile) return false;
        int matches=0;
        foreach(var current in place.characters)
        {
            if(current?.Name!=target.name) continue;
            if(!ReferenceEquals(person,current)) return false;
            matches++;
        }
        return matches==1;
    }

    private bool SameGift(NPC person)
    {
        if(Gift==null) return true;
        if(Gift.slot<0 || Gift.slot>=actor.Items.Count || Gift.slot>=actor.MaxItems ||
            actor.Items[Gift.slot] is not Stock selected || selected.QualifiedItemId!=Gift.id ||
            Gift.quality!=0 || selected.Quality!=Gift.quality || selected.Stack!=Gift.count ||
            Depot.Stamp(selected)!=Gift.stamp || item!=null && !ReferenceEquals(item,selected)) return false;
        item=selected;
        return Eligible(actor,person,item);
    }

    // 出发前只选一次远处目标。仅在本单最后一次过门已核实后，允许用整张新地图中的本地实例。
    private string CheckTarget(GameLocation loaded=null)
    {
        NPC person=npc;
        GameLocation place=map;
        if(person==null || loaded!=null)
        {
            person=null;
            foreach(var candidate in Utility.getAllVillagers())
            {
                if(candidate?.Name!=target.name) continue;
                if(person!=null) return "ambiguous_target";
                person=candidate;
            }
            place=person?.currentLocation;
            if(place==null) return "absent";
            if(loaded!=null && place!=loaded) return "target_changed";
        }
        if(!SameNpc(person,place)) return "target_changed";
        actor.friendshipData.TryGetValue(person.Name,out var f);
        if(f?.TalkedToToday==true || Gift!=null && ((f?.GiftsToday??0)>0 ||
            (f?.GiftsThisWeek??0)>=2 && !person.isBirthday())) return "already_visited";
        if(!SameGift(person)) return "gift_changed";
        if(loaded!=null && !untouched.SequenceEqual(Others())) return "inventory_changed";
        npc=person;
        map=place;
        return null;
    }

    // 原版先询问任务与订单，可能按整份交货量扣物。只调用原版的 probe 检查，命中即交还玩家。
    private bool OtherAction()
    {
        foreach(var q in actor.questLog)
            if(q!=null && (item==null ? q is not SocializeQuest && q.OnNpcSocialized(npc,true)
                    : q.OnItemOfferedToNpc(npc,item,true))) return true;
        if(item!=null && actor.team.specialOrders!=null)
            foreach(var order in actor.team.specialOrders)
                if(order?.onItemDelivered is { } handlers)
                    foreach(Func<Farmer,NPC,Item,bool,int> handler in handlers.GetInvocationList())
                        if(handler(actor,npc,item,true)>0) return true;
        return false;
    }

    private bool Near() => Math.Abs(actor.TilePoint.X-tile.X)+Math.Abs(actor.TilePoint.Y-tile.Y)==1;

    private string Approach(long previous,long now)
    {
        if(walk==null)
        {
            if(sides.Count==0)
            {
                int Distance(Point p)=>Math.Abs(p.X-actor.TilePoint.X)+Math.Abs(p.Y-actor.TilePoint.Y);
                foreach(var p in new[]{new Point(tile.X-1,tile.Y),new(tile.X+1,tile.Y),
                    new(tile.X,tile.Y-1),new(tile.X,tile.Y+1)})
                    if(map.isTileOnMap(p.X,p.Y) && map.isTilePassable(new Vector2(p.X,p.Y))) sides.Add(p);
                sides.Sort((a,b)=>Distance(b).CompareTo(Distance(a)));
                if(sides.Count==0) return Report("blocked","no_path");
            }
            var goal=sides[^1];
            sides.RemoveAt(sides.Count-1);
            walk=new SeatWalk(binding,ledger,job,previous,deadline,reserved:reserved,searchBudget:12000,
                waypoint:(job.args.map,goal.X,goal.Y));
        }
        string state=walk.Tick(last,now);
        if(sides.Count>0 && (state=="blocked" && walk.Reason=="no_path" ||
            state=="running" && walk.Reason=="occupied"))
        {
            walk=null;
            return Report("running","other_side");
        }
        if(state!="completed") return Report(state,walk.Reason);
        if(!Near()) return Report("interrupted","displaced");
        if(actor.isMoving() || npc.isMoving()) return Report("running","standing");
        return Interact();
    }

    private int Received()=>item!=null && actor.giftedItems.TryGetValue(npc.Name,out var row) &&
        row.TryGetValue(item.ItemId,out int n) ? n : 0;

    private IEnumerable<(int Slot,string Id,string Stamp,int Quality,int Count)> Others()
    {
        for(int i=0;i<actor.Items.Count;i++)
            if(i!=Gift?.slot && actor.Items[i] is Item o)
                yield return (i,o.QualifiedItemId,Depot.Stamp(o),o.Quality,o.Stack);
    }

    // 原版 prepareCurrentDialogueForDisplay 可在显示一页时触发事件、信件或物品。
    // 仅用脚本标记排除有副作用的页，不通过对白内容推断交互结果。
    private bool Plain(Dialogue d)=>d?.speaker==npc && d.onFinish==null && d.answerQuestionBehavior==null &&
        !d.isCurrentDialogueAQuestion() && d.getNPCResponseOptions() is not { Count:>0 } &&
        d.dialogues.All(line=>line.SideEffects==null && line.Text is string t &&
            !t.Contains(Dialogue.dialogueEvent,StringComparison.Ordinal) &&
            !t.Contains(Dialogue.dialogueRunAction,StringComparison.Ordinal) && !t.Contains('}') && !t.Contains('['));

    private string Interact()
    {
        if(OtherAction()) return Report("blocked","other_action");
        if(item==null && npc.CurrentDialogue.TryPeek(out var pending) && !Plain(pending))
            return Report("interrupted","needs_player");
        int old=actor.CurrentToolIndex;
        if(old<0 || old>=actor.Items.Count || old>=actor.MaxItems || actor.netItemStowed.Value)
            return Report("blocked","hands_busy");
        int selected=Gift?.slot ?? old;
        if(Gift==null && actor.CurrentItem is not (null or Tool))
        {
            for(selected=0;selected<actor.Items.Count && selected<actor.MaxItems;selected++)
                if(actor.Items[selected] is null or Tool) break;
            if(selected>=actor.Items.Count || selected>=actor.MaxItems) return Report("blocked","hands_busy");
        }
        actor.friendshipData.TryGetValue(npc.Name,out var f);
        given=f?.GiftsToday??0;
        week=f?.GiftsThisWeek??0;
        received=Received();
        untouched=Others().ToArray();
        facts["target"]=target;
        facts["map"]=job.args.map;
        facts["tile"]=job.args.tile;
        facts["stand"]=new[]{actor.TilePoint.X,actor.TilePoint.Y};
        facts["beforeSample"]=last;
        facts["givenBefore"]=given;
        facts["weekBefore"]=week;
        facts["bagBefore"]=Gift?.count;
        facts["itemBefore"]=received;
        try
        {
            if(selected!=old) actor.CurrentToolIndex=selected;
            if(actor.CurrentToolIndex!=selected || !ReferenceEquals(actor.ActiveObject,item) || !SameGift(npc))
                return Report("blocked","hands_changed");
            facts["attempted"]=attempted=true;
            accepted=item!=null ? npc.tryToReceiveActiveObject(actor,false) : npc.checkAction(actor,map);
            facts["accepted"]=accepted;
            box=Game1.activeClickableMenu as DialogueBox;
            dialogue=box?.characterDialogue;
            return Report("running","observing");
        }
        catch(Exception error)
        {
            facts["error"]=error.GetType().Name;
            return Report("unknown","interaction_failed");
        }
        finally
        {
            if(old!=selected && Context.ScreenId==binding.Screen && Game1.player==actor && actor.CurrentToolIndex==selected)
                actor.CurrentToolIndex=old;
        }
    }

    private string Observe()
    {
        if(!verified)
        {
            actor.friendshipData.TryGetValue(npc.Name,out var f);
            int today=f?.GiftsToday??0, thisWeek=f?.GiftsThisWeek??0, count=Received();
            var left=Gift!=null && Gift.slot<actor.Items.Count ? actor.Items[Gift.slot] : null;
            bool same=Gift!=null && ReferenceEquals(left,item) && left.QualifiedItemId==Gift.id &&
                left.Quality==Gift.quality && Depot.Stamp(left)==Gift.stamp && Depot.Safe(left);
            bool unchanged=untouched.SequenceEqual(Others());
            bool talked=f?.TalkedToToday==true;
            facts["afterSample"]=last;
            facts["givenAfter"]=today;
            facts["weekAfter"]=thisWeek;
            facts["itemAfter"]=count;
            facts["bagAfter"]=left?.Stack??0;
            facts["talked"]=talked;
            facts["otherSlotsUnchanged"]=unchanged;
            bool counters=today==given && thisWeek==week && count==received;
            if(!accepted && unchanged && !talked && counters && (Gift==null || same && left.Stack==Gift.count))
                return Report("blocked","refused");
            verified=accepted && unchanged && (Gift==null ? talked && counters :
                today==given+1 && thisWeek==week+1 && count==received+1 &&
                (Gift.count==1 ? left==null : same && left.Stack==Gift.count-1));
            facts["actorConfirmed"]=verified;
            if(!verified) return Report("unknown","effect_unclear");
        }
        if(Game1.afterDialogues!=null) return Report("interrupted","needs_player");
        if(Game1.activeClickableMenu==null && !Game1.dialogueUp)
            return Report("completed",Gift==null ? "talked" : "gifted");
        // 只翻本次交互产生、同一人物的普通对白。选项、脚本和替换后的菜单都留给玩家。
        if(box==null || Game1.activeClickableMenu!=box || box.GetChildMenu()!=null || box.isQuestion ||
            box.responses is { Length:>0 } || dialogue==null || box.characterDialogue!=dialogue || !Plain(dialogue))
            return Report("interrupted","needs_player");
        var page=(dialogue.currentDialogueIndex,box.characterDialoguesBrokenUp?.Count??0);
        if(advanced!=page && !box.transitioning && box.safetyTimer<=0 &&
            box.characterIndexInDialogue>=box.getCurrentString().Length-1)
        {
            advanced=page;
            box.receiveLeftClick(box.x+box.width/2,box.y+box.height/2);
        }
        return Report("running","dialogue");
    }

    public string Tick(long sample,long nowMs)
    {
        if(Context.ScreenId!=binding.Screen) return Status;
        ReleaseFrame();
        if(Status!="running") return Status;
        if(!binding.Bound || !ledger.Owns(job)) return Report("cancelled","revoked");
        if(!Local()) return Report("interrupted","control_changed");
        if(nowMs>=deadline && travel==null) return Report(attempted ? "unknown" : "blocked","timeout");
        if(sample<=last) return Status;
        long previous=last;
        last=sample;
        if(job.op is not ("visit" or "talk") || job.op=="talk" && Gift!=null ||
            string.IsNullOrWhiteSpace(target?.name) || !Public(job.args.map) || authorized?.Invoke(target)!=true)
            return Report(attempted ? "interrupted" : "blocked","not_allowed");
        if(attempted)
        {
            if(Game1.currentLocation!=map || actor.currentLocation!=map || Game1.locationRequest!=null ||
                Game1.IsFading() || !SameNpc(npc,map) || !Near()) return Report("interrupted","scene_changed");
            return Observe();
        }
        int time=Game1.timeOfDay;
        if(job.args.map=="Saloon" && time<1200 || job.op=="visit" &&
            (time<900 || time>=1700 || npc==null && time>=1530))
            return Report("blocked","outside_window");
        var current=Game1.currentLocation;
        bool first=npc==null;
        bool loading=travel!=null && current!=map && current?.NameOrUniqueName==job.args.map &&
            actor.currentLocation==current;
        if(loading)
        {
            if(npc.Name!=target.name || npc.TilePoint!=tile || map.NameOrUniqueName!=job.args.map)
                return Report("blocked","target_changed");
        }
        else if(CheckTarget() is string failure) return Report("blocked",failure);
        if(first && map!=current)
        {
            if(current?.NameOrUniqueName==job.args.map) return Report("blocked","target_changed");
            untouched=Others().ToArray();
            travel=new Travel(binding,ledger,job,previous,deadline,reserved,job.args.map);
        }
        if(travel!=null)
        {
            if(job.op=="visit" && time>=1600) return Report("blocked","late_travel");
            string state=travel.Tick(sample,nowMs);
            if(state!="completed") return Report(state,travel.Reason);
            travel=null;
            if(loading && CheckTarget(current) is string changed) return Report("blocked",changed);
            return Report("running","arrived");
        }
        if(Game1.currentLocation!=map || actor.currentLocation!=map || Game1.locationRequest!=null ||
            Game1.IsFading() || Game1.afterDialogues!=null || Game1.activeClickableMenu!=null ||
            Game1.dialogueUp || !Context.IsPlayerFree || !actor.CanMove || Game1.freezeControls || actor.controller!=null)
            return Report("interrupted","scene_changed");
        return Approach(previous,nowMs);
    }
}
