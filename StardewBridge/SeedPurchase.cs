using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using System.Reflection;
using Microsoft.Xna.Framework;
using StardewModdingAPI;
using StardewValley;
using StardewValley.Locations;
using StardewValley.Menus;
using Stock=StardewValley.Object;

namespace StardewBridge;

// id 与 FarmRoutine 的种子目录一致。订单只能引用已核过的本轮余额，不能自行增加上限。
internal sealed record SeedOrder(string id,int quantity,int price,int stock,int money,int remaining,bool separate);

// 由收件端按授权轮次创建并跨日保留。所有参与席在同一游戏更新线程使用同一份。
internal sealed class SeedBudget
{
    private readonly string save,routine;
    private readonly HashSet<string> spent=new();
    private int? awaitingBalance;
    private bool revoked,unconfirmed;
    public int Remaining { get; private set; }
    public bool Blocked=>revoked || unconfirmed;

    public SeedBudget(string save,string routine,int gold)
    {
        if (string.IsNullOrEmpty(save) || string.IsNullOrEmpty(routine) || gold is <0 or >9999)
            throw new ArgumentException("Invalid seed budget");
        this.save=save;
        this.routine=routine;
        Remaining=gold;
    }

    public void Revoke()=>revoked=true;

    internal bool Allows(JobRequest job,SeedOrder order,int cost)
    {
        if (Blocked || job.save!=save || job.routine!=routine || string.IsNullOrEmpty(job.grant) ||
            spent.Contains(job.grant) || order.remaining!=Remaining || cost<=0 || cost>Remaining) return false;
        // 房主和另一席可能同时仍显示扣款前的余额。
        if (awaitingBalance.HasValue && (order.separate || awaitingBalance!=order.money) ||
            !order.separate && Game1.MasterPlayer.Money!=order.money) return false;
        return true;
    }

    internal bool Begin(JobRequest job,SeedOrder order,int cost)
    {
        if (!Allows(job,order,cost) || !spent.Add(job.grant)) return false;
        unconfirmed=true;
        Remaining-=cost;
        return true;
    }

    internal void Confirm(SeedOrder order,int balance)
    {
        if (!order.separate) awaitingBalance=Game1.MasterPlayer.Money==balance ? null : balance;
        unconfirmed=false;
    }
}

internal sealed class SeedPurchase : IJobAction
{
    private sealed record Quote(string id,int price,int stock);
    private sealed record Offer(Stock Item,ItemStockInformation Info,Quote Quote);
    private readonly SeatBinding binding;
    private readonly JobLedger ledger;
    private readonly JobRequest job;
    private readonly SeedOrder order;
    private readonly SeedBudget budget;
    private readonly long deadline;
    private readonly Farmer actor;
    private readonly object wallet;
    private readonly SeedShop map;
    private readonly int x,y;
    private readonly Dictionary<string,object> facts=new();
    private long sample;
    private int cost,slot=-1;
    private ShopMenu shop;
    private Offer offer;
    private (int,string,string,int,int)[] bag;
    public string Status { get; private set; }="running";
    public string Reason { get; private set; }="checking";
    public string Outcome { get; private set; }="unknown";
    public object Evidence=>facts;

    public SeedPurchase(SeatBinding binding,JobLedger ledger,JobRequest cmd,long beforeSample,long deadlineMs,
        SeedOrder order=null,SeedBudget budget=null)
    {
        this.binding=binding;
        this.ledger=ledger;
        job=cmd;
        this.order=order;
        this.budget=budget;
        sample=beforeSample;
        deadline=deadlineMs;
        actor=Game1.player;
        wallet=actor.team.GetMoney(actor);
        map=Game1.currentLocation as SeedShop;
        var p=cmd.args.tile;
        (x,y)=(p[0],p[1]);
    }

    // 只允许原版一次指定数量的入口。版本改动时不能退到多次点击。
    private static readonly MethodInfo Purchase=typeof(ShopMenu).GetMethod("tryToPurchaseItem",
        BindingFlags.Instance|BindingFlags.NonPublic,null,
        new[]{typeof(ISalable),typeof(ISalable),typeof(int),typeof(int),typeof(int)},null);
    private static readonly bool CanPurchase=Purchase?.ReturnType==typeof(bool) &&
        Purchase.GetParameters().Select(p=>p.Name).SequenceEqual(new[]{"item","held_item","stockToBuy","x","y"});

