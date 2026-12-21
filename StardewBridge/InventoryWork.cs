using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using System.Runtime.CompilerServices;
using Microsoft.Xna.Framework;
using StardewModdingAPI;
using StardewValley;
using StardewValley.Objects;

namespace StardewBridge;

// 一单只移动一堆中的指定数量，合堆也要核对目标实例。日程另带房主侧箱与箱内堆的标记。
internal sealed record InventoryMove(string chest,string id,int quality,int slot,string stamp,int count,int quantity,
    int destSlot,int destCount,string destStamp=null,string depot=null,string depotItem=null);

internal sealed class InventoryWork : IJobAction
{
    private readonly SeatBinding binding;
    private readonly JobLedger ledger;
    private readonly JobRequest job;
    private readonly InventoryMove move;
    private readonly Func<Depot> currentDepot;
    private readonly Depot depot;
    private readonly long deadline,owner;
    private readonly Farmer actor;
    private readonly GameLocation map;
    private readonly Chest box;
    private readonly int x,y;
    private readonly bool taking;
    private readonly Dictionary<string,object> facts=new();
    // NetMutex 只保存一个等待者。撤销后仍等它自己的回调释放，不能让新单覆盖旧回调。
    private static readonly ConditionalWeakTable<Chest,InventoryWork> pending=new();
    private bool waiting,checkedOnce;
    private long sample,bagBefore,chestBefore;
    public string Status { get; private set; }="running";
    public string Reason { get; private set; }="checking";
    public string Outcome { get; private set; }="unknown";
    public object Evidence=>facts;

    public InventoryWork(SeatBinding binding, JobLedger ledger, JobRequest cmd, long beforeSample, long deadlineMs,
        InventoryMove move, Func<Depot> currentDepot)
    {
        this.binding=binding;
        this.ledger=ledger;
        job=cmd;
        this.move=move;
        this.currentDepot=currentDepot;
        if (cmd.op is "depot_store" or "depot_take") depot=currentDepot?.Invoke();
        sample=beforeSample;
        deadline=deadlineMs;
        actor=Game1.player;
        map=Game1.currentLocation;
        var p=cmd.args.tile;
        (x,y)=(p[0],p[1]);
        box=At(map,x,y);
        owner=box?.owner.Value??0;
        taking=cmd.op is "take" or "depot_take";
    }

    private static Chest At(GameLocation location,int x,int y)
    {
        var tile=new Vector2(x,y);
        return location!=null && location.isTileOnMap(x,y) && location.Objects.TryGetValue(tile,out var item) &&
            item is Chest c && Depot.Ordinary(c,location,tile) ? c : null;
    }

    public static object[] Nearby()
    {
        var result=new List<object>();
        if (!Context.IsWorldReady || Context.IsMainPlayer || !Game1.player.IsLocalPlayer) return result.ToArray();
        var p=Game1.player.TilePoint;
        var here=Game1.currentLocation;
        for(int x=p.X-1;x<=p.X+1;x++)
        for(int y=p.Y-1;y<=p.Y+1;y++)
        {
            if (x==p.X && y==p.Y || At(here,x,y) is not Chest chest) continue;
            int capacity=chest.GetActualCapacity();
            var items=new List<object>();
            var emptySlots=new List<int>();
            for(int i=0;i<chest.Items.Count;i++)
                if (chest.Items[i] is Item item) items.Add(Depot.ItemView(item,i));
                else emptySlots.Add(i);
            // 箱内数组按需增长，只允许在末尾追加一格。
            if (chest.Items.Count<capacity) emptySlots.Add(chest.Items.Count);
            result.Add(new {map=here.NameOrUniqueName,x,y,stamp=Depot.Stamp(chest),
                locked=chest.GetMutex().IsLocked() || pending.TryGetValue(chest,out _),capacity,
                space=Math.Max(0,capacity-items.Count),emptySlots,items});
        }
        return result.ToArray();
    }

    private string End(string status,string reason)
    {
        Reason=reason;
        if (status=="completed") Outcome="done";
        return Status=status;
    }

    public void Stop()
    {
        if (Status=="running") End("cancelled","stopped");
    }

    private bool Local() => Context.IsWorldReady && !Context.IsMainPlayer && Context.IsSplitScreen &&
        actor!=null && actor==Game1.player && actor.IsLocalPlayer && binding.Seat==job.seat &&
        job.farmer==actor.UniqueMultiplayerID.ToString(CultureInfo.InvariantCulture) &&
        binding.Owns(Context.ScreenId,actor.UniqueMultiplayerID) && Game1.Date.TotalDays==job.day &&
        map!=null && map==Game1.currentLocation && map==actor.currentLocation && map.NameOrUniqueName==job.args.map &&
        Context.IsPlayerFree && !Game1.paused && !Game1.HostPaused && !Game1.IsFading() && !Game1.eventUp &&
        Game1.locationRequest==null && Game1.currentMinigame==null && Game1.activeClickableMenu==null &&
        !Game1.dialogueUp && actor.CanMove && !actor.UsingTool && !actor.isMoving() && !actor.isEating &&
        actor.CursorSlotItem==null && actor.TemporaryItem==null;

