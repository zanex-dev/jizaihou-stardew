using System;
using System.Collections.Generic;
using System.Globalization;
using Microsoft.Xna.Framework;
using StardewModdingAPI;
using StardewValley;
using StardewValley.Tools;
using Stock=StardewValley.Object;

namespace StardewBridge;

internal sealed record AnimalTarget(string animalId,string ownerId,string itemId,int quality,int count,int slot,string stamp);
internal sealed record AnimalOffer(string op,string map,int x,int y,string name,AnimalTarget target);

// 一单只操作一只动物、一个草槽或一份落地产物。地图和格子由原单绑定，名字仅供显示。
internal sealed class AnimalWork : IJobAction
{
    private static readonly AnimalTarget Hay=new(null,null,"(O)178",0,1,-1,null);
    private static string Id(long value)=>value.ToString(CultureInfo.InvariantCulture);
    private static bool Own(long owner,Farmer p)=>owner==0 || owner==p.UniqueMultiplayerID;
    private static bool Here(GameLocation map,Farmer p)=>Context.IsWorldReady && !Context.IsMainPlayer &&
        p!=null && p.IsLocalPlayer && p==Game1.player && map!=null && map==p.currentLocation &&
        map==Game1.currentLocation && Game1.getFarm() is Farm farm &&
        (map==farm || map is AnimalHouse && map.GetRootLocation()==farm);

    // 草槽和无来源标记的落地物由整间畜舍共用。出门放牧的住户也参与权属校验。
    private static bool Shared(GameLocation map,Farmer p)
    {
        if (map is AnimalHouse house)
        {
            if (house.animalsThatLiveHere.Count==0) return false;
            foreach (long id in house.animalsThatLiveHere)
            {
                if (!house.animals.TryGetValue(id,out var a) && !Game1.getFarm().animals.TryGetValue(id,out a))
                    return false;
                if (a.myID.Value!=id || a.homeInterior!=house || !Own(a.ownerID.Value,p)) return false;
            }
            foreach (var a in house.animals.Values) if (!Own(a.ownerID.Value,p)) return false;
            return true;
        }
        var animals=map.getAllFarmAnimals();
        foreach (var a in animals) if (!Own(a.ownerID.Value,p)) return false;
        return animals.Count>0;
    }

    private static AnimalTarget Animal(FarmAnimal a,Farmer p,string op)
    {
        if (a.currentLocation!=p.currentLocation || !Own(a.ownerID.Value,p) || Game1.timeOfDay>=1900)
            return null;
        string id=Id(a.myID.Value),owner=Id(a.ownerID.Value);
        if (op=="pet")
            return a.wasPet.Value || p.ActiveObject?.QualifiedItemId=="(O)GoldenAnimalCracker" ? null :
                new(id,owner,null,0,1,-1,null);
        if (op!="collect" || string.IsNullOrEmpty(a.currentProduce.Value) || a.GetAnimalData()==null ||
            !a.isAdult() || !float.IsFinite(p.Stamina) || p.Stamina<4) return null;
        string product=ItemRegistry.QualifyItemId(a.currentProduce.Value);
        int quality=a.produceQuality.Value,count=a.hasEatenAnimalCracker.Value ? 2 : 1;
        if (product==null || !product.StartsWith("(O)",StringComparison.Ordinal) ||
            !p.couldInventoryAcceptThisItem(product,count,quality)) return null;
        for (int i=0;i<p.Items.Count;i++)
            if (p.Items[i] is Tool t && (t.GetType()==typeof(MilkPail) || t.GetType()==typeof(Shears)) &&
                a.CanGetProduceWithTool(t)) return new(id,owner,product,quality,count,i,Depot.Stamp(t));
        return null;
    }

    private static AnimalTarget Loose(Stock o,Farmer p,bool shared)
    {
        if (!o.IsSpawnedObject || !o.CanBeGrabbed || !o.isAnimalProduct() || !Depot.Plain(o) || o.Stack!=1 ||
            !Own(o.owner.Value,p) || o.owner.Value==0 && !shared || !float.IsFinite(p.Stamina) || p.Stamina<=2 ||
            !p.couldInventoryAcceptThisItem(o.QualifiedItemId,1,o.Quality) ||
            o.isForage() && p.freeSpotsInInventory()==0) return null;
        return new(null,Id(o.owner.Value),o.QualifiedItemId,o.Quality,1,-1,Depot.Stamp(o));
    }

