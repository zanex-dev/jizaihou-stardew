using System;
using Microsoft.Xna.Framework;
using Microsoft.Xna.Framework.Graphics;
using StardewModdingAPI;
using StardewValley;
using StardewValley.Menus;

namespace StardewTrio.HostView;

public sealed partial class ModEntry
{
    private readonly record struct CrewRow(int Screen, long Id, string Seat, string Name,
        string Kind, string Label, string Activity)
    {
        public bool Visible => Name != null && Activity != null;
        public bool Attention => Kind is "blocked" or "empty" or "tired" or "full" or "wait";
        public Color Tone => Attention ? Rust : Kind is "help" or "follow" or "return" ? Lake : Moss;
        public Color Badge => Seat switch { "P3" => Lake, "P4" => Plum, _ => Moss };
    }

    private static readonly Color Ink = new(78, 43, 23), Moss = new(40, 88, 53),
        Lake = new(38, 82, 113), Plum = new(119, 60, 83), Rust = new(143, 53, 21),
        Rule = new(190, 126, 67), Cream = new(255, 235, 180);

    private Rectangle crewButton, modeButton;
    private readonly CrewRow[] rows = new CrewRow[3];
    private bool pinned, refreshCrew, lastChinese;
    private int hoverFrames, noticeTicks, panelWidth, rowCount, hudWidth, hudHeight;
    private string note, continuation, alertIcon;

    private static void DrawBox(SpriteBatch batch, Rectangle box, bool bright)
    {
        IClickableMenu.drawTextureBox(batch, Game1.mouseCursors, new Rectangle(432, 439, 9, 9),
            box.X, box.Y, box.Width, box.Height, Color.White, 4f, false);
        int x = box.X+8, y = box.Y+8, w = box.Width-16, h = box.Height-16;
        batch.Draw(Game1.staminaRect, new Rectangle(x,y,w,h), bright ? new Color(255,239,195) : new Color(255,222,155));
        batch.Draw(Game1.staminaRect, new Rectangle(x,y,w,2), new Color(255,247,210));
        batch.Draw(Game1.staminaRect, new Rectangle(x,y+h-2,w,2), new Color(237,178,93));
    }

    private void ResetCrew()
    {
        CloseJournal();
        crewButton = modeButton = default;
        rowCount = hoverFrames = panelWidth = noticeTicks = 0;
        Array.Clear(rows, 0, rows.Length);
        refreshCrew = true;
    }

    private void ToggleCrew()
    {
        CloseJournal();
        modeButton = default;
        if (Immersive) crewButton = default;
        pinned = !pinned && (Immersive || noticeTicks == 0);
        noticeTicks = 0;
        hoverFrames = -1;
        refreshCrew = true;
    }

    private static string Fit(string text, int width, bool wrap = false)
    {
        if (string.IsNullOrWhiteSpace(text)) return null;
        var font = Game1.smallFont;
        if (font.MeasureString(text).X <= width) return text;
        if (!wrap) width -= (int)Math.Ceiling(font.MeasureString("...").X);
        int lo = 0, hi = text.Length;
        while (lo + 1 < hi)
        {
            int n = (lo + hi) / 2;
            if (font.MeasureString(text[..n]).X <= width) lo = n;
            else hi = n;
        }
        if (lo > 0 && char.IsHighSurrogate(text[lo-1])) --lo;
        if (!wrap) return text[..lo].TrimEnd() + "...";
        int space = text.LastIndexOf(' ', lo);
        return text[..(space > lo/2 ? space : lo)];
    }

    private static string Clean(string text) => text?.Replace('\r',' ').Replace('\n',' ').Replace('\t',' ').Trim();

