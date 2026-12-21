using System;
using System.Collections.Generic;
using Microsoft.Xna.Framework;
using StardewModdingAPI;
using StardewValley;
using StardewValley.TerrainFeatures;
using StardewValley.Tools;

namespace StardewBridge;

internal sealed class Growing : IJobAction
{
    private readonly SeatBinding binding;
    private readonly JobLedger ledger;
    private readonly JobRequest job;
    private readonly SeatWalk walk;
    private readonly Farmer actor;
    private readonly Farm farm;
    private readonly int x,y,slot;
    private readonly Vector2 tile;
    private readonly bool allowed;
    private readonly long deadline;
    private readonly Item item;
    private readonly string stamp,seedId;
    private readonly Dictionary<string,object> facts=new();
    private long sample;
    private HoeDirt soil;
    private int stack,capacity;
    private bool checkedTile;
    public string Status { get; private set; }="running";
    public string Reason { get; private set; }="approaching";
    public string Outcome { get; private set; }="unknown";
    public object Evidence=>facts;
    public (int X,int Y)? NextTile=>walk.NextTile;

    public Growing(SeatBinding binding,JobLedger ledger,JobRequest cmd,long beforeSample,long deadlineMs,
        int[] ownerPlot,int slot,string stamp,string seedId=null,Func<int,int,bool> reserved=null)
    {
        this.binding=binding;
        this.ledger=ledger;
        this.slot=slot;
        this.stamp=stamp;
        this.seedId=seedId;
        job=cmd;
        actor=Game1.player;
        farm=Game1.currentLocation as Farm;
        sample=beforeSample;
        deadline=deadlineMs;
        item=actor!=null && slot>=0 && slot<actor.Items.Count ? actor.Items[slot] : null;
        var p=cmd.args.tile;
        (x,y)=(p[0],p[1]);
        tile=new Vector2(x,y);
        allowed=cmd.args.map=="Farm" && cmd.seat is "p2" or "p3" or "p4" && cmd.args.owner==cmd.seat &&
            ownerPlot is {Length:4} && (cmd.op=="refill" || cmd.op is "till" or "sow" &&
            x>=ownerPlot[0] && y>=ownerPlot[1] && x<=ownerPlot[2] && y<=ownerPlot[3]);
        walk=new SeatWalk(binding,ledger,cmd,beforeSample,deadlineMs,1,reserved);
    }

    private string End(string status,string reason,string outcome="unknown")
    {
        Outcome=outcome;
        Reason=reason;
        return Status=status;
    }

    private string Skip(string reason)
    {
        facts["beforeSample"]=sample;
        return End("completed",reason,"skipped");
    }

    public void ReleaseFrame()=>walk.ReleaseFrame();

    public void Stop()
    {
        walk.Stop();
        if (Status=="running") End("cancelled","stopped");
    }

    private bool Local()=>Context.IsWorldReady && actor!=null && Game1.player==actor &&
        binding.Owns(Context.ScreenId,actor.UniqueMultiplayerID) && Game1.Date.TotalDays==job.day &&
        farm!=null && farm==Game1.getFarm() && farm==Game1.currentLocation && actor.currentLocation==farm &&
        farm.NameOrUniqueName==job.args.map;
    private bool Adjacent()=>Math.Abs(actor.TilePoint.X-x)+Math.Abs(actor.TilePoint.Y-y)==1;
    private HoeDirt Dirt()=>farm.terrainFeatures.TryGetValue(tile,out var f) ? f as HoeDirt : null;
    private bool Selected()=>item!=null && slot<actor.Items.Count && ReferenceEquals(actor.Items[slot],item) &&
        Depot.Stamp(item)==stamp && (job.op switch {
            "till"=>FarmRoutine.ToolSlot<Hoe>(actor)==slot,
            "refill"=>FarmRoutine.ToolSlot<WateringCan>(actor)==slot,
            "sow"=>item is StardewValley.Object seed && seed.ItemId==seedId && FarmRoutine.SeedStack(seed),
            _=>false
        });
    public string Tick(long newSample,long nowMs)
    {
        if (Status!="running" || Context.ScreenId!=binding.Screen) return Status;
        if (!ledger.Owns(job)) return End("cancelled","revoked");
        if (!Local()) return End("interrupted","world_changed");
        if (!allowed || !farm.isTileOnMap(x,y)) return End("blocked","out_of_scope");
        if (nowMs>=deadline) return End("interrupted","timeout");
        if (newSample<=sample) return Status;
        sample=newSample;
        if (!Selected()) return End("blocked","item_changed");
        var movement=walk.Tick(sample,nowMs);
        if (movement=="running") { Reason=walk.Reason; return Status; }
        if (movement!="completed") return End(movement,walk.Reason);
        if (!Adjacent() || !Context.IsPlayerFree || !actor.CanMove || actor.UsingTool || !Booths.CanMoveInput())
            return End("interrupted","control_changed");
        if (actor.isMoving()) return Status;
        facts["map"]=farm.NameOrUniqueName;
        facts["tile"]=job.args.tile;
        facts["slot"]=slot;
        facts["stamp"]=stamp;
        facts["attempted"]=false;
        if (!checkedTile) facts["beforeSample"]=sample;
        if (item is WateringCan water)
        {
            facts["bottomless"]=water.IsBottomless;
            facts["waterBefore"]=water.WaterLeft;
            facts["capacity"]=capacity=water.waterCanMax;
            if (water.IsBottomless || water.WaterLeft>0) return Skip("water_available");
            if (capacity<=0 || water.WaterLeft<0 || !FarmRoutine.CanRefill(farm,x,y)) return End("blocked","no_source");
        }
        else if (job.op=="till")
        {
            bool tilled=Dirt()!=null;
            facts["tilledBefore"]=tilled;
            if (tilled) return Skip("already_tilled");
            if (!FarmRoutine.Bare(farm,x,y)) return End("blocked","not_bare");
        }
        else
        {
            var dirt=Dirt();
            facts["seedId"]=seedId;
            facts["itemId"]=item.QualifiedItemId;
            facts["occupiedBefore"]=dirt?.crop!=null;
            facts["cropBefore"]=dirt?.crop?.netSeedIndex.Value;
            if (dirt?.crop!=null) return Skip("already_planted");
            if (dirt==null || checkedTile && (dirt!=soil || item.Stack!=stack) ||
                !FarmRoutine.CanSow(farm,seedId,x,y) || !dirt.canPlantThisSeedHere(seedId,false))
                return End("blocked","cannot_sow");
            soil=dirt;
            facts["stackBefore"]=stack=item.Stack;
        }
        if (!checkedTile) { checkedTile=true; Reason="checking"; return Status; }
        if (Game1.timeOfDay>=2200) return End("blocked","closing_time");
        if (!float.IsFinite(actor.Stamina) || actor.Stamina<=2 || item is Tool && actor.Stamina<4)
            return End("blocked","out_of_energy","remaining");
        if (actor.toolPower.Value!=0 || actor.toolOverrideFunction!=null) return End("blocked","unsafe_tool");
        actor.CurrentToolIndex=slot;
        if (!Selected() || actor.CurrentToolIndex!=slot) return End("blocked","item_changed");
        return job.op=="sow" ? Sow() : UseTool();
    }

