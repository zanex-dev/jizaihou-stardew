using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using System.Runtime.CompilerServices;
using System.Text.Json;
using Microsoft.Xna.Framework.Input;
using StardewModdingAPI;
using StardewValley;
using StardewValley.Menus;
using StardewValley.Objects;

namespace StardewBridge;

internal sealed record CraftOrder(string recipe,string key,int quantity);

internal static class Workshop
{
    private sealed record Stack(string id,int quality,int count,string stamp,bool plain);
    private sealed record Ingredient(string id,int quality,int count,int stock);
    private sealed record Plan(string recipe,string label,string output,int perCraft,int available,
        Ingredient[] ingredients,string key,string reason);
    private sealed record Catalog(ulong Save,int Day,int Screen,int Capacity,Stack[] Bag,
        (string Name,string Data)[] Learned,Plan[] Rows);
    private static readonly ConditionalWeakTable<Farmer,Catalog> previews=new();

    private static Stack[] Snapshot(Farmer who)
    {
        var result=new Stack[who.Items.Count];
        for(int i=0;i<result.Length;i++)
            if (who.Items[i] is Item item)
                result[i]=new(item.QualifiedItemId,item.Quality,item.Stack,Depot.Stamp(item),
                    Depot.Plain(item) && !item.isLostItem && string.IsNullOrEmpty(item.SetFlagOnPickup) &&
                    !who.IsEquippedItem(item));
        return result;
    }

    private static (string,string)[] Learned(Farmer who)
    {
        var keys=new List<(string,string)>();
        foreach (var name in who.craftingRecipes.Keys)
            if (CraftingRecipe.craftingRecipes.TryGetValue(name,out string data)) keys.Add((name,data));
        return keys.ToArray();
    }

    // 只用已学非烹饪配方和本席背包。原版类别材料、特殊替代规则和多种随机产物不能逐项对账。
    private static Plan InspectRecipe(Farmer who,CraftingRecipe recipe,Stack[] bag)
    {
        string output=null;
        int yield=recipe.numberProducedPerCraft;
        var materials=new List<Ingredient>();
        Plan Row(int count,string reason=null)=>new(recipe.name,recipe.DisplayName,output,yield,count,
            materials.ToArray(),count>0 ? Guid.NewGuid().ToString("N") : null,reason);
        if (recipe.isCookingRecipe || recipe.itemToProduce?.Count!=1 || yield is <1 or >999 ||
            recipe.GetItemData(true) is not {IsErrorItem:false} product || !ItemRegistry.Exists(product.QualifiedItemId))
            return Row(0,"unknown_output");
        output=product.QualifiedItemId;
        if (recipe.recipeList==null || recipe.recipeList.Count==0) return Row(0,"missing_recipe");
        int available=99;
        foreach(var (raw,amount) in recipe.recipeList)
        {
            if (string.IsNullOrEmpty(raw) || raw.StartsWith("-",StringComparison.Ordinal) || amount is <1 or >999)
                return Row(0,"ambiguous_ingredient");
            var id=ItemRegistry.QualifyItemId(raw);
            if (id==null || !ItemRegistry.Exists(id) || id==output || materials.Exists(m=>m.id==id))
                return Row(0,"ambiguous_ingredient");
            int stock=0,quality=0;
            for(int i=0;i<bag.Length;i++)
            {
                var stack=bag[i];
                if (stack==null) continue;
                bool matches=CraftingRecipe.ItemMatchesForCrafting(who.Items[i],raw);
                if (!matches && stack.id!=id) continue;
                if (!matches || stack.id!=id || !stack.plain || i>=who.MaxItems ||
                    stock>0 && stack.quality!=quality || stack.count>999) return Row(0,"unsafe_ingredient");
                quality=stack.quality;
                stock+=stack.count;
            }
            materials.Add(new(id,quality,amount,stock));
            available=Math.Min(available,stock/amount);
        }
        available=Math.Min(available,recipe.getCraftableCount((IList<Item>)null));
        if (available<1 || !recipe.doesFarmerHaveIngredientsInInventory()) return Row(0,"missing_ingredients");
        int room=0;
        bool stackable=output.StartsWith("(O)",StringComparison.Ordinal);
        for(int i=0;i<Math.Min(bag.Length,who.MaxItems);i++)
        {
            if (bag[i]==null) room+=stackable ? 999/yield : 1;
            else if (bag[i].id==output && bag[i].quality==0 && stackable)
            {
                if (!bag[i].plain) return Row(0,"unsafe_output");
                room+=Math.Max(0,who.Items[i].getRemainingStackSpace()/yield);
            }
        }
        return room>0 ? Row(Math.Min(available,room)) : Row(0,"bag_full");
    }

