using System;
using System.Collections.Generic;
using Microsoft.Xna.Framework;
using StardewModdingAPI;
using StardewValley;
using StardewValley.GameData.Crops;
using StardewValley.TerrainFeatures;
using StardewValley.Tools;

namespace StardewBridge;

internal sealed class FieldWork : IJobAction
{
    private const CollisionMask Obstacles = CollisionMask.Objects | CollisionMask.Buildings |
        CollisionMask.Characters | CollisionMask.Farmers | CollisionMask.Furniture | CollisionMask.LocationSpecific;
    // 同一农场在各副屏上可能是不同对象。仅在游戏更新线程按本局和实际目标格互斥。
    private static readonly Dictionary<(string,string,int,int),FieldWork> claims=new();
    private readonly (string,string,int,int) key;
    private readonly SeatBinding binding;
    private readonly JobLedger ledger;
    private readonly JobRequest job;
    private readonly SeatWalk walk;
    private readonly Farmer actor;
    private readonly Farm farm;
    private readonly int x,y;
    private readonly Vector2 tile;
    private readonly bool water, allowed;
    private readonly long deadline;
    private readonly Dictionary<string,object> facts=new();
    private long sample;
    private HoeDirt soil;
    private Crop crop;
    private WateringCan can;
    private int slot, waterBefore, frames;
    private float energyBefore;
    private bool observing, sawSwing;
    public string Status { get; private set; } = "running";
    public string Reason { get; private set; } = "approaching";
    public string Outcome { get; private set; } = "unknown";
    public object Evidence => facts;
    public (int X,int Y)? NextTile => walk.NextTile;

    // ownerPlot 和接力许可由游戏端核实原单、责任田和被选席位后传入。
    public FieldWork(SeatBinding binding, JobLedger ledger, JobRequest cmd, long beforeSample,
        long deadlineMs, int[] ownerPlot, bool handoffAllowed=false, Func<int,int,bool> reserved=null)
    {
        this.binding=binding;
        this.ledger=ledger;
        job=cmd;
        actor=Game1.player;
        farm=Game1.currentLocation as Farm;
        sample=beforeSample;
        deadline=deadlineMs;
        water=cmd.op=="water";
        var p=cmd.args.tile;
        (x,y)=(p[0],p[1]);
        tile=new Vector2(x,y);
        key=(cmd.session,cmd.args.map,x,y);
        allowed=cmd.op is "water" or "harvest" && cmd.args.map=="Farm" &&
            cmd.args.owner is "p2" or "p3" or "p4" && (cmd.args.owner==cmd.seat || handoffAllowed) &&
            ownerPlot is {Length:4} && x>=ownerPlot[0] && y>=ownerPlot[1] && x<=ownerPlot[2] && y<=ownerPlot[3];
        walk=new SeatWalk(binding,ledger,cmd,beforeSample,deadlineMs,1,reserved);
    }

    private string End(string status,string reason,string outcome="unknown")
    {
        if (claims.TryGetValue(key,out var owner) && owner==this) claims.Remove(key);
        if (outcome=="done" && (water || soil.crop==null) && FarmRoutine.KnownPlant(crop) is { } plant)
            facts["plant"]=plant;
        observing=false;
        Outcome=outcome;
        Reason=reason;
        return Status=status;
    }

    public void Stop()
    {
        walk.Stop();
        if (observing) ReleaseFrame();
        if (Status=="running") End("cancelled","stopped");
    }

    private bool Local() => Context.IsWorldReady && actor!=null && Game1.player==actor &&
        binding.Owns(Context.ScreenId,actor.UniqueMultiplayerID) && Game1.Date.TotalDays==job.day &&
        farm!=null && farm==Game1.getFarm() && farm==Game1.currentLocation && actor.currentLocation==farm &&
        farm.NameOrUniqueName==job.args.map;

    private HoeDirt Dirt() => farm.terrainFeatures.TryGetValue(tile,out var feature) ? feature as HoeDirt : null;
    private bool Adjacent() => Math.Abs(actor.TilePoint.X-x)+Math.Abs(actor.TilePoint.Y-y)==1;
    private bool SameCan() => actor.CurrentToolIndex==slot && actor.CurrentTool==can &&
        actor.toolPower.Value==0 && Adjacent() && Dirt()==soil && soil.crop==crop;