    public static List<AnimalOffer> Read()
    {
        var map=Game1.currentLocation;
        var me=Game1.player;
        var result=new List<AnimalOffer>();
        if (!Here(map,me)) return result;
        string name=map.NameOrUniqueName;
        foreach (var a in map.animals.Values)
        {
            var pos=a.TilePoint;
            if (!map.isTileOnMap(pos.X,pos.Y)) continue;
            if (Animal(a,me,"pet") is {} pet) result.Add(new("pet",name,pos.X,pos.Y,a.displayName,pet));
            if (Animal(a,me,"collect") is {} tool) result.Add(new("collect",name,pos.X,pos.Y,a.displayName,tool));
        }
        bool? shared=null;
        foreach (var pos in map.Objects.Keys)
        {
            var item=map.Objects[pos];
            if (!item.IsSpawnedObject || !item.isAnimalProduct()) continue;
            shared??=Shared(map,me);
            if (Loose(item,me,shared.Value) is {} floor && map.isTileOnMap((int)pos.X,(int)pos.Y) &&
                !map.IsTileOccupiedBy(pos,CollisionMask.Characters|CollisionMask.Farmers) &&
                map.doesTileHaveProperty((int)pos.X,(int)pos.Y,"Action","Buildings")==null)
                result.Add(new("collect",name,(int)pos.X,(int)pos.Y,item.DisplayName,floor));
        }
        if (map is AnimalHouse && (shared??Shared(map,me)) && Game1.getFarm().piecesOfHay.Value>0 &&
            map.Map?.GetLayer("Back") is {} layer)
            for (int x=0;x<layer.LayerWidth;x++)
                for (int y=0;y<layer.LayerHeight;y++)
                    if (map.doesTileHaveProperty(x,y,"Trough","Back")!=null && !map.Objects.ContainsKey(new Vector2(x,y)))
                        result.Add(new("feed",name,x,y,null,Hay));
        return result;
    }

    private readonly SeatBinding binding;
    private readonly JobLedger ledger;
    private readonly JobRequest job;
    private readonly AnimalTarget target;
    private readonly Farmer actor;
    private readonly GameLocation map;
    private readonly FarmAnimal animal;
    private readonly Func<int,int,bool> reserved;
    private readonly int x,y;
    private readonly Vector2 tile;
    private readonly long deadline;
    private readonly Dictionary<string,object> facts=new();
    private SeatWalk walk;
    private long sample,retryAt;
    private int before;
    private Tool tool;
    private bool observing,sawTarget;
    public string Status { get; private set; }="running";
    public string Reason { get; private set; }="approaching";
    public string Outcome { get; private set; }="unknown";
    public object Evidence=>facts;
    public (int X,int Y)? NextTile=>Status=="running" ? walk?.NextTile : null;

    public AnimalWork(SeatBinding binding,JobLedger ledger,JobRequest cmd,long beforeSample,long deadlineMs,
        AnimalTarget target,Func<int,int,bool> reserved=null)
    {
        this.binding=binding;
        this.ledger=ledger;
        this.target=target;
        this.reserved=reserved;
        job=cmd;
        actor=Game1.player;
        map=Game1.currentLocation;
        sample=beforeSample;
        deadline=deadlineMs;
        var p=cmd.args.tile;
        (x,y)=(p[0],p[1]);
        tile=new Vector2(x,y);
        if (map!=null && long.TryParse(target?.animalId,NumberStyles.Integer,CultureInfo.InvariantCulture,out var id))
            map.animals.TryGetValue(id,out animal);
    }

    private string End(string status,string reason,string outcome="unknown")
    {
        observing=false;
        Reason=reason;
        Outcome=outcome;
        return Status=status;
    }

    public void Stop()
    {
        walk?.Stop();
        if (observing) ReleaseFrame();
        if (Status=="running") End("cancelled","stopped");
    }

    private bool Local()=>Here(map,actor) && binding.Owns(Context.ScreenId,actor.UniqueMultiplayerID) &&
        binding.Seat==job.seat && job.seat is "p2" or "p3" or "p4" && job.args.owner==job.seat && Game1.Date.TotalDays==job.day &&
        map.NameOrUniqueName==job.args.map;
    private bool SameAnimal()=>animal!=null && animal.currentLocation==map &&
        map.animals.TryGetValue(animal.myID.Value,out var now) && now==animal && Id(animal.myID.Value)==target.animalId &&
        Id(animal.ownerID.Value)==target.ownerId && Own(animal.ownerID.Value,actor);