    private bool SameBox()
    {
        var p=actor.TilePoint;
        return Math.Max(Math.Abs((long)p.X-x),Math.Abs((long)p.Y-y))==1 &&
            box!=null && ReferenceEquals(At(map,x,y),box) && Depot.Stamp(box)==move.chest && box.owner.Value==owner;
    }

    private long Count(IList<Item> items)
    {
        long total=0;
        foreach (var item in items)
            if (item!=null && item.QualifiedItemId==move.id && item.Quality==move.quality) total+=item.Stack;
        return total;
    }

    private bool Matches(Item item,int count,string stamp) => count==0 ? item==null && stamp==null :
        Depot.Plain(item) && !item.isLostItem && string.IsNullOrEmpty(item.SetFlagOnPickup) &&
        item.QualifiedItemId==move.id && item.Stack==count && item.Quality==move.quality &&
        count<=item.maximumStackSize() && Depot.Stamp(item)==stamp;

    private bool Authorized()
    {
        if (job.args.owner!=job.seat) return false;
        // 玩家确认的单次操作不借用日程补给箱许可。
        if (job.op is "take" or "store") return move.depot==null && move.depotItem==null;
        if (map!=Game1.getFarm() || move.quality!=0 || job.op switch {
            "depot_take" => move.id!="(O)196" || move.quantity>4 || move.destSlot>=12,
            "depot_store" => move.id is not ("(O)390" or "(O)388" or "(O)771" or "(O)92" or "(O)382" or
                "(O)378" or "(O)380" or "(O)766" or "(O)767" or "(O)684"),
            _ => true
        }) return false;
        if (depot==null || currentDepot()!=depot) return false;
        var host=depot.Authorized(move.depot,x,y);
        if (host==null || host.owner.Value!=owner || host.QualifiedItemId!=box.QualifiedItemId ||
            Count(host.Items)!=Count(box.Items)) return false;
        int slot=taking ? move.slot : move.destSlot;
        return slot>=0 && slot<=host.Items.Count &&
            Matches(slot==host.Items.Count ? null : host.Items[slot],taking ? move.count : move.destCount,move.depotItem);
    }

    private string Check()
    {
        if (move==null || move.count is <1 or >999 || move.quantity<1 || move.quantity>move.count ||
            move.destCount is <0 or >999 || move.slot<0 || move.destSlot<0 ||
            string.IsNullOrEmpty(move.id) || string.IsNullOrEmpty(move.stamp)) return "invalid_move";
        if (!SameBox()) return "chest_changed";
        if (!Authorized()) return "unauthorized";
        var src=taking ? box.Items : actor.Items;
        var dest=taking ? actor.Items : box.Items;
        int bagSlot=taking ? move.destSlot : move.slot;
        int chestSlot=taking ? move.slot : move.destSlot;
        if (bagSlot>=actor.MaxItems || bagSlot>=actor.Items.Count || chestSlot>=box.GetActualCapacity() ||
            move.slot>=src.Count || move.destSlot>dest.Count) return "slot_unavailable";
        var from=src[move.slot];
        var to=move.destSlot==dest.Count ? null : dest[move.destSlot];
        if (!Matches(from,move.count,move.stamp) || !Matches(to,move.destCount,move.destStamp) ||
            ReferenceEquals(from,to)) return "stack_changed";
        if (to!=null && (!to.canStackWith(from) || to.maximumStackSize()-move.destCount<move.quantity))
            return "cannot_merge";
        if (taking)
        {
            actor.GetItemReceiveBehavior(from,out bool needsSpace,out _);
            if (!needsSpace) return "special_item";
            if (actor.freeSpotsInInventory()<(job.op=="depot_take" && to==null ? 2 : 1)) return "bag_full";
        }
        return null;
    }