    public string Tick(long newSample,long nowMs)
    {
        if (Status!="running" || Context.ScreenId!=binding.Screen) return Status;
        if (!ledger.Owns(job)) return End("cancelled","revoked");
        if (!Local()) return End("interrupted","world_changed");
        if (!allowed || !farm.isTileOnMap(x,y)) return End("blocked","out_of_scope");
        if (nowMs>=deadline) return End("interrupted","timeout");
        if (newSample<=sample) return Status;
        sample=newSample;
        if (claims.TryGetValue(key,out var other) && other!=this) return End("blocked","reserved");
        claims[key]=this;
        if (can!=null)
        {
            // 两个本屏更新之间才看到湿土，不能归因给刚才的动作。
            if (!SameCan() || soil.isWatered() || ++frames>150) return End("unknown","effect_unconfirmed");
            observing=true;
            return Status;
        }
        var movement=walk.Tick(sample,nowMs);
        if (movement=="running") { Reason=walk.Reason; return Status; }
        if (movement!="completed") return End(movement,walk.Reason);
        if (!Adjacent() || !Context.IsPlayerFree || !actor.CanMove || actor.UsingTool || !Booths.CanMoveInput())
            return End("interrupted","control_changed");
        if (actor.isMoving()) return Status;
        if (farm.IsTileOccupiedBy(tile,Obstacles,useFarmerTile:true)) return End("blocked","occupied");
        var dirt=Dirt();
        var plant=dirt?.crop;
        bool needed=plant!=null && (water ? !dirt.isWatered() && dirt.needsWatering() : dirt.readyForHarvest());
        if (soil==null || !needed)
        {
            facts["map"]=farm.NameOrUniqueName;
            facts["tile"]=job.args.tile;
            facts["beforeSample"]=sample;
            facts[water ? "dryBefore" : "readyBefore"]=needed;
            facts["attempted"]=false;
            if (!needed)
                return End("completed",plant==null ? "empty" : !water ? "not_ready" :
                    dirt.isWatered() ? "already_wet" : "not_needed","skipped");
            soil=dirt;
            crop=plant;
            Reason="checking";
            return Status;
        }
        if (soil!=dirt || crop!=plant || crop.dead.Value || crop.forageCrop.Value)
            return End("blocked","crop_changed");
        if (Game1.timeOfDay>=2200) return End("blocked","closing_time");
        if (!float.IsFinite(actor.Stamina) || actor.Stamina<=2 || water && actor.Stamina<4)
            return End("blocked","out_of_energy","remaining");
        return water ? Water() : Harvest();
    }

    private string Water()
    {
        if (actor.toolPower.Value!=0 || farm.CanRefillWateringCanOnTile(x,y))
            return End("blocked","unsafe_target");
        for (slot=0; slot<actor.Items.Count; slot++)
            if (actor.Items[slot] is WateringCan candidate && candidate.GetType()==typeof(WateringCan))
            { can=candidate; break; }
        if (can==null) return End("blocked","missing_can","remaining");
        if (!can.IsBottomless && can.WaterLeft<1) return End("blocked","empty_can","remaining");
        actor.CurrentToolIndex=slot;
        var stand=actor.TilePoint;
        actor.faceDirection(x>stand.X ? 1 : x<stand.X ? 3 : y>stand.Y ? 2 : 0);
        actor.lastClick=new Vector2(x*64+32,y*64+32);
        var aim=actor.GetToolLocation();
        if (!SameCan() || (int)aim.X/64!=x || (int)aim.Y/64!=y) return End("blocked","aim_changed");
        facts["slot"]=slot;
        facts["waterBefore"]=waterBefore=can.WaterLeft;
        energyBefore=actor.Stamina;
        facts["attempted"]=true;
        Reason="watering";
        observing=true;
        actor.BeginUsingTool();
        return Status;
    }

    public void ReleaseFrame()
    {
        walk.ReleaseFrame();
        if (!observing || Context.ScreenId!=binding.Screen) return;
        observing=false;
        if (!Local() || !SameCan()) { End("unknown","tool_changed"); return; }
        sawSwing|=actor.UsingTool && can.getLastFarmerToUse()==actor;
        if (!soil.isWatered())
        {
            // 原版一次挥壶同步处理耗水与土块。不能等另一帧的湿土来补这次扣水。
            if (waterBefore!=can.WaterLeft || actor.Stamina!=energyBefore) End("unknown","effect_unconfirmed");
            return;
        }
        // 只认本席本帧内同一格从干到湿，且本壶有对应消耗。无限水壶用体力复核。
        bool confirmed=sawSwing && can.getLastFarmerToUse()==actor &&
            (can.IsBottomless ? actor.Stamina<energyBefore : waterBefore-can.WaterLeft==1);
        facts["afterSample"]=sample;
        facts["wetAfter"]=true;
        facts["waterAfter"]=can.WaterLeft;
        facts["actorConfirmed"]=confirmed;
        if (confirmed) End("completed","watered","done");
        else End("unknown","effect_unconfirmed");
    }

    private int Count(string id)
    {
        int total=0;
        foreach (var item in actor.Items) if (item?.QualifiedItemId==id) total+=item.Stack;
        return total;
    }

    private string Harvest()
    {
        // 原版按当前镰刀可能切到范围收割。只用单格手摘分支。
        if (crop.isWildSeedCrop() || crop.GetHarvestMethod()!=HarvestMethod.Grab || actor.CurrentTool?.isScythe()==true)
            return End("blocked","not_hand_pickable");
        if (actor.freeSpotsInInventory()<1) return End("blocked","bag_full","remaining");
        var id=ItemRegistry.QualifyItemId(crop.indexOfHarvest.Value);
        if (id==null || !id.StartsWith("(O)",StringComparison.Ordinal)) return End("blocked","unknown_produce");
        int before=Count(id);
        facts["itemId"]=id;
        facts["attempted"]=true;
        soil.performUseAction(tile);
        if (!Local() || Dirt()!=soil || soil.crop!=null && soil.crop!=crop) return End("unknown","crop_changed");
        int delta=Count(id)-before;
        bool ready=soil.readyForHarvest();
        facts["afterSample"]=sample;
        facts["readyAfter"]=ready;
        facts["itemDelta"]=delta;
        facts["actorConfirmed"]=!ready && delta>0;
        return !ready && delta>0 ? End("completed","harvested","done") : End("unknown","effect_unconfirmed");
    }
}