    private static bool Unchanged(Catalog old,Farmer who,Stack[] bag,(string,string)[] learned) =>
        old.Save==Game1.uniqueIDForThisGame && old.Day==Game1.Date.TotalDays && old.Screen==Context.ScreenId &&
        old.Capacity==who.MaxItems && old.Bag.SequenceEqual(bag) && old.Learned.SequenceEqual(learned);

    // 不开菜单、不生成样品。向控制器给出的 key 仅对应这一席这一版整包和配方。
    public static object Recipes()
    {
        if (!Context.IsWorldReady || !Game1.player.IsLocalPlayer || Context.IsMainPlayer) return null;
        var who=Game1.player;
        var bag=Snapshot(who);
        var learned=Learned(who);
        if (previews.TryGetValue(who,out var old) && Unchanged(old,who,bag,learned)) return old.Rows;
        var rows=new List<Plan>();
        foreach(var (name,_) in learned)
        {
            var recipe=new CraftingRecipe(name,false);
            if (recipe.name==name) rows.Add(InspectRecipe(who,recipe,bag));
        }
        var book=new Catalog(Game1.uniqueIDForThisGame,Game1.Date.TotalDays,Context.ScreenId,who.MaxItems,
            bag,learned,rows.ToArray());
        previews.Remove(who);
        previews.Add(who,book);
        return book.Rows;
    }

    internal sealed class Craft : IJobAction
    {
        private readonly SeatBinding binding;
        private readonly JobLedger ledger;
        private readonly JobRequest job;
        private readonly CraftOrder order;
        private readonly Farmer actor;
        private readonly GameLocation map;
        private readonly long deadline;
        private readonly Dictionary<string,object> facts=new();
        private long sample;
        private int completed,pageIndex;
        private bool closeAttempted;
        private Catalog book;
        private Plan plan;
        private Stack[] before;
        private GameMenu menu;
        private CraftingPage page;
        private ClickableTextureComponent button;
        public string Status { get; private set; }="running";
        public string Reason { get; private set; }="checking";
        public string Outcome { get; private set; }="unknown";
        public object Evidence=>facts;

        public Craft(SeatBinding binding,JobLedger ledger,JobRequest cmd,long beforeSample,long deadlineMs,CraftOrder order)
        {
            this.binding=binding;
            this.ledger=ledger;
            job=cmd;
            this.order=order;
            actor=Game1.player;
            map=Game1.currentLocation;
            sample=beforeSample;
            deadline=deadlineMs;
        }

        private bool Local()
        {
            var tile=job.args.tile;
            return Context.IsWorldReady && Context.IsSplitScreen && !Context.IsMainPlayer && actor==Game1.player &&
                actor.IsLocalPlayer && binding.Seat==job.seat && binding.Owns(Context.ScreenId,actor.UniqueMultiplayerID) &&
                job.farmer==actor.UniqueMultiplayerID.ToString(CultureInfo.InvariantCulture) &&
                (book==null || book.Save==Game1.uniqueIDForThisGame) && job.day==Game1.Date.TotalDays &&
                map!=null && map==actor.currentLocation && map==Game1.currentLocation && job.args.map==map.NameOrUniqueName &&
                actor.TilePoint.X==tile[0] && actor.TilePoint.Y==tile[1] && actor.TemporaryItem==null &&
                actor.CursorSlotItem==null && !actor.UsingTool && !actor.isEating && Game1.currentMinigame==null &&
                !Game1.eventUp && !Game1.dialogueUp && !Game1.IsFading() && Game1.locationRequest==null &&
                !Game1.paused && !Game1.HostPaused && Game1.GetKeyboardState().GetPressedKeyCount()==0 &&
                Game1.oldKBState.GetPressedKeyCount()==0;
        }