    // 只读桥接提供的已核实名册，绝不给空席位套用前一人的近况。
    private void ReadCrew(ReadOnlySpan<long> ids, bool chinese, int width, bool live)
    {
        if (rowCount < 0 && !refreshCrew) return;
        var screens = GameRunner.instance.gameInstances;
        int count = screens.Count - 1;
        if (rowCount != count || panelWidth != width || lastChinese != chinese) refreshCrew = true;
        for (int i = 0; i < count; i++)
            if (rows[i].Screen != screens[i+1].instanceId || rows[i].Id != ids[i+1]) refreshCrew = true;
        if (!refreshCrew) return;
        if (rowCount != count || lastChinese != chinese || panelWidth != width) CloseJournal();
        refreshCrew = false;
        panelWidth = width;
        lastChinese = chinese;
        rowCount = count;
        string alert = null;
        try
        {
            for (int i = 0; i < count; i++)
            {
                int screen = screens[i+1].instanceId;
                long id = ids[i+1];
                string name = Fit(Clean(Game1.GetPlayer(id, true)?.Name), width/4);
                string seat = null, kind = null, label = null, task = null;
                if (live)
                {
                    var data = status.GetAssistantStatus(screen, id, chinese);
                    if (data is { Length: 4 } && data[0] is "p2" or "p3" or "p4" &&
                        !string.IsNullOrWhiteSpace(data[2]) && !string.IsNullOrWhiteSpace(data[3]))
                    {
                        seat = data[0].ToUpperInvariant();
                        kind = data[1];
                        label = Clean(data[2]);
                        task = Clean(data[3]);
                    }
                }
                else task = Clean(crew.GetAssistantActivity(screen, id, chinese));

                var previous = rows[i];
                if (previous.Id != id || previous.Screen != screen || previous.Seat != seat || previous.Name != name)
                    CloseJournal();
                var row = new CrewRow(screen, id, seat, name, kind, label,
                    Fit(task, width - width/4 - (live ? 116 : 70)));
                rows[i] = row;
                if (!row.Visible || !row.Attention) continue;
                bool fresh = previous.Id != id || previous.Kind != kind || previous.Seat != seat;
                if (fresh && !pinned) noticeTicks = 240;
                if (alert == null || fresh)
                {
                    alert = $"{name} · {task}";
                    alertIcon = row.Kind;
                }
            }
            if (alert == null) noticeTicks = 0;
            string message = alert ?? Clean(crew.GetCrewNote(chinese));
            int available = width - (Immersive && alert != null ? 68 : 44);
            note = Fit(message, available, true);
            continuation = note == null ? null : Fit(message[note.Length..].TrimStart(), available);
        }
        catch (Exception ex)
        {
            CloseJournal();
            log.LogOnce($"未取得队友近况。{ex.Message}", LogLevel.Warn);
            rowCount = -1;
            noticeTicks = 0;
        }
    }

