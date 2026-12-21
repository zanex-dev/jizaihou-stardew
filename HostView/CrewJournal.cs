using System;
using System.Collections.Generic;
using Microsoft.Xna.Framework;
using Microsoft.Xna.Framework.Graphics;
using StardewValley;
using StardewModdingAPI;

namespace StardewTrio.HostView;

public interface ICrewJournalApi
{
    string[] GetFarmJournal();
}

public sealed partial class ModEntry
{
    private ICrewJournalApi journal;
    private readonly record struct Memory(string Date, string Who, string Icon, string Text, Color Badge);
    private readonly List<Memory> memories = new(24);
    private bool journalReady, journalOpen;
    private int journalPage;
    private Rectangle journalTab, older, newer;

    private void ResetJournalButtons()
    {
        journalReady = false;
        journalTab = older = newer = default;
    }

    private void CloseJournal()
    {
        ResetJournalButtons();
        journalOpen = false;
        memories.Clear();
    }

    private void ToggleJournal()
    {
        modeButton = default;
        if (Immersive) crewButton = default;
        pinned = refreshCrew = true;
        noticeTicks = 0;
        bool opening = !journalOpen;
        CloseJournal();
        if (!opening) return;
        try
        {
            // 翻页只在这一份快照内移动。切回近况再打开才会读新的记事。
            var entries = journal.GetFarmJournal();
            if (entries == null) return;
            foreach (string raw in entries)
            {
                if (raw is { Length: > 0 and <= 40 }) ReadMemory(raw, lastChinese);
                if (memories.Count == 24) break;
            }
            journalPage = 0;
            journalOpen = true;
        }
        catch (Exception ex)
        {
            CloseJournal();
            log.LogOnce($"未能打开农场日记。{ex.Message}", LogLevel.Warn);
        }
    }

    private CrewRow Member(string seat)
    {
        if (seat is "p2" or "p3" or "p4")
            for (int i = 0; i < rowCount; ++i)
                if (rows[i].Visible && string.Equals(rows[i].Seat,seat,StringComparison.OrdinalIgnoreCase))
                    return rows[i];
        return default;
    }

    private void ReadMemory(string raw, bool zh)
    {
        static bool Day(string number, out int value) =>
            int.TryParse(number, out value) && value >= 0 && number == value.ToString();

        string[] parts = raw.Split(' ');
        if (parts.Length is not (4 or 5) || !Day(parts[0], out int day) || day > Game1.Date.TotalDays) return;
        string code = parts[1];
        bool linked = code is "picked" or "rainfish" or "welcome";
        if (parts.Length != (linked ? 5 : 4)) return;
        int since = 0;
        if (linked && (!Day(parts[4], out since) || day-since < (code == "welcome" ? 4 : 1) || day-since > 28)) return;
        bool pair = code is "relay" or "BusStop" or "Forest" or "Town" or "Saloon" or "welcome";
        var a = Member(parts[2]);
        var b = Member(parts[3]);
        if (!a.Visible || (pair ? !b.Visible || b.Id == a.Id : parts[3] != "-")) return;
        int then = since+1;
        (string icon, string text) = code switch
        {
            "water" => ("water", zh ? "你浇这头，我从那头浇过来。" : "You took one end. I took the other."),
            "greet" => ("crew", zh ? "浇完水，咱俩在田里打了个招呼。" : "I said hi after we watered together."),
            "gate" => ("help", zh ? "小屋门口通了，又能下地了！" : "I can get out of my cabin again!"),
            "path" => ("help", zh ? "总算能走到那块地了！" : "I can reach that patch again!"),
            "follow" => ("follow", zh ? "陪你出去走了走，回家啦。" : "Home after a walk with you."),
            "cast" => ("fish", zh ? "陪你钓了一竿，回家啦。" : "Home after a cast with you."),
            "picked" => ("harvest", zh ? $"第 {then} 天咱俩浇的那垄，今天一起收了。" : $"We picked what we watered on day {then}!"),
            "rainfish" => ("fish", zh ? $"第 {then} 天一起钓过，今天又在雨里钓了一竿。" : $"We fished on day {then} and again in the rain."),
            "welcome" => ("crew", zh ? $"上回见面是第 {then} 天。今天又挥手打了招呼。" : $"A welcome wave! Last together on day {then}."),
            "relay" => ("work", zh ? "头一回接过同伴手里的农活。" : "I lent a hand in the field."),
            "BusStop" => ("walk", zh ? "结伴去巴士站走了个来回。" : "We went to the bus stop and back."),
            "Forest" => ("walk", zh ? "两个人去森林转了一圈，回家了。" : "Back from a walk in the woods."),
            "Town" => ("walk", zh ? "结伴去镇上逛了一趟，平安回来了。" : "We went to town and back."),
            "Saloon" => ("walk", zh ? "一起去了酒吧，结伴回了家。" : "We went to the saloon and back."),
            _ => (null, null)
        };
        if (text == null) return;
        // 窄屏先换短句，尤其不能把前一次的日期或今日的收获截掉。
        if (Game1.smallFont.MeasureString(text).X > panelWidth-44)
            text = code switch
            {
                "water" => zh ? "你浇这头，我浇那头。" : "We shared a row.",
                "greet" => zh ? "浇完水打了个招呼。" : "A hello in the field.",
                "gate" => zh ? "门口通啦！" : "My door is clear!",
                "path" => zh ? "田里的路通啦！" : "The path is clear!",
                "follow" => zh ? "一起散步回来了。" : "Home from our walk.",
                "cast" => zh ? "一起钓鱼回来了。" : "Back from fishing.",
                "picked" => zh ? $"第 {then} 天同浇，今天同收。" : $"Picked from day {then}'s row.",
                "rainfish" => zh ? $"第 {then} 天同钓，雨里又一竿。" : $"Fishing pals from day {then}.",
                "welcome" => zh ? $"第 {then} 天一别，挥手重逢。" : $"Hi! Last met on day {then}.",
                "relay" => zh ? "帮忙干了点农活。" : "I lent a hand.",
                "BusStop" => zh ? "一起去了巴士站。" : "Bus stop and back.",
                "Forest" => zh ? "一起去了森林。" : "Woods and back.",
                "Town" => zh ? "一起去了镇上。" : "Town and back.",
                _ => zh ? "一起去了酒吧。" : "Saloon and back."
            };
        string date = zh ? $"第 {day+1L} 天" : $"Day {day+1L}";
        int space = panelWidth - 68 - (int)Math.Ceiling(Game1.smallFont.MeasureString(date).X);
        string who = a.Name;
        if (pair)
        {
            string join = code switch
            {
                "relay" => zh ? " 帮 " : " helped ",
                "welcome" => zh ? " 迎接 " : " greeted ",
                _ => zh ? " 和 " : " & "
            };
            int width = (space - (int)Math.Ceiling(Game1.smallFont.MeasureString(join).X))/2;
            who = Fit(a.Name, width) + join + Fit(b.Name, width);
            if (Game1.smallFont.MeasureString(who).X > space) who = a.Seat + (zh ? " 和 " : " & ") + b.Seat;
        }
        memories.Add(new Memory(date, Fit(who, space), icon, Fit(text, panelWidth-44), a.Badge));
    }