    // 动物本身占据目标格。行走只预留相邻站位，不要求动物先让出它自己的位置。
    private SeatWalk Approach(long last,long nowMs)
    {
        var layer=map.Map.GetLayer("Back");
        if (layer==null) return null;
        var from=actor.TilePoint;
        RouteSearch.Cell ReadCell(int i,int j)
        {
            const CollisionMask people=CollisionMask.Characters|CollisionMask.Farmers;
            const CollisionMask solids=CollisionMask.All & ~people;
            var at=new Vector2(i,j);
            if (!map.isTilePassable(at) || map.doesTileHaveProperty(i,j,"TouchAction","Back")!=null ||
                map.doesTileHaveProperty(i,j,"TemporaryBarrier","Back")!=null ||
                map.IsTileOccupiedBy(at,solids,solids)) return RouteSearch.Cell.Blocked;
            foreach (var w in map.warps) if (w.X==i && w.Y==j) return RouteSearch.Cell.Blocked;
            return reserved?.Invoke(i,j)==true || map.IsTileOccupiedBy(at,people,useFarmerTile:true)
                ? RouteSearch.Cell.Occupied : RouteSearch.Cell.Open;
        }
        var plan=RouteSearch.Find(layer.LayerWidth,layer.LayerHeight,(from.X,from.Y),(x,y),1,ReadCell,4096);
        if (plan.State==RouteSearch.Status.Wait) retryAt=nowMs+160;
        if (plan.State is not (RouteSearch.Status.Path or RouteSearch.Status.Arrived)) return null;
        var goal=plan.Steps.Count==0 ? (from.X,from.Y) : plan.Steps[^1];
        return new SeatWalk(binding,ledger,job,last,deadline,reserved:reserved,waypoint:(job.args.map,goal.X,goal.Y));
    }

    public string Tick(long newSample,long nowMs)
    {
        if (Status!="running" || Context.ScreenId!=binding.Screen) return Status;
        if (!ledger.Owns(job)) return End("cancelled","revoked");
        if (!Local()) return End("interrupted","world_changed");
        if (nowMs>=deadline) return End("interrupted","timeout");
        if (newSample<=sample) return Status;
        if (target==null || !map.isTileOnMap(x,y) || job.op is not ("pet" or "feed" or "collect"))
            return End("blocked","out_of_scope");
        long last=sample;
        sample=newSample;
        if (tool!=null)
        {
            if (!SameTool() || animal.currentProduce.Value==null || Count()!=before)
                return End("unknown","effect_unconfirmed");
            observing=true;
            return Status;
        }
        if (target.animalId!=null && (!SameAnimal() || animal.TilePoint.ToVector2()!=tile))
            return End("blocked","animal_changed");
        if (nowMs<retryAt) return Status;
        walk??=Approach(last,nowMs);
        if (nowMs<retryAt) { Reason="occupied"; return Status; }
        if (walk==null) return End("blocked","no_path");
        var movement=walk.Tick(sample,nowMs);
        if (movement=="running") { Reason=walk.Reason; return Status; }
        if (movement!="completed") return End(movement,walk.Reason);
        if (!Context.IsPlayerFree || !Booths.CanMoveInput() || !actor.CanMove || actor.UsingTool ||
            Math.Abs(actor.TilePoint.X-x)+Math.Abs(actor.TilePoint.Y-y)!=1)
            return End("interrupted","control_changed");
        if (actor.isMoving()) return Status;
        bool first=facts.Count==0;
        if (first)
        {
            facts["map"]=job.args.map;
            facts["tile"]=job.args.tile;
            facts["beforeSample"]=sample;
            facts["target"]=target;
            facts["attempted"]=false;
            Reason="checking";
        }
        if (animal!=null)
        {
            if (job.op=="pet")
            {
                facts["petBefore"]=animal.wasPet.Value;
                if (animal.wasPet.Value) return Skip("already_pet");
            }
            if (job.op=="collect" && animal.currentProduce.Value==null) return Skip("already_collected");
            if (Animal(animal,actor,job.op)!=target) return End("blocked","animal_not_ready");
            if (first) return Status;
            if (job.op=="collect") return Collect();
            facts["attempted"]=true;
            animal.pet(actor,false);
            facts["petAfter"]=animal.wasPet.Value;
            return Confirm(SameAnimal() && animal.wasPet.Value,"petted");
        }
        map.Objects.TryGetValue(tile,out var item);
        if (job.op=="feed" && target==Hay && map is AnimalHouse house && Shared(map,actor) &&
            map.doesTileHaveProperty(x,y,"Trough","Back")!=null)
        {
            facts["filledBefore"]=item!=null;
            if (item?.QualifiedItemId==Hay.itemId) return Skip("already_filled");
            var farm=Game1.getFarm();
            int hay=farm.piecesOfHay.Value;
            if (item!=null || hay<1) return End("blocked","cannot_feed");
            if (first) return Status;
            facts["hayBefore"]=hay;
            facts["attempted"]=true;
            var piece=GameLocation.GetHayFromAnySilo(farm);
            if (piece!=null) house.dropObject(piece,tile*64,Game1.viewport,false,actor);
            bool filled=house.Objects.TryGetValue(tile,out var placed) && placed==piece &&
                placed.QualifiedItemId==Hay.itemId && placed.Stack==1;
            facts["filledAfter"]=filled;
            facts["hayAfter"]=farm.piecesOfHay.Value;
            return Confirm(filled && farm.piecesOfHay.Value==hay-1,"fed");
        }
        if (!first && job.op=="collect" && item==null) return Skip("already_collected");
        if (job.op!="collect" || item==null || Loose(item,actor,Shared(map,actor))!=target ||
            map.IsTileOccupiedBy(tile,CollisionMask.Characters|CollisionMask.Farmers) ||
            map.doesTileHaveProperty(x,y,"Action","Buildings")!=null) return End("blocked","floor_changed");
        if (first) return Status;
        // 松露拾起时会按当日采集规则重算品质。室外采集者可能得到额外一份。
        var stock=new[]{Count(0),Count(1),Count(2),0,Count(4)};
        bool forage=item.isForage();
        facts["attempted"]=true;
        map.checkAction(new(x,y),Game1.viewport,actor);
        int quality=item.Quality;
        int delta=quality is 0 or 1 or 2 or 4 ? Count(quality)-stock[quality] : 0;
        bool gone=!map.Objects.ContainsKey(tile);
        facts["floorEmpty"]=gone;
        facts["qualityAfter"]=quality;
        facts["itemDelta"]=delta;
        bool gained=delta==target.count || delta==2 && map is Farm && actor.professions.Contains(Farmer.gatherer);
        return Confirm(gone && gained && (forage || quality==target.quality),"picked_up");
    }