        private bool Ours()=>menu!=null && Game1.activeClickableMenu==menu && menu.GetChildMenu()==null &&
            menu.GetCurrentPage()==page && page!=null && page.GetChildMenu()==null && !page.cooking &&
            page._materialContainers?.Count is null or 0 && page.inventory?.actualInventory==actor.Items;

        private bool Close()
        {
            if (closeAttempted || menu==null || !Local() || !Ours() || page.heldItem!=null || !menu.readyToClose())
                return false;
            closeAttempted=true;
            menu.exitThisMenuNoSound();
            bool closed=Game1.activeClickableMenu==null;
            facts["menuClosed"]=closed;
            return closed;
        }

        private string End(string status,string reason)
        {
            if (!closeAttempted) Close();
            if (status=="completed") Outcome="done";
            Reason=reason;
            return Status=status;
        }

        public void Stop()
        {
            if (Status=="running") End("cancelled","stopped");
        }

        public void ReleaseFrame()
        {
            if (Status=="running" && Context.ScreenId==binding.Screen && (!Local() || menu!=null && !Ours()))
                End("interrupted","control_changed");
        }

        private string Open()
        {
            if (job.op!="craft" || job.args.owner!=job.seat || order==null || order.quantity is <1 or >99 ||
                string.IsNullOrEmpty(order.key) || !Context.IsPlayerFree || Game1.activeClickableMenu!=null ||
                !actor.CanMove || actor.isMoving()) return End("blocked","invalid_order");
            before=Snapshot(actor);
            if (!previews.TryGetValue(actor,out book) || !Unchanged(book,actor,before,Learned(actor)))
                return End("blocked","preview_changed");
            plan=Array.Find(book.Rows,r=>r.recipe==order.recipe && r.key==order.key);
            if (plan==null || order.quantity>plan.available) return End("blocked","invalid_recipe");
            previews.Remove(actor);
            facts["map"]=job.args.map;
            facts["tile"]=job.args.tile;
            facts["recipe"]=plan.recipe;
            facts["output"]=plan.output;
            facts["perCraft"]=plan.perCraft;
            facts["quantity"]=order.quantity;
            facts["beforeSample"]=sample;
            facts["attempted"]=false;
            facts["menuClosed"]=false;
            Record();
            menu=new GameMenu(GameMenu.craftingTab,playOpeningSound:false);
            if (Game1.activeClickableMenu!=null || menu.GetCurrentPage() is not CraftingPage current ||
                current.cooking || current._materialContainers?.Count>0 || current.heldItem!=null ||
                current.inventory?.actualInventory!=actor.Items) return End("blocked","wrong_page");
            page=current;
            for(int i=0;i<page.pagesOfCraftingRecipes.Count;i++)
            foreach(var (part,recipe) in page.pagesOfCraftingRecipes[i])
                if (recipe.name==plan.recipe)
                {
                    if (button!=null) return End("blocked","ambiguous_recipe");
                    button=part;
                    pageIndex=i;
                }
            if (button==null) return End("blocked","not_listed");
            Game1.activeClickableMenu=menu;
            Reason="opening";
            return Status;
        }

        public string Tick(long newSample,long nowMs)
        {
            if (Status!="running" || Context.ScreenId!=binding.Screen) return Status;
            if (!ledger.Owns(job)) return End("cancelled","revoked");
            if (!Local()) return End("interrupted","control_changed");
            if (nowMs>=deadline) return End("interrupted","timeout");
            if (newSample<=sample) return Status;
            sample=newSample;
            if (menu==null) return Open();
            if (!Ours() || page.heldItem!=null) return End("interrupted","menu_changed");
            if (book.Capacity!=actor.MaxItems || !before.SequenceEqual(Snapshot(actor)) ||
                !book.Learned.SequenceEqual(Learned(actor))) return End("blocked","inventory_changed");
            if (page.currentCraftingPage!=pageIndex)
            {
                var step=page.currentCraftingPage<pageIndex ? page.downButton : page.upButton;
                int prior=page.currentCraftingPage;
                if (!Safe(page,step)) return End("blocked","page_unavailable");
                Click(page,step);
                if (page.currentCraftingPage==prior) return End("blocked","page_unavailable");
                return Status;
            }
            if (pageIndex>=page.pagesOfCraftingRecipes.Count ||
                !page.pagesOfCraftingRecipes[pageIndex].TryGetValue(button,out var recipe) ||
                recipe.name!=order.recipe || !Safe(page,button)) return End("blocked","recipe_changed");
            var check=InspectRecipe(actor,recipe,before);
            if (check.output!=plan.output || check.perCraft!=plan.perCraft ||
                check.available<order.quantity-completed || !check.ingredients.SequenceEqual(
                    plan.ingredients.Select(i=>i with {stock=i.stock-completed*i.count})))
                return End("blocked","recipe_changed");
            return Make();
        }