    private Rectangle JournalButton(SpriteBatch batch, string text, int x, int y, int line)
    {
        var font = Game1.smallFont;
        var box = new Rectangle(x,y-2,(int)Math.Ceiling(font.MeasureString(text).X)+16,line+4);
        bool hover = box.Contains(Utility.ModifyCoordinatesForUIScale(Helper.Input.GetCursorPosition().ScreenPixels).ToPoint());
        batch.Draw(Game1.staminaRect, box, hover ? new Color(255,208,122) : new Color(255,224,154));
        batch.Draw(Game1.staminaRect, new Rectangle(x,y+line,box.Width,2), Rule);
        batch.DrawString(font, text, new Vector2(x+8,y), hover ? Rust : Lake);
        return box;
    }

    private void DrawJournal(SpriteBatch batch, bool zh, int x, int y, int width, int bottom, int gap)
    {
        var font = Game1.smallFont;
        int line = gap-8;
        int perPage = Math.Clamp((bottom-y-54-2*gap)/(2*gap), 1, 3);
        int pages = Math.Max(1, (memories.Count+perPage-1)/perPage);
        journalPage = Math.Clamp(journalPage, 0, pages-1);
        int first = journalPage*perPage;
        int count = Math.Min(perPage, memories.Count-first);
        int height = 54 + (2 + 2*Math.Max(1,count))*gap;
        DrawBox(batch, new Rectangle(x,y,width,height), true);
        int right = x+width-20;
        y += 16;
        CrewIcons.Draw(batch, "book", x+20, y+line/2-10, 2);
        batch.DrawString(font, zh ? "农场日记" : "Farm journal", new Vector2(x+48,y), Ink);
        string back = zh ? "近况" : "Crew";
        journalTab = JournalButton(batch, back, right-16-(int)Math.Ceiling(font.MeasureString(back).X), y, line);
        y += gap;
        batch.Draw(Game1.staminaRect, new Rectangle(x+20,y,width-40,2), Rule);
        y += 10;
        if (count == 0)
        {
            batch.DrawString(font, zh ? "还没有共同回忆。" : "No memories yet.", new Vector2(x+22,y), Ink);
            string tip = zh ? "开启日程，试试一起浇水。" : "Try watering together.";
            batch.DrawString(font, Fit(tip,width-44), new Vector2(x+22,y+gap), Moss);
            y += 2*gap;
        }
        for (int i=0; i<count; ++i)
        {
            var item = memories[first+i];
            batch.Draw(Game1.staminaRect, new Rectangle(x+16,y-2,width-32,line+4), new Color(255,227,165));
            CrewIcons.Draw(batch, item.Icon, x+20, y+line/2-10, 2);
            batch.DrawString(font, item.Date, new Vector2(x+48,y), Rust);
            batch.DrawString(font, item.Who, new Vector2(right-font.MeasureString(item.Who).X,y), item.Badge);
            batch.DrawString(font, item.Text, new Vector2(x+22,y+gap), Ink);
            y += 2*gap;
        }
        batch.Draw(Game1.staminaRect, new Rectangle(x+20,y,width-40,2), Rule);
        y += 10;
        string page = $"{journalPage+1} / {pages}";
        batch.DrawString(font, page, new Vector2(x+(width-font.MeasureString(page).X)/2,y), Moss);
        if (journalPage > 0) newer = JournalButton(batch, zh ? "更近" : "Newer", x+20,y,line);
        string prev = zh ? "更早" : "Older";
        if (journalPage+1 < pages)
            older = JournalButton(batch, prev, right-16-(int)Math.Ceiling(font.MeasureString(prev).X), y, line);
    }
}