    private string Confirm(bool ok,string reason)
    {
        facts["afterSample"]=sample;
        facts["actorConfirmed"]=ok;
        return ok ? End("completed",reason,"done") : End("unknown","effect_unconfirmed");
    }

    private int CountSeeds()
    {
        int total=0;
        foreach (var seed in actor.Items) if (seed?.QualifiedItemId==item.QualifiedItemId) total+=seed.Stack;
        return total;
    }

    private string Sow()
    {
        if (!ReferenceEquals(actor.ActiveObject,item) || item.Stack!=stack || Dirt()!=soil || soil.crop!=null)
            return End("blocked","item_or_soil_changed");
        int before=CountSeeds();
        facts["attempted"]=true;
        Utility.tryToPlaceItem(farm,(StardewValley.Object)item,x*64+32,y*64+32);
        if (!Local() || Dirt()!=soil || slot>=actor.Items.Count) return End("unknown","world_changed");
        var left=actor.Items[slot];
        int delta=CountSeeds()-before;
        facts["itemDelta"]=delta;
        facts["stackAfter"]=left?.Stack ?? 0;
        facts["cropAfter"]=soil.crop?.netSeedIndex.Value;
        bool consumed=stack==1 ? left==null : ReferenceEquals(left,item) && left.Stack==stack-1;
        return Confirm(consumed && delta==-1 && soil.crop?.netSeedIndex.Value==seedId &&
            soil.crop.indexOfHarvest.Value==Game1.cropData[seedId].HarvestItemId,"sown");
    }

    private string UseTool()
    {
        var stand=actor.TilePoint;
        actor.faceDirection(x>stand.X ? 1 : x<stand.X ? 3 : y>stand.Y ? 2 : 0);
        var previous=actor.lastClick;
        actor.lastClick=new Vector2(x*64+32,y*64+32);
        var aim=actor.GetToolLocation();
        var can=item as WateringCan;
        if (!ReferenceEquals(actor.CurrentTool,item) || (int)aim.X/64!=x || (int)aim.Y/64!=y ||
            (can==null ? !FarmRoutine.Bare(farm,x,y) : !FarmRoutine.CanRefill(farm,x,y) || can.WaterLeft!=0))
        {
            actor.lastClick=previous;
            return End("blocked","aim_changed");
        }
        // 直接调用原版工具落点回调，避免在验空与落锄之间隔一段可被占格的动画。
        uint hoed=Game1.stats.DirtHoed;
        facts["attempted"]=true;
        Farmer.useTool(actor);
        if (!Local() || !Selected() || ((Tool)item).getLastFarmerToUse()!=actor)
            return End("unknown","tool_changed");
        if (can!=null)
        {
            facts["waterAfter"]=can.WaterLeft;
            return Confirm(!can.IsBottomless && can.waterCanMax==capacity && can.WaterLeft==capacity,"refilled");
        }
        var dirt=Dirt();
        long delta=(long)Game1.stats.DirtHoed-hoed;
        facts["tilledAfter"]=dirt!=null;
        facts["hoedDelta"]=delta;
        return Confirm(delta==1 && dirt is {crop:null},"tilled");
    }
}