        private void Record()
        {
            facts["completed"]=completed;
            facts["produced"]=completed*plan.perCraft;
            facts["spent"]=plan.ingredients.Select(i=>new{i.id,i.quality,count=i.count*completed}).ToArray();
        }

        private bool Verified(Stack[] after)
        {
            if (after.Length!=before.Length) return false;
            var need=plan.ingredients.ToDictionary(i=>i.id,i=>i.count);
            int gained=0;
            for(int i=0;i<before.Length;i++)
            {
                var old=before[i];
                var now=after[i];
                if (old==now) continue;
                if (old!=null && need.TryGetValue(old.id,out int left))
                {
                    if (now!=null && now.id!=plan.output)
                    {
                        if (now.count<1 || now.count>=old.count || old with {count=now.count}!=now) return false;
                        need[old.id]=left-old.count+now.count;
                        continue;
                    }
                    need[old.id]=left-old.count;
                    old=null;
                }
                else if (old!=null && (old.id!=plan.output || !old.plain || now==null ||
                    now.count<=old.count || old with {count=now.count}!=now)) return false;
                if (now==null) continue;
                if (now.id!=plan.output || now.quality!=0 || now.count<1) return false;
                gained+=now.count-(old?.count??0);
            }
            return gained==plan.perCraft && need.Values.All(n=>n==0);
        }

        private bool Deposit()
        {
            if (page.heldItem is not Item item) return true;
            if (item.QualifiedItemId!=plan.output || item.Quality!=0 || item.Stack!=plan.perCraft) return false;
            var grid=page.inventory;
            int dest=-1;
            for(int i=0;i<Math.Min(actor.Items.Count,actor.MaxItems);i++)
            {
                var stack=actor.Items[i];
                if (stack==null) { if(dest<0)dest=i; continue; }
                if (before[i]?.plain==true && before[i].stamp==Depot.Stamp(stack) && stack.QualifiedItemId==plan.output &&
                    stack.canStackWith(item) && stack.getRemainingStackSpace()>=item.Stack) { dest=i; break; }
            }
            if (dest<0 || dest>=grid.inventory.Count) return false;
            var cell=grid.inventory[dest];
            var p=cell.bounds.Center;
            if (!Safe(page,cell) || grid.getInventoryPositionOfClick(p.X,p.Y)!=dest) return false;
            var expected=actor.Items[dest]??item;
            Click(page,cell);
            return page.heldItem==null && ReferenceEquals(expected,actor.Items[dest]);
        }

        private string Make()
        {
            facts["attempted"]=true;
            facts["attemptedCount"]=completed+1;
            try
            {
                // 原版页面处理配方消耗、成品、统计和成就。每帧仅做一次，余下次数逐次复核。
                Click(page,button);
                if (!Local() || !ledger.Owns(job) || !Ours() || !Deposit() || !Local() || !Ours() || !ledger.Owns(job))
                    return End("unknown","unverified_delivery");
                var after=Snapshot(actor);
                if (!Verified(after)) return End("unknown","unverified_changes");
                if (completed+1==order.quantity && (!Close() || !Local() || !after.SequenceEqual(Snapshot(actor))))
                    return End("unknown","unverified_close");
                before=after;
                completed++;
                Record();
                facts["afterSample"]=sample;
                facts["actorConfirmed"]=true;
                Reason="crafting";
                return completed==order.quantity ? End("completed","crafted") : Status;
            }
            catch (Exception error)
            {
                facts["error"]=error.GetType().Name;
                return End("unknown","craft_error");
            }
        }
    }

    private sealed record Choice(string Op, string Label, string Key, Func<string> Apply);
    private sealed class Receipt
    {
        public readonly ulong Save = Game1.uniqueIDForThisGame;
        public readonly int Day = Game1.Date.TotalDays;
        public List<string> Materials = new();
        public object Result, Dye;
    }
    private static readonly ConditionalWeakTable<Farmer, Receipt> receipts = new();

