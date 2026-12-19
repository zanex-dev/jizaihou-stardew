using System;
using System.Collections.Generic;
using System.Reflection;
using System.Text.Json;
using StardewValley;
using StardewValley.Menus;

namespace StardewBridge;

// 展览会的力量测试和转盘使用菜单，计时与收支由原生菜单处理。
internal sealed class FairGames
{
    private StrengthGame hammer;
    private int spent;
    private int? before;
    private string last;
    private sealed record Choice(string Id, string Label, string Key, Action Click);
    private static object Field(object m, string key) =>
        m.GetType().GetField(key, BindingFlags.Instance | BindingFlags.NonPublic)?.GetValue(m);

    public bool Busy => hammer != null;
    public void Stop() => hammer = null;

    public void Tick()
    {
        if (hammer != Game1.activeClickableMenu || Field(hammer,"clicked") is not false ||
            !Booths.CanMoveInput() || Game1.CurrentEvent?.playerControlSequenceID != "fair")
        {
            Stop();
            return;
        }
        if (Field(hammer,"power") is float power && power >= 99)
        {
            var m = hammer;
            Stop();
            m.receiveLeftClick(m.xPositionOnScreen + 10, m.yPositionOnScreen + 10);
        }
    }

    public object Read() => Inspect(new());

    private object Inspect(List<Choice> choices)
    {
        if (Game1.CurrentEvent is not { playerControlSequence:true, playerControlSequenceID:"fair" } e ||
            !e.isSpecificFestival("fall16") || Game1.currentMinigame != null || Game1.IsFading()) return null;
        var menu = Game1.activeClickableMenu;
        int tokens = Game1.player.festivalScore, left = Math.Max(0, Budget.WheelLimit()-spent);
        string status;
        if (menu is StrengthGame m && Field(m, "power") is float power && Field(m, "clicked") is bool clicked)
        {
            status = $"力量测试 · 力量 {power:0} · 星星币 {tokens}";
            if (!clicked && !Busy && Booths.CanMoveInput())
                choices.Add(new("fair.swing","下次力量条到顶时挥锤一次", "swing", () => hammer=m));
        }
        else if (menu is DialogueBox {isQuestion:true, characterDialogue:null} b &&
            !b.transitioning && b.safetyTimer <= 0 && Game1.currentLocation.afterQuestion == null &&
            Game1.currentLocation.lastQuestionKey == "wheelBet" && b.responses?.Length == 3 &&
            b.responseCC?.Count == 3 && b.responses[0].responseKey == "Orange" &&
            b.responses[1].responseKey == "Green" && b.responses[2].responseKey == "I")
        {
            status = $"转盘 · 星星币 {tokens}，剩余额度 {left}。先选颜色，再单独确认数量";
            if (left > 0 && tokens > 0)
                foreach (int i in new[]{0,1})
                    choices.Add(new("fair.color", $"选择{(i == 0 ? "橙" : "绿")}色，不下注", i.ToString(), () =>
                    {
                        var p = b.responseCC[i].bounds.Center;
                        b.performHoverAction(p.X,p.Y);
                        if (b.selectedResponse == i) b.receiveLeftClick(p.X,p.Y);
                    }));
        }
        else if (menu is NumberSelectionMenu n && Field(n,"behaviorFunction") is Delegate cb &&
            cb.Target == e && cb.GetInvocationList().Length == 1 && cb.Method.Name == "betStarTokens" &&
            Field(n,"currentValue") is int value && Field(n,"minValue") is 1 &&
            Field(n,"maxValue") is int max && Field(n,"price") is -1)
        {
            string color = e.specialEventVariable2 ? "绿" : "橙";
            string key = $"{color}/{value}/{tokens}/{left}";
            status = $"转盘 · {color}色 · 已选 {value} 星星币，余额 {tokens}，剩余额度 {left}";
            void Click(ClickableComponent c)
            {
                var p = c.bounds.Center;
                n.receiveLeftClick(p.X,p.Y);
            }
            if (value > 1) choices.Add(new("fair.less","少选一枚",key,()=>Click(n.leftButton)));
            if (value < max && value < left) choices.Add(new("fair.more","多选一枚",key,()=>Click(n.rightButton)));
            if (value > 0 && value <= max && value <= tokens && value <= left)
                choices.Add(new("fair.bet", $"押{color}色 · {value} 星星币", key, () =>
                {
                    before=tokens;
                    spent+=value;
                    last=null;
                    Click(n.okButton);
                }));
        }
        else if (menu is WheelSpinGame w)
        {
            bool done = Field(w,"doneSpinning") is true;
            if (done && before.HasValue)
            {
                last = $"转盘结算 · 星星币 {before} → {tokens}";
                before = null;
            }
            status = done ? last ?? $"转盘结束 · 星星币 {tokens}" : "转盘转动中";
        }
        else
        {
            if (before.HasValue) { last = $"未核实转盘结算，星星币 {before} → {tokens}"; before=null; }
            return last == null || menu != null ? null : new { status=last, spent, left };
        }
        var actions=choices.ConvertAll(c=>new { op=c.Id, label=c.Label, args=new { key=c.Key }, confirm=true });
        return new {status, tokens, spent, left, actions};
    }

    public string Run(string op, JsonElement args)
    {
        var list = new List<Choice>();
        Inspect(list);
        var choice = list.Find(c=>c.Id == op && c.Key == args.GetProperty("key").GetString());
        if (choice == null) return "摊位已变化，请刷新";
        choice.Click();
        return Busy ? "已安排本次挥锤" : "已点击，请核对菜单和星星币";
    }
}