    private void DrawCrew(SpriteBatch batch, ReadOnlySpan<long> ids, bool chinese, bool hover, int bottom, Rectangle anchor)
    {
        if (!hover) hoverFrames = 0;
        else if (hoverFrames is >= 0 and < 18) ++hoverFrames;
        bool live = CanHideBars && (config.ShowCrewBar || Immersive);
        if (!live && !pinned && hoverFrames < 18) return;

        int right = anchor.X + anchor.Width;
        int width = Math.Min(568, right - 16);
        if (right - 646 >= 404) width = Math.Min(width, right - 646);
        int x = right - width, y = anchor.Y + anchor.Height + 6;
        if (x < 646) y = Math.Max(y, 190);
        if (!live && (width < 404 || bottom - y < 100)) return;
        ReadCrew(ids, chinese, width, live);
        int shown = 0;
        bool attention = false;
        for (int i = 0; i < rowCount; ++i)
            if (rows[i].Visible) { ++shown; attention |= rows[i].Attention; }
        if (shown == 0) return;

        // 钟表与左上提示之间只够一个按钮时，第二个按钮靠右换行。
        bool stacked = live && !Immersive && button.Y < 190 && button.X - 6 - 646 < 116 + 26*shown
            && button.Y + button.Height*2 + 6 <= bottom;
        if (stacked) y = Math.Max(y, button.Y + 2*(button.Height + 6));
        var font = Game1.smallFont;
        string title = chinese ? "队友近况" : "Farmhands";
        string hint = chinese ? pinned || noticeTicks > 0 ? "Ctrl+F3 收起" : "Ctrl+F3 固定"
                              : pinned || noticeTicks > 0 ? "Ctrl+F3  Hide" : "Ctrl+F3  Pin";
        var header = font.MeasureString(title);
        var hintSize = font.MeasureString(hint);
        int line = Math.Max(20, (int)Math.Ceiling(Math.Max(header.Y, hintSize.Y)));
        int gap = line + 8;
        int height = 36 + gap * (1 + shown);
        int footer = note == null ? 0 : 12 + gap * (continuation == null ? 1 : 2);
        if (live && y + height + footer > bottom) footer = 0;

        bool room = width >= (live ? 330 : 404) && y + height + footer <= bottom;
        bool open = room && (pinned || noticeTicks > 0 || hoverFrames >= 18);
        if (live && !Immersive) DrawCrewBar(batch, chinese, shown, attention, stacked, room, open);
        journalReady = journal != null && live && (Immersive ? room : crewButton.Width > 0) && y + 54 + 4 * gap <= bottom;
        if (journalOpen && !journalReady) CloseJournal();
        if (Immersive && !pinned)
        {
            // 提醒没有点击区域。只画需要房主留意的这一条，保留原来的四秒倒计时。
            if (noticeTicks > 0 && attention && note != null)
            {
                int top = x < 646 ? Math.Max(anchor.Y,190) : anchor.Y;
                int lines = continuation != null && top+24+gap*2 <= bottom ? 2 : 1;
                int h = 24 + lines*gap;
                int w = lines == 2 ? width : Math.Min(width,68+(int)Math.Ceiling(font.MeasureString(note).X));
                if (top+h > bottom || w < 96) return;
                DrawBox(batch, new Rectangle(right-w,top,w,h), true);
                CrewIcons.Draw(batch,alertIcon,right-w+20,top+16+line/2-10,2);
                batch.DrawString(font,note,new Vector2(right-w+48,top+16),Rust);
                if (lines == 2) batch.DrawString(font,continuation,new Vector2(right-w+48,top+16+gap),Rust);
            }
            return;
        }
        if (!open) return;
        if (journalOpen)
        {
            DrawJournal(batch, chinese, x, y, width, bottom, gap);
            return;
        }
        DrawBox(batch, new Rectangle(x,y,width,height+footer), true);
        y += 16;
        if (live) CrewIcons.Draw(batch, "crew", x+20, y+line/2-10, 2);
        int inset = live ? 48 : 20;
        batch.DrawString(font, title, new Vector2(x+inset,y), Ink);
        int leftEdge = x + inset + (int)Math.Ceiling(header.X) + 18;
        int end = right-20;
        if (Immersive)
        {
            int close = (int)Math.Ceiling(font.MeasureString("X").X) + 16;
            crewButton = JournalButton(batch,"X",end-close,y,line);
            end = crewButton.X-12;
        }
        if (journalReady)
        {
            string tab = chinese ? "日记 Ctrl+J" : "Journal Ctrl+J";
            if (font.MeasureString(tab).X+16 > end-leftEdge) tab = chinese ? "日记" : "Journal";
            journalTab = JournalButton(batch, tab, leftEdge, y, line);
            leftEdge += journalTab.Width + 12;
        }
        if (CanHideBars && pinned)
        {
            string mode = chinese ? Immersive ? "退出沉浸" : "沉浸" : Immersive ? "Show bars" : "Hide bars";
            if (font.MeasureString(mode+" Ctrl+F8").X+16 <= end-leftEdge) mode += " Ctrl+F8";
            int w = (int)Math.Ceiling(font.MeasureString(mode).X)+16;
            if (w <= end-leftEdge) modeButton = JournalButton(batch,mode,end-w,y,line);
        }
        else if (leftEdge + hintSize.X + 20 <= x + width)
            batch.DrawString(font, hint, new Vector2(x+width-20-hintSize.X,y), Moss);
        y += gap;
        batch.Draw(Game1.staminaRect, new Rectangle(x+20,y,width-40,2), Rule);
        y += 8;
        for (int i = 0; i < rowCount; ++i)
        {
            var row = rows[i];
            if (!row.Visible) continue;
            int left = x+38;
            if (live)
            {
                if (row.Attention)
                    batch.Draw(Game1.staminaRect, new Rectangle(x+16,y-2,width-32,line+4), Cream);
                CrewIcons.Draw(batch, row.Kind, x+20, y+line/2-10, 2);
                batch.DrawString(font, row.Seat, new Vector2(x+48,y), row.Badge);
                left = x+84;
            }
            else
                batch.Draw(Game1.staminaRect, new Rectangle(x+20,y+line/2-4,8,8), Moss);
            batch.DrawString(font, row.Name, new Vector2(left,y), Ink);
            string detail = row.Attention && footer > 0 ? row.Label : row.Activity;
            batch.DrawString(font, detail, new Vector2(left+12+width/4,y), row.Tone);
            y += gap;
        }
        if (footer > 0)
        {
            batch.Draw(Game1.staminaRect, new Rectangle(x+20,y+2,width-40,2), Rule);
            Color tone = attention ? Rust : Ink;
            batch.DrawString(font, note, new Vector2(x+20,y+12), tone);
            if (continuation != null) batch.DrawString(font, continuation, new Vector2(x+20,y+12+gap), tone);
        }
    }