    private static Receipt Current(bool create = false)
    {
        if (receipts.TryGetValue(Game1.player, out var r))
        {
            if (r.Save == Game1.uniqueIDForThisGame && r.Day == Game1.Date.TotalDays) return r;
            receipts.Remove(Game1.player);
        }
        return create ? receipts.GetValue(Game1.player, _ => new Receipt()) : null;
    }

    private static string Fingerprint(Item item) => item == null ? "-" :
        $"{RuntimeHelpers.GetHashCode(item)}:{item.QualifiedItemId}:{item.Stack}:{item.Quality}" +
        (item is Tool tool ? $":{tool.UpgradeLevel}:{tool.enchantments.Count}" : "");

    private static object Describe(Item item, int? slot = null) => item == null ? null : new
    {
        slot, id = item.QualifiedItemId, name = item.DisplayName, count = item.Stack, quality = item.Quality,
        color = item is Clothing clothing ? clothing.clothesColor.Value.ToString() : null,
        enchantments = item is Tool tool ? tool.enchantments.Count : (int?)null
    };

    private static object Clothes(object returned = null) => new
    {
        shirt = Describe(Game1.player.shirtItem.Value), pants = Describe(Game1.player.pantsItem.Value), returned
    };

    public static object Read()
    {
        if (!Context.IsWorldReady || !Game1.player.IsLocalPlayer) return null;
        var view = Inspect(new List<Choice>());
        var receipt = Current();
        var bag = Game1.player.Items;
        if (view == null)
        {
            if (receipt == null) return null;
            view = new() { ["menu"] = null, ["actions"] = Array.Empty<object>() };
        }
        else
        {
            var inventory = new List<object>();
            for (int i = 0; i < Math.Min(bag.Count, Game1.player.MaxItems); ++i)
                if (bag[i] != null) inventory.Add(Describe(bag[i], i));
            view["inventory"] = inventory;
        }
        view["shardStock"] = bag.CountId("(O)848");
        view["materialStock"] = receipt?.Materials.ConvertAll(id => new { id, count = bag.CountId(id) });
        view["lastResult"] = receipt?.Result;
        view["clothes"] = Clothes();
        view["lastDye"] = receipt?.Dye;
        return view;
    }

    public static string Run(string op, JsonElement args)
    {
        if (args.ValueKind != JsonValueKind.Object || !args.TryGetProperty("key", out var key) ||
            key.ValueKind != JsonValueKind.String) return "请使用工作台当前显示的操作";
        var choices = new List<Choice>();
        Inspect(choices);
        foreach (var choice in choices)
            if (choice.Op == op && choice.Key == key.GetString()) return choice.Apply();
        return "菜单、材料、手持物或费用已变化，请重新确认";
    }

    private static object[] Buttons(List<Choice> choices) => choices.ConvertAll<object>(c =>
        new { op = c.Op, label = c.Label, args = new { key = c.Key }, confirm = true }).ToArray();

    private static bool Busy(MenuWithInventory m) => m switch
    {
        TailoringMenu t => t.IsBusy(), ForgeMenu f => f.IsBusy(), DyeMenu d => d.IsBusy(), _ => true
    };