    private static bool Counter(SeedShop store,int x,int y) => store.isTileOnMap(x,y) &&
        store.doesTileHaveProperty(x,y,"Action","Buildings")=="Buy General";

    private static bool Original(ShopMenu menu,Farmer who) =>
        menu!=null && menu.GetType()==typeof(ShopMenu) && menu.ShopId=="SeedShop" &&
        menu.inventory?.actualInventory==who.Items && menu.GetChildMenu()==null && menu.GetParentMenu()==null &&
        !menu.readOnly && menu.currency==0 && menu.onPurchase==null && menu.canPurchaseCheck==null;

    private static Dictionary<string,Offer> Offers(ShopMenu menu)
    {
        var result=new Dictionary<string,Offer>();
        var seen=new HashSet<string>();
        foreach (var sale in menu.forSale)
        {
            if (sale is not Stock item || item.ItemId==null) continue;
            if (!seen.Add(item.ItemId)) { result.Remove(item.ItemId); continue; }
            if (!FarmRoutine.SeedStack(item) || item.Stack!=1 || menu.buyBackItems.Contains(item) ||
                !menu.itemPriceAndStock.TryGetValue(item,out var data) || data==null || data.Price<=0 ||
                data.Stock<=0 || data.TradeItem!=null || data.TradeItemCount!=null || data.ActionsOnPurchase?.Count>0)
                continue;
            result[item.ItemId]=new Offer(item,data,new Quote(item.ItemId,data.Price,data.Stock));
        }
        return result;
    }

    // 只读已加载的建筑层和已经打开的菜单，不创建商店、不生成库存。
    public static object Read()
    {
        if (!Context.IsWorldReady || Context.IsMainPlayer || !Game1.player.IsLocalPlayer) return null;
        var who=Game1.player;
        var counters=new List<object>();
        var store=Game1.getLocationFromNameInLocationsList("SeedShop",false) as SeedShop;
        var layer=store?.map?.GetLayer("Buildings");
        if (layer!=null)
        {
            Point[] sides={new(0,1),new(0,-1),new(1,0),new(-1,0)};
            for(int x=0;x<Math.Min(layer.LayerWidth,301);x++)
            for(int y=0;y<Math.Min(layer.LayerHeight,301);y++)
            {
                if (layer.Tiles[x,y]==null || !Counter(store,x,y)) continue;
                foreach(var side in sides)
                {
                    var p=new Point(x,y)+side;
                    if (store.isTileOnMap(p.X,p.Y) && store.isTilePassable(p.ToVector2()) &&
                        store.doesTileHaveProperty(p.X,p.Y,"TouchAction","Back")==null)
                        counters.Add(new {tile=new[]{x,y},stand=new[]{p.X,p.Y}});
                }
            }
        }
        var offers=store!=null && Game1.currentLocation==store && Game1.activeClickableMenu is ShopMenu current &&
            Original(current,who) ? Offers(current).Values.Select(o=>o.Quote).ToArray() : null;
        return new {counters,offers,money=who.Money,limit=Budget.GoldLimit(),separate=who.useSeparateWallets};
    }

    private bool Local() => Context.IsWorldReady && Context.IsSplitScreen && !Context.IsMainPlayer &&
        binding.Seat==job.seat && binding.Owns(Context.ScreenId,actor.UniqueMultiplayerID) &&
        job.farmer==actor.UniqueMultiplayerID.ToString(CultureInfo.InvariantCulture) &&
        Game1.player==actor && actor.IsLocalPlayer && Game1.MasterPlayer?.UniqueMultiplayerID==binding.Farm.Host &&
        map!=null && map==Game1.currentLocation && map==actor.currentLocation && map.NameOrUniqueName=="SeedShop" &&
        Game1.Date.TotalDays==job.day && !Game1.IsFading() && Game1.locationRequest==null &&
        !Game1.paused && !Game1.HostPaused && !Game1.eventUp && !Game1.dialogueUp && Game1.currentMinigame==null &&
        !actor.UsingTool && !actor.isEating && actor.TemporaryItem==null && actor.CursorSlotItem==null &&
        Game1.oldKBState.GetPressedKeyCount()==0 && Game1.GetKeyboardState().GetPressedKeyCount()==0;

    private bool AtCounter() => job.args.owner==job.seat && job.args.map=="SeedShop" && Counter(map,x,y) &&
        Math.Abs((long)actor.TilePoint.X-x)+Math.Abs((long)actor.TilePoint.Y-y)==1 &&
        Game1.timeOfDay is >=900 and <1400 && Game1.dayOfMonth%7!=3 && !GameLocation.AreStoresClosedForFestival();

