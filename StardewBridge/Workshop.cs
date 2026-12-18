using System;
using System.Collections.Generic;
using System.Runtime.CompilerServices;
using System.Text.Json;
using Microsoft.Xna.Framework.Input;
using StardewModdingAPI;
using StardewValley;
using StardewValley.Menus;
using StardewValley.Objects;

namespace StardewBridge;

internal static class Workshop
{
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