    private static Dictionary<string, object> Inspect(List<Choice> choices)
    {
        if (!Context.IsWorldReady || !Game1.player.IsLocalPlayer || Game1.activeClickableMenu is not { } ui ||
            ui.GetChildMenu() != null || Game1.IsFading()) return null;
        string session = $"{Game1.player.UniqueMultiplayerID}:{RuntimeHelpers.GetHashCode(ui)}:";
        if (ui is CharacterCustomization color) return Colors(color, session, choices);
        if (ui is not MenuWithInventory m) return null;
        List<ClickableTextureComponent> slots;
        ClickableTextureComponent start;
        Item preview = null;
        bool ready = false, variable = false;
        int shards = 0;
        string label = "";
        bool busy = Busy(m);
        var keys = Game1.GetKeyboardState();
        bool locked = busy || keys.IsKeyDown(Keys.LeftShift) || keys.IsKeyDown(Keys.RightShift);
        if (m is TailoringMenu t)
        {
            slots = new() { t.leftIngredientSpot, t.rightIngredientSpot };
            start = t.startTailoringButton;
            var left = slots[0].item; var right = slots[1].item;
            if (!busy && left != null && right != null && t.IsValidCraft(left, right))
            {
                variable = t.IsMultipleResultCraft(left, right);
                preview = variable ? null : t.craftResultDisplay?.item;
                ready = t.CanFitCraftedItem();
                bool spend = t.GetRecipeForItems(left, right)?.SpendRightItem ?? true;
                label = $"缝制 {left.DisplayName} ×1 + {right.DisplayName}{(spend ? " ×1" : "（保留）")} → " +
                    (variable ? "随机成品" : preview?.DisplayName ?? "依游戏结果");
            }
        }
        else if (m is ForgeMenu f)
        {
            slots = new() { f.leftIngredientSpot, f.rightIngredientSpot };
            start = f.startTailoringButton;
            var left = slots[0].item; var right = slots[1].item;
            if (!busy && left != null && right != null && f.IsValidCraft(left, right))
            {
                shards = f.GetForgeCost(left, right);
                int stock = Game1.player.Items.CountId("(O)848");
                variable = right.QualifiedItemId is "(O)74" or "(O)72" or "(O)852";
                preview = variable ? null : f.craftResultDisplay?.item;
                ready = shards >= 0 && stock >= shards && f.CanFitCraftedItem();
                label = $"锻造 {left.DisplayName} + {right.DisplayName} ×1，消耗火山晶石 ×{shards}（背包 {stock}）" +
                    (right.QualifiedItemId == "(O)852" ? "随机重掷固有附魔，替换原有固有附魔" : variable ? "（随机效果）" : "");
            }
        }
        else if (m is DyeMenu d)
        {
            slots = d.dyePots;
            start = d.dyeButton;
            ready = slots.Count == 6 && d.CanDye() && DyeMenu.IsWearingDyeable();
            if (ready)
            {
                label = "消耗六份染料进入选色（" + string.Join("、", slots.ConvertAll(s => s.item.DisplayName)) + "）";
                session += Fingerprint(Game1.player.shirtItem.Value) + "/" + Fingerprint(Game1.player.pantsItem.Value);
            }
        }
        else return null;

        string key = session + "/" + Fingerprint(m.heldItem) + "/" + string.Join("/", slots.ConvertAll(s => Fingerprint(s.item)));
        if (!locked)
        {
            if (m.heldItem != null)
                OfferReturn(m, null, key, choices);
            else
            {
                if (ready && Safe(m, start))
                    choices.Add(new("craft.start", label, key + "/" + shards + "/" + label, () => Start(m, start, slots)));
                foreach (var slot in slots)
                    if (slot.item != null && Safe(m, slot)) OfferReturn(m, slot, key, choices);
                var bag = Game1.player.Items;
                for (int i = 0; i < Math.Min(bag.Count, Game1.player.MaxItems); ++i)
                {
                    var item = bag[i];
                    if (item == null || Game1.player.IsEquippedItem(item)) continue;
                    int n = Destination(m, slots, item);
                    if (n < 0 || n >= slots.Count || slots[n].item != null || !Safe(m, slots[n])) continue;
                    var cell = Cell(m, i);
                    if (cell == null) continue;
                    string where = m is DyeMenu ? $"第 {n+1} 缸 ×1" : n == 0 ? "左槽" : "右槽";
                    int source = i;
                    choices.Add(new("craft.place", $"背包 {i+1} · {item.DisplayName} → {where}",
                        $"{key}/{i}/{n}/{Fingerprint(item)}", () => Place(m, slots[n], cell, source, item)));
                }
            }
        }
        return new() { ["menu"] = ui.GetType().Name, ["busy"] = busy, ["locked"] = locked,
            ["slots"] = slots.ConvertAll(s => Describe(s.item)), ["preview"] = Describe(preview),
            ["variable"] = variable, ["held"] = Describe(m.heldItem), ["shards"] = shards, ["actions"] = Buttons(choices) };
    }