    private bool Ours() => shop!=null && Game1.activeClickableMenu==shop && Original(shop,actor);

    private bool Close()
    {
        facts["menuClosed"]=false;
        if (!Local() || !Ours() || shop.heldItem!=null || !shop.readyToClose()) return false;
        shop.exitThisMenuNoSound();
        return Game1.activeClickableMenu==null;
    }

    private string End(string status,string reason)
    {
        if (shop!=null && !facts.ContainsKey("menuClosed")) facts["menuClosed"]=Close();
        Reason=reason;
        if (status=="completed") Outcome="done";
        return Status=status;
    }

    public void Stop()
    {
        if (Status=="running") End("cancelled","stopped");
    }

    public void ReleaseFrame()
    {
        if (Status=="running" && Context.ScreenId==binding.Screen && (!Local() || shop!=null && !Ours()))
            End("interrupted","control_changed");
    }

    private IEnumerable<(int,string,string,int,int)> Bag(int except=-1)
    {
        for(int i=0;i<actor.Items.Count;i++)
            if (i!=except && actor.Items[i] is Item item)
                yield return (i,Depot.Stamp(item),item.QualifiedItemId,item.Quality,item.Stack);
    }

    private bool Allowed()
    {
        if (job.op!="buy" || !CanPurchase || budget==null || order==null || string.IsNullOrEmpty(order.id) ||
            order.quantity is <1 or >8 || order.quantity>order.stock || order.price is <1 or >9999 ||
            order.id is "474" or "479" or "490" && order.quantity!=1) return false;
        cost=order.quantity*order.price;
        return wallet!=null && actor.Money==order.money && order.separate==actor.useSeparateWallets &&
            ReferenceEquals(wallet,actor.team.GetMoney(actor)) && cost<=order.money && cost<=Budget.GoldLimit() &&
            budget.Allows(job,order,cost);
    }

    private string Open()
    {
        if (Game1.activeClickableMenu!=null || !Context.IsPlayerFree || !actor.CanMove || actor.isMoving())
            return End("blocked","menu_busy");
        if (job.op=="seed_quote")
        {
            if (order!=null) return End("blocked","invalid_quote");
        }
        else
        {
            if (!Allowed()) return End("blocked","unauthorized");
            for(int i=0;i<actor.Items.Count;i++)
            {
                if (actor.Items[i]?.QualifiedItemId=="(O)"+order.id) return End("blocked","already_in_bag");
                if (slot<0 && i<actor.MaxItems && actor.Items[i]==null) slot=i;
            }
            if (slot<0 || actor.freeSpotsInInventory()<1) return End("blocked","bag_full");
            bag=Bag().ToArray();
        }
        facts["map"]=job.args.map;
        facts["tile"]=job.args.tile;
        facts["beforeSample"]=sample;
        facts["attempted"]=job.op=="seed_quote";
        if (!map.checkAction(new xTile.Dimensions.Location(x,y),Game1.viewport,actor) ||
            Game1.activeClickableMenu is not ShopMenu opened || !Original(opened,actor))
            return End("blocked","shop_unavailable");
        shop=opened;
        Reason="opening";
        return Status;
    }

    public string Tick(long newSample,long nowMs)
    {
        if (Status!="running" || Context.ScreenId!=binding.Screen) return Status;
        if (!ledger.Owns(job)) return End("cancelled","revoked");
        if (!Local()) return End("interrupted","control_changed");
        if (nowMs>=deadline) return End("interrupted","timeout");
        if (!AtCounter()) return End("blocked","counter_unavailable");
        if (newSample<=sample) return Status;
        sample=newSample;
        if (shop==null) return Open();
        if (!Ours() || shop.heldItem!=null) return End("interrupted","menu_changed");
        if (shop.safetyTimer>0) return Status;
        var offers=Offers(shop);
        if (job.op=="seed_quote")
        {
            facts["offers"]=offers.Values.Select(o=>o.Quote).ToArray();
            facts["money"]=actor.Money;
            facts["separate"]=actor.useSeparateWallets;
            facts["limit"]=Budget.GoldLimit();
            facts["afterSample"]=sample;
            facts["actorConfirmed"]=true;
            facts["menuClosed"]=Close();
            return Game1.activeClickableMenu==null ? End("completed","quoted") : End("blocked","menu_changed");
        }
        if (!Allowed() || !bag.SequenceEqual(Bag()) || slot>=actor.MaxItems || actor.freeSpotsInInventory()<1)
            return End("blocked","wallet_or_bag_changed");
        if (!offers.TryGetValue(order.id,out var current) || current.Quote.price!=order.price ||
            current.Quote.stock!=order.stock) return End("blocked","quote_changed");
        if (offer==null)
        {
            offer=current;
            facts["order"]=order;
            facts["beforeSample"]=sample;
            facts["moneyBefore"]=actor.Money;
            facts["stockBefore"]=current.Info.Stock;
            facts["bagBefore"]=0;
            facts["slot"]=slot;
            Reason="confirming";
            return Status;
        }
        if (!ReferenceEquals(offer.Item,current.Item) || !ReferenceEquals(offer.Info,current.Info))
            return End("blocked","offer_replaced");
        return Buy();
    }

