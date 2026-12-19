using System;
using System.Collections.Generic;
using System.Reflection;
using System.Text.Json;
using StardewValley;
using StardewValley.Menus;
using StardewValley.Minigames;

namespace StardewBridge;

// 本席当天已确认的总下注额。获胜不会补回额度，一手牌多次要牌只计一次。
internal sealed class Casino
{
    private int spent, before, stake;
    private IMinigame round;
    private string last;
    public int Remaining => Math.Max(0, Budget.ClubLimit() - spent);

    public string Join(int price, int balance)
    {
        spent += price;
        if (Game1.currentMinigame is not CalicoJack jack || Field<int>(jack,"currentBet") != price)
            return "未核实开局，额度已占用，请核对牌桌";
        round = jack;
        before = balance;
        stake = price;
        last = null;
        return $"已开局，赌注 {stake} 齐币";
    }

    private static T Field<T>(object game, string key) =>
        (T)(game.GetType().GetField(key, BindingFlags.NonPublic | BindingFlags.Instance)?.GetValue(game)
            ?? throw new MissingFieldException(game.GetType().Name, key));

    private record Choice(string Op, string Text, string Key, int Cost, ClickableComponent Target);

    public object Read() => Inspect(new());

    private object Inspect(List<Choice> choices)
    {
        var game = Game1.currentMinigame;
        int coins = Game1.player.clubCoins;
        int limit = Budget.ClubLimit(), remaining = Remaining;
        if (round != null && game != round)
        {
            last = $"已离开原局，未核实结算。原余额 {before}，当前 {coins} 齐币";
            round = null;
        }
        if (game is not (Slots or CalicoJack) || Game1.activeClickableMenu != null && !Admission.InExitDialogue(game))
            return last == null || game != null ? null : new { last, coins, spent, remaining, limit, actions = Array.Empty<object>() };
        string phase, status;
        int bet;
        int? total = null;
        var blocked = "";
        void Offer(string op, string label, string button, int cost, string state)
        {
            if (cost < 0 || cost > coins || cost > remaining)
            {
                blocked = cost > remaining ? "额度不足" : "余额不足";
                return;
            }
            var target = Field<ClickableComponent>(game, button);
            var center = target.bounds.Center;
            // 原生点击按坐标命中，布局挤压时不能把退出或小额下注点成另一项。
            string[] group = game is Slots ? new[]{"spinButton10","spinButton100","doneButton"} :
                button is "hit" or "stand" ? new[]{"hit","stand"} : new[]{"doubleOrNothing","playAgain","quit"};
            foreach (string other in group)
                if (other != button && Field<ClickableComponent>(game, other).bounds.Contains(center)) return;
            if (!target.bounds.Contains(center)) return;
            choices.Add(new("casino." + op, label, $"{coins}/{spent}/{limit}/{state}/{cost}", cost, target));
        }
        void Settle()
        {
            if (round != game) return;
            last = $"本局押 {stake} 齐币，余额 {before} → {coins}（{coins-before:+0;-0;0}）";
            round = null;
        }
        if (game is Slots slots)
        {
            phase = slots.spinning ? "spinning" : round == slots || slots.showResult || last != null ? "settled" : "ready";
            bet = slots.currentBet;
            status = slots.spinning ? $"老虎机转动中，已押 {bet} 齐币" : "老虎机";
            if (!slots.spinning)
            {
                // 输掉一局时 showResult 不亮，转轴停止才是两种结果共有的结算信号。
                Settle();
                foreach (int amount in new[]{10, 100})
                    Offer("spin", $"转一次 · 押 {amount} 齐币", "spinButton" + amount, amount, phase);
                Offer("quit", "离开老虎机", "doneButton", 0, phase);
            }
        }
        else
        {
            var jack = (CalicoJack)game;
            bet = Field<int>(jack, "currentBet");
            if (bet <= 0) return new {status="无法核对本局赌注，请本人操作"};
            bool settled = Field<bool>(jack, "showingResultsScreen");
            int sum = 0;
            bool visible = jack.playerCards.Count >= 2;
            foreach (var card in jack.playerCards)
                if (card.Length >= 2 && card[1] == CalicoJack.cardState_up) sum += card[0];
                else visible = false;
            if (visible) total = sum;
            phase = settled ? "settled" : visible && jack.playButtonsActive() && Field<int>(jack,"bustTimer") <= 0
                ? "playing" : "dealing";
            status = $"21 点 · 牌面 {total?.ToString() ?? "等待翻牌"} · 本局 {bet} 齐币";
            if (settled)
            {
                Settle();
                status += " · " + Field<string>(jack, "endTitle");
                int next = Field<bool>(jack, "highStakes") ? 1000 : CalicoJack.bet;
                if (coins >= bet)
                    Offer("again", $"再玩一局 · 押 {next} 齐币", "playAgain", next, phase);
                Offer("quit", "离开牌桌", "quit", 0, phase);
            }
            else if (phase == "playing" && coins >= bet && (round != game || bet == stake))
            {
                int cost = round == game ? 0 : bet;
                string state = $"{bet}/{sum}/{jack.playerCards.Count}";
                Offer("hit", $"要一张牌 · 本局风险 {bet} 齐币", "hit", cost, state);
                Offer("stand", $"停牌 · 结算本局 {bet} 齐币", "stand", cost, state);
            }
        }
        if (blocked.Length != 0) status += " · 部分下注不可用，" + blocked;
        var actions = choices.ConvertAll<object>(c => new {op=c.Op, label=c.Text, confirm=true, args=new {key=c.Key}});
        return new {status, phase, coins, limit, remaining, spent, bet, total, last, actions};
    }

    public string Run(string op, JsonElement args)
    {
        var choices = new List<Choice>();
        Inspect(choices);
        var c = choices.Find(x => x.Op == op && x.Key == args.GetProperty("key").GetString());
        if (c == null) return "牌局、余额或授权已变化，请重新确认";
        var game = Game1.currentMinigame;
        if (c.Cost > 0)
        {
            before = Game1.player.clubCoins;
            stake = c.Cost;
            spent += stake;
            round = game;
            last = null;
        }
        var p = c.Target.bounds.Center;
        game.receiveLeftClick(p.X, p.Y, true);
        if (op == "casino.quit") return Game1.currentMinigame == null ? "已离开" : "请核对是否离开";
        if (op == "casino.again" && Game1.currentMinigame is CalicoJack next && next != game &&
            Field<int>(next, "currentBet") == stake)
        {
            Admission.Replay(game);
            round = next;
            return $"已开新局，赌注 {stake} 齐币";
        }
        if (op == "casino.spin" && game is Slots slots && slots.spinning && slots.currentBet == stake &&
            Game1.player.clubCoins == before - stake) return $"已扣 {stake} 齐币，等待转动结束";
        if (op is "casino.hit" or "casino.stand") return "已点击，等牌桌更新后核对点数和余额";
        return "未核实本次结果，额度已占用，请检查牌桌或老虎机";
    }
}