    private static int Destination(MenuWithInventory m, List<ClickableTextureComponent> slots, Item item)
    {
        if (m is DyeMenu d) return d.HighlightItems(item) ? d.GetPotIndex(item) : -1;
        var left = slots[0].item; var right = slots[1].item;
        if (left != null && right != null) return -1;
        if (m is ForgeMenu f)
        {
            if (!f.HighlightItems(item)) return -1;
            if (left != null) return f.IsValidCraft(left, item) ? 1 : -1;
            return item is Tool or Ring && (right == null || f.IsValidCraft(item, right)) ? 0 : -1;
        }
        var t = (TailoringMenu)m;
        if (!t.HighlightItems(item) || !t.IsValidCraftIngredient(item)) return -1;
        if (left != null) return t.IsValidCraft(left, item) ? 1 : -1;
        if (right != null) return t.IsValidCraft(item, right) ? 0 : -1;
        if (item is Boots || item is Clothing c && c.dyeable.Value) return 0;
        foreach (var recipe in t._tailoringRecipes)
            if (recipe.FirstItemTags is { Count: > 0 } tags && tags.TrueForAll(tag => item.HasContextTag(tag))) return 0;
        return -1;
    }

    private static bool Safe(IClickableMenu menu, ClickableComponent part)
    {
        if (part == null || !part.visible) return false;
        var p = part.bounds.Center;
        return menu.isWithinBounds(p.X, p.Y) && part.containsPoint(p.X, p.Y);
    }

    private static ClickableComponent Cell(MenuWithInventory menu, int index)
    {
        var inv = menu.inventory;
        if (index >= inv.inventory.Count || index >= inv.actualInventory.Count ||
            !ReferenceEquals(inv.actualInventory[index], Game1.player.Items[index])) return null;
        var cell = inv.inventory[index];
        var p = cell.bounds.Center;
        return Safe(menu, cell) && inv.getInventoryPositionOfClick(p.X, p.Y) == index ? cell : null;
    }

    private static void Click(IClickableMenu menu, ClickableComponent part)
    {
        var p = part.bounds.Center;
        menu.receiveLeftClick(p.X, p.Y);
    }

    private static string Place(MenuWithInventory menu, ClickableComponent slot, ClickableComponent cell, int index, Item item)
    {
        int count = item.Stack;
        Click(menu, cell);
        if (!ReferenceEquals(menu.heldItem, item) || Game1.player.Items[index] != null)
            return "取料未核实，请检查背包和手持物";
        Click(menu, slot);
        // 原生染缸只取一份，余料退回刚腾出的格。拒绝入槽也沿原路退料。
        if (menu.heldItem == item && Game1.player.Items[index] == null) Click(menu, cell);
        if (menu.heldItem != null) return "余料仍在手中，请先收回";
        int total = (slot.item?.Stack ?? 0) + (Game1.player.Items[index]?.Stack ?? 0);
        return slot.item?.QualifiedItemId == item.QualifiedItemId && total == count
            ? $"已放入{item.DisplayName} ×{slot.item.Stack}" : "放料未完成，请检查原格和材料槽";
    }

    private static void OfferReturn(MenuWithInventory menu, ClickableComponent slot, string key, List<Choice> choices)
    {
        var item = slot?.item ?? menu.heldItem;
        if (Game1.player.IsEquippedItem(item)) return;
        var bag = Game1.player.Items;
        for (int i = 0; i < Math.Min(bag.Count, Game1.player.MaxItems); ++i)
        {
            var old = bag[i];
            if (old != null && (!old.canStackWith(item) || old.getRemainingStackSpace() < item.Stack)) continue;
            var cell = Cell(menu, i);
            if (cell == null) continue;
            int index = i, expected = (old?.Stack ?? 0) + item.Stack;
            string verb = slot == null ? "收回手持物" : "退料";
            choices.Add(new(slot == null ? "craft.collect" : "craft.return", $"{verb} {item.DisplayName} → 背包 {i+1}",
                $"{key}/{Fingerprint(item)}/{i}/{Fingerprint(old)}", () =>
                {
                    if (slot != null) Click(menu, slot);
                    if (!ReferenceEquals(menu.heldItem, item)) return "请检查手持物，未写入背包";
                    Click(menu, cell);
                    if (menu.heldItem != null || bag[index]?.QualifiedItemId != item.QualifiedItemId || bag[index].Stack != expected)
                        return "收回未核实，请检查手持物和背包";
                    if (slot == null) Current(true).Result = Describe(bag[index], index);
                    return $"已收回{item.DisplayName}至背包 {index+1}";
                }));
            return;
        }
    }