    private string Buy()
    {
        var grid=shop.inventory;
        if (slot>=grid.inventory.Count || !grid.inventory[slot].visible || slot>=actor.Items.Count || actor.Items[slot]!=null)
            return End("blocked","slot_changed");
        var point=grid.inventory[slot].bounds.Center;
        if (grid.getInventoryPositionOfClick(point.X,point.Y)!=slot ||
            shop.forSaleButtons.Any(b=>b.visible && b.bounds.Contains(point))) return End("blocked","slot_changed");
        if (!budget.Begin(job,order,cost)) return End("blocked","budget_changed");
        facts["attempted"]=true;
        try
        {
            // 返回值不能证明成交。只调用一次原版购买逻辑，核对本席扣款、库存与实际收到的种子。
            Purchase.Invoke(shop,new object[]{offer.Item,null,order.quantity,point.X,point.Y});
            int balance=order.money-cost;
            facts["afterSample"]=sample;
            facts["moneyAfter"]=actor.Money;
            facts["stockAfter"]=offer.Info.Stock;
            int expectedStock=order.stock==ShopMenu.infiniteStock ? order.stock : order.stock-order.quantity;
            bool Paid() => Local() && ledger.Owns(job) && actor.Money==balance &&
                actor.useSeparateWallets==order.separate && ReferenceEquals(wallet,actor.team.GetMoney(actor)) &&
                (order.separate || Game1.MasterPlayer.Money==balance || Game1.MasterPlayer.Money==order.money);
            bool listed=shop.itemPriceAndStock.TryGetValue(offer.Item,out var listing);
            if (!Paid() || !Ours() || offer.Info.Stock!=expectedStock || offer.Info.Price!=order.price ||
                (listed ? !ReferenceEquals(listing,offer.Info) : expectedStock!=0))
                return End("unknown","unverified_charge");
            var received=shop.heldItem;
            if (shop.heldItem!=null)
            {
                if (!Received(shop.heldItem) || !bag.SequenceEqual(Bag()) || shop.inventory!=grid ||
                    grid.getInventoryPositionOfClick(point.X,point.Y)!=slot || actor.Items[slot]!=null)
                    return End("unknown","unverified_cursor");
                shop.receiveLeftClick(point.X,point.Y);
            }
            facts["bagAfter"]=actor.Items.Where(i=>i?.QualifiedItemId=="(O)"+order.id).Sum(i=>i.Stack);
            received??=actor.Items[slot];
            bool Delivered()=>slot<actor.Items.Count && ReferenceEquals(received,actor.Items[slot]) &&
                Received(received) && bag.SequenceEqual(Bag(slot));
            if (!Paid() || !Ours() || shop.heldItem!=null || !Delivered())
                return End("unknown","unverified_bag");
            facts["stamp"]=Depot.Stamp(actor.Items[slot]);
            bool closed=Close();
            facts["menuClosed"]=closed;
            if (!closed || !Paid() || !Delivered()) return End("unknown","unverified_close");
            budget.Confirm(order,balance);
            facts["remaining"]=budget.Remaining;
            facts["actorConfirmed"]=true;
            return End("completed","purchased");
        }
        catch (Exception error)
        {
            facts["error"]=(error.InnerException??error).GetType().Name;
            return End("unknown","purchase_error");
        }
    }

    private bool Received(ISalable item) => item is Stock seed && FarmRoutine.SeedStack(seed) &&
        seed.ItemId==order.id && seed.Stack==order.quantity;
}