    public string Tick(long newSample,long nowMs)
    {
        if (Status!="running" || Context.ScreenId!=binding.Screen) return Status;
        if (!ledger.Owns(job)) return End("cancelled","revoked");
        if (!Local()) return End("interrupted","control_changed");
        if (nowMs>=deadline) return End("interrupted","timeout");
        if (newSample<=sample) return Status;
        sample=newSample;
        if (Check() is string reason) return End("blocked",reason);
        if (waiting) return Status;
        var mutex=box.GetMutex();
        if (mutex.IsLocked() || pending.TryGetValue(box,out _)) return End("blocked","chest_busy");
        if (!checkedOnce)
        {
            checkedOnce=true;
            facts["map"]=job.args.map;
            facts["tile"]=job.args.tile;
            facts["move"]=move;
            facts["beforeSample"]=sample;
            facts["attempted"]=false;
            facts["bagBefore"]=bagBefore=Count(actor.Items);
            facts["chestBefore"]=chestBefore=Count(box.Items);
            return Status;
        }
        Reason="waiting_for_lock";
        waiting=true;
        pending.Add(box,this);
        long requested=Environment.TickCount64;
        void Acquired()
        {
            try
            {
                if (Status!="running") return;
                if (!ledger.Owns(job)) { End("cancelled","revoked"); return; }
                if (!Local()) { End("interrupted","control_changed"); return; }
                if (Environment.TickCount64-requested>=deadline-nowMs) { End("interrupted","timeout"); return; }
                if (!mutex.IsLockHeld() || box.GetMutex()!=mutex) { End("blocked","lock_lost"); return; }
                if (Check() is string failure) { End("blocked",failure); return; }
                if (Count(actor.Items)!=bagBefore || Count(box.Items)!=chestBefore)
                { End("blocked","inventory_changed"); return; }
                Transfer();
            }
            catch (Exception error)
            {
                // 原版库存通知可以同步触发其他处理。已开始写入时即便抛错也不能重发。
                facts["error"]=error.GetType().Name;
                End("unknown","inventory_error");
            }
            finally
            {
                pending.Remove(box);
                if (mutex.IsLockHeld()) mutex.ReleaseLock();
            }
        }
        void Denied()
        {
            pending.Remove(box);
            if (Status=="running") End("blocked","lock_denied");
        }
        try { mutex.RequestLock(Acquired,Denied); }
        catch { pending.Remove(box); throw; }
        return Status;
    }

    public void ReleaseFrame()
    {
        if (Status=="running" && Context.ScreenId==binding.Screen && !Local()) End("interrupted","control_changed");
    }

    private static IEnumerable<(int,string,string,int,int)> Others(IList<Item> items,int selected)
    {
        for(int i=0;i<items.Count;i++)
            if (i!=selected && items[i] is Item item)
                yield return (i,Depot.Stamp(item),item.QualifiedItemId,item.Quality,item.Stack);
    }

    private void Transfer()
    {
        var src=taking ? box.Items : actor.Items;
        var dest=taking ? actor.Items : box.Items;
        var from=src[move.slot];
        var to=move.destCount==0 ? null : dest[move.destSlot];
        int left=move.count-move.quantity;
        var transferred=to??from;
        if (to==null && left>0)
        {
            transferred=from.getOne();
            if (transferred==null || ReferenceEquals(from,transferred) || !transferred.canStackWith(from))
            { End("blocked","cannot_split"); return; }
            transferred.Stack=move.quantity;
        }

        // 两边都是游戏的 Inventory。按指定槽写入，避免按名称、ID 或“第一堆”重选物品。
        var untouchedSrc=Others(src,move.slot).ToArray();
        var untouchedDest=Others(dest,move.destSlot).ToArray();
        int delta=taking ? move.quantity : -move.quantity;
        depot?.AwaitStock(move.id,chestBefore-delta);
        facts["attempted"]=true;
        if (left==0) src[move.slot]=null;
        else from.Stack=left;
        if (to!=null) to.Stack+=move.quantity;
        else if (move.destSlot==dest.Count) dest.Add(transferred);
        else dest[move.destSlot]=transferred;

        long bagAfter=Count(actor.Items), chestAfter=Count(box.Items);
        facts["afterSample"]=sample;
        facts["bagAfter"]=bagAfter;
        facts["chestAfter"]=chestAfter;
        var sourceAfter=move.slot<src.Count ? src[move.slot] : null;
        var destAfter=move.destSlot<dest.Count ? dest[move.destSlot] : null;
        facts["sourceAfter"]=Depot.Supply(sourceAfter,move.slot);
        facts["destAfter"]=Depot.Supply(destAfter,move.destSlot);
        bool verified=Local() && SameBox() && box.GetMutex().IsLockHeld() && bagAfter-bagBefore==delta &&
            chestBefore-chestAfter==delta && Matches(sourceAfter,left,left==0?null:move.stamp) &&
            Matches(destAfter,move.destCount+move.quantity,Depot.Stamp(transferred)) &&
            untouchedSrc.SequenceEqual(Others(src,move.slot)) && untouchedDest.SequenceEqual(Others(dest,move.destSlot));
        facts["actorConfirmed"]=verified;
        if (verified) End("completed",taking?"taken":"stored");
        else End("unknown","unverified_transfer");
    }
}