    private string Skip(string reason)
    {
        facts["beforeSample"]=sample;
        return End("completed",reason,"skipped");
    }

    private string Confirm(bool ok,string reason)
    {
        facts["afterSample"]=sample;
        ok=ok && Local();
        facts["actorConfirmed"]=ok;
        return ok ? End("completed",reason,"done") : End("unknown","effect_unconfirmed");
    }

    private int Count(int? quality=null)
    {
        int count=0;
        foreach (var i in actor.Items)
            if (i?.QualifiedItemId==target.itemId && i.Quality==(quality??target.quality)) count+=i.Stack;
        return count;
    }

    private string Collect()
    {
        if (actor.toolPower.Value!=0 || actor.toolOverrideFunction!=null) return End("blocked","unsafe_tool");
        actor.CurrentToolIndex=target.slot;
        tool=actor.CurrentTool;
        if (tool==null || Depot.Stamp(tool)!=target.stamp) return End("blocked","tool_changed");
        var stand=actor.TilePoint;
        actor.faceDirection(x>stand.X ? 1 : x<stand.X ? 3 : y>stand.Y ? 2 : 0);
        var previous=actor.lastClick;
        actor.lastClick=tile*64+new Vector2(32,32);
        var aim=actor.GetToolLocation();
        if (Utility.GetBestHarvestableFarmAnimal(map.animals.Values,tool,
            new Rectangle((int)aim.X-32,(int)aim.Y-32,64,64))!=animal)
        {
            actor.lastClick=previous;
            return End("blocked","ambiguous_animal");
        }
        before=Count();
        facts["attempted"]=true;
        facts["produceBefore"]=target.itemId;
        observing=true;
        Reason="collecting";
        actor.BeginUsingTool();
        return Status;
    }

    private bool SameTool()=>SameAnimal() && actor.CurrentToolIndex==target.slot && actor.CurrentTool==tool;

    public void ReleaseFrame()
    {
        walk?.ReleaseFrame();
        if (!observing || Context.ScreenId!=binding.Screen) return;
        observing=false;
        if (!Local() || !SameTool()) { End("unknown","tool_changed"); return; }
        var selected=tool is MilkPail p ? p.animal : ((Shears)tool).animal;
        if (selected!=null && selected!=animal) { End("unknown","animal_changed"); return; }
        sawTarget|=selected==animal && actor.UsingTool;
        int delta=Count()-before;
        if (animal.currentProduce.Value!=null && delta==0 && actor.UsingTool) return;
        facts["produceAfter"]=animal.currentProduce.Value;
        facts["itemDelta"]=delta;
        Confirm(sawTarget && tool.getLastFarmerToUse()==actor && animal.currentProduce.Value==null &&
            delta==target.count,"collected");
    }
}