    private void DrawCrewBar(SpriteBatch batch, bool chinese, int shown, bool attention, bool stacked, bool room, bool open)
    {
        // 先收短词，再收标题。两个按钮各自占一块，始终避开时钟、通知和工具栏。
        var font = Game1.smallFont;
        string title = chinese ? "队友" : "Crew";
        var size = font.MeasureString(title);
        int left = button.Y < 190 ? 646 : 16;
        int right = stacked ? button.X + button.Width : button.X - 6;
        int space = right - left;
        int head = (int)Math.Ceiling(size.X) + 38;
        int label = 0;
        for (int i = 0; i < rowCount; i++)
            if (rows[i].Visible) label = Math.Max(label, (int)Math.Ceiling(font.MeasureString(rows[i].Label).X) + 6);
        int margin = room ? 36 : 24;
        int stride = 26;
        if (margin + head + shown*(stride+label) > space)
        {
            if (margin + shown*(stride+label) <= space) head = 0;
            else label = 0;
        }
        if (margin + head + shown*stride > space) head = 0;
        int width = margin + head + shown*(stride+label);
        if (width > space) return;
        int y = button.Y + (stacked ? button.Height + 6 : 0), h = button.Height, mid = y + h/2;
        int x = right - width;
        var bounds = new Rectangle(x,y,width,h);
        if (room) crewButton = bounds;
        bool hover = crewButton.Contains(Utility.ModifyCoordinatesForUIScale(Helper.Input.GetCursorPosition().ScreenPixels).ToPoint());
        DrawBox(batch, bounds, hover || open);
        int top = y+(int)(h-size.Y)/2;
        x += 12;
        if (head > 0)
        {
            CrewIcons.Draw(batch, "crew", x, mid-10, 2);
            batch.DrawString(font, title, new Vector2(x+26,top), Ink);
            x += head;
            batch.Draw(Game1.staminaRect, new Rectangle(x-6,mid-10,2,20), Rule);
        }
        for (int i = 0; i < rowCount; i++)
        {
            var row = rows[i];
            if (!row.Visible) continue;
            CrewIcons.Draw(batch, row.Kind, x+3, mid-10, 2);
            batch.Draw(Game1.staminaRect, new Rectangle(x+5,mid+11,16,2), row.Attention ? Rust : row.Badge);
            if (label > 0) batch.DrawString(font, row.Label, new Vector2(x+27,top), row.Tone);
            x += stride + label;
        }
        if (room)
            for (int i = 0; i < 3; ++i)
                batch.Draw(Game1.staminaRect, new Rectangle(right-24+i*2,mid+(open ? 2-i*3 : i*3-4),12-i*4,3),
                    attention ? Rust : Ink);
    }
}