    private static string Start(MenuWithInventory m, ClickableComponent button, List<ClickableTextureComponent> slots)
    {
        var materials = slots.ConvertAll(s => s.item.QualifiedItemId);
        Click(m, button);
        if (m is DyeMenu d)
        {
            if (Game1.activeClickableMenu is not CharacterCustomization { source: CharacterCustomization.Source.DyePots } ||
                !d.dyePots.TrueForAll(p => p.item == null)) return "染色未核实，请检查染缸";
        }
        else if (!Busy(m)) return "未确认开工，请检查工作台";
        Current(true).Materials = materials;
        return m is DyeMenu ? "六份染料已使用，请选色" : "已开始制作，结束后请查看并收回手持成品";
    }

    private static Dictionary<string, object> Colors(CharacterCustomization menu, string key, List<Choice> choices)
    {
        if (menu.source is not (CharacterCustomization.Source.ClothesDye or CharacterCustomization.Source.DyePots)) return null;
        string shirt = menu.source == CharacterCustomization.Source.DyePots ?
            menu.hairColorPicker?.getSelectedColor().ToString() : null;
        string pants = menu.pantsColorPicker?.getSelectedColor().ToString();
        key += $"/{menu.source}/{shirt}/{pants}/{Fingerprint(Game1.player.shirtItem.Value)}/{Fingerprint(Game1.player.pantsItem.Value)}";
        // 原生染缸页将上衣绑定到 hairColorPicker，单件裁缝染色只用 pantsColorPicker。
        void Palette(ColorPicker picker, string target)
        {
            if (picker == null) return;
            var rows = menu.colorPickerCCs.FindAll(c => picker.containsPoint(c.bounds.Center.X, c.bounds.Center.Y));
            if (rows.Count != 3) return;
            rows.Sort((a, b) => a.bounds.Y.CompareTo(b.bounds.Y));
            foreach (var (name, hue) in new[] { ("珊瑚红", 2), ("湖绿", 45), ("海蓝", 60) })
            {
                choices.Add(new("craft.color", $"将{target}调成{name}", $"{key}/{target}/{name}", () =>
                {
                    int[] hsv = { hue, 68, 85 };
                    for (int i = 0; i < 3; i++)
                    {
                        var r = rows[i].bounds;
                        int x = r.X + r.Width * hsv[i] / 100, y = r.Center.Y;
                        if (Game1.activeClickableMenu != menu || !picker.containsPoint(x, y))
                            return "选色界面已变化，请检查当前颜色";
                        menu.receiveLeftClick(x, y);
                        menu.releaseLeftClick(x, y);
                    }
                    return $"{target}当前颜色 {picker.getSelectedColor()}，请查看后确认";
                }));
            }
        }
        if (menu.source == CharacterCustomization.Source.DyePots && Game1.player.CanDyeShirt())
            Palette(menu.hairColorPicker, "上衣");
        if (menu.source == CharacterCustomization.Source.ClothesDye) Palette(menu.pantsColorPicker, "衣物");
        else if (Game1.player.CanDyePants()) Palette(menu.pantsColorPicker, "裤子");
        if (Safe(menu, menu.okButton))
            choices.Add(new("craft.apply", "确认当前染色并退出选色", key, () =>
            {
                // 单件染色时，原生菜单会在确认后把未穿戴的衣物还到背包，也可能掉落在地。
                var bag = Game1.player.Items;
                var before = new List<Clothing>();
                if (menu.source == CharacterCustomization.Source.ClothesDye)
                    for (int i = 0; i < bag.Count; i++)
                        if (bag[i] is Clothing c) before.Add(c);
                Click(menu, menu.okButton);
                if (Game1.activeClickableMenu == menu) return "选色尚未完成";
                object returned = null;
                if (menu.source == CharacterCustomization.Source.ClothesDye)
                    for (int i = 0; i < bag.Count; i++)
                        if (bag[i] is Clothing c && !before.Exists(old => ReferenceEquals(old, c)))
                        {
                            returned = Describe(c, i);
                            break;
                        }
                Current(true).Dye = Clothes(returned);
                return "已退出选色，请查看衣物";
            }));
        return new() { ["menu"] = menu.source.ToString(), ["shirt"] = shirt, ["pants"] = pants, ["actions"] = Buttons(choices) };
    }
}
