using System;
using System.Collections.Generic;
using StardewValley;
using StardewValley.Menus;

namespace StardewBridge;

internal static class FarmPreview
{
    private static object Slot(Item item) => item == null ? null : new
    {
        id = item.QualifiedItemId, name = item.DisplayName, stack = item.Stack
    };

    public static object Read()
    {
        var menu = Game1.activeClickableMenu;
        var sewing = menu as TailoringMenu;
        var tailoring = new
        {
            menu = menu?.GetType().Name,
            open = sewing != null,
            left = Slot(sewing?.leftIngredientSpot?.item),
            right = Slot(sewing?.rightIngredientSpot?.item),
            result = Slot(sewing?.craftResultDisplay?.item)
        };

        var selected = (menu as CarpenterMenu)?.Blueprint;
        var buildings = new List<object>();
        // 检查图纸条件时避免消耗游戏的随机序列。
        var random = new Random();
        foreach (var building in Game1.getFarm().buildings)
        {
            var type = building.buildingType.Value;
            bool underConstruction = building.isUnderConstruction(ignoreUpgrades: false);
            var upgrades = new List<object>();
            buildings.Add(new
            {
                id = building.id.Value, type, x = building.tileX.Value, y = building.tileY.Value,
                underConstruction, upgrades
            });
            if (underConstruction || string.IsNullOrEmpty(type)) continue;
            foreach (var plan in Game1.buildingData)
            {
                var data = plan.Value;
                if (data.BuildingToUpgrade != type || data.Builder != Game1.builder_robin
                    || !GameStateQuery.CheckConditions(data.BuildCondition, random: random))
                    continue;

                // 木匠菜单中选定的外观可以覆盖图纸的默认报价。
                var skin = selected?.Id == plan.Key ? selected.Skin : null;
                var materials = skin?.BuildMaterials ?? data.BuildMaterials ?? new();
                upgrades.Add(new
                {
                    type = plan.Key, skin = skin?.Id,
                    cost = skin?.BuildCost ?? data.BuildCost,
                    days = skin?.BuildDays ?? data.BuildDays,
                    materials = materials.ConvertAll(m => new { id = m.ItemId, amount = m.Amount })
                });
            }
        }
        return new { buildings, tailoring };
    }
}
