using System;
using System.Collections.Generic;
using Microsoft.Xna.Framework;
using Microsoft.Xna.Framework.Graphics;
using StardewValley;

namespace StardewTrio.HostView;

internal static class CrewIcons
{
    private readonly record struct Run(int X, int Y, int Width, int Height, Color Ink);

    // 木框上的深棕轮廓。点号留空，露出原本的面板底色。
    private static Color Ink(char key) => key switch
    {
        '#' => new Color(77, 43, 32),
        'D' => new Color(46, 103, 125),
        'B' => new Color(86, 168, 199),
        'C' => new Color(121, 214, 220),
        'W' => new Color(255, 247, 218),
        'F' => new Color(194, 239, 244),
        'G' => new Color(48, 104, 64),
        'L' => new Color(100, 173, 70),
        'Y' => new Color(188, 236, 101),
        'R' => new Color(163, 54, 39),
        'T' => new Color(233, 88, 56),
        'O' => new Color(237, 138, 54),
        'A' => new Color(255, 203, 96),
        'H' => new Color(158, 82, 42),
        _ => throw new ArgumentOutOfRangeException(nameof(key))
    };

    // 每幅只在载入时扫描一次。横向合并同色像素，上一行同位置等宽的色条可直接加高。
    private static Run[] Sprite(params string[] rows)
    {
        if (rows.Length != 10) throw new ArgumentException(nameof(rows));
        var runs = new List<Run>();
        Span<int> last = stackalloc int[10];
        last.Fill(-1);
        for (int y = 0; y < rows.Length; y++)
        {
            string row = rows[y];
            if (row.Length != 10) throw new ArgumentException(nameof(rows));
            for (int x = 0; x < row.Length;)
            {
                int start = x;
                char pixel = row[x++];
                while (x < row.Length && row[x] == pixel) x++;
                if (pixel == '.') continue;
                int width = x - start;
                var ink = Ink(pixel);
                int i = last[start];
                if (i >= 0)
                {
                    var above = runs[i];
                    if (above.Y + above.Height == y && above.Width == width && above.Ink == ink)
                    {
                        runs[i] = above with { Height = above.Height + 1 };
                        continue;
                    }
                }
                last[start] = runs.Count;
                runs.Add(new Run(start, y, width, 1, ink));
            }
        }
        return runs.ToArray();
    }

    private static readonly Dictionary<string, Run[]> Sprites = new(StringComparer.Ordinal)
    {
        ["book"] = Sprite(
            ".########.",
            "#OHGGGGG#.",
            "#AHGGWWG#.",
            "#AHGWWWG#.",
            "#OHGGWGG#.",
            "#OHGGGGG#.",
            "#O#######.",
            "#HWWWTWW#.",
            ".####T###.",
            ".....R...."),

        ["crew"] = Sprite(
            "......####",
            ".....#YLL#",
            "....#YLLG#",
            "#####LLG#.",
            "#YLL#GG#..",
            ".#LLG##...",
            "..###G#...",
            "....#G#...",
            "...#HOH#..",
            "..#######."),

        ["idle"] = Sprite(
            "....##....",
            "...#WW#...",
            ".##WWWW##.",
            "#WW#AA#WW#",
            "#WW#AO#WW#",
            ".##WWWW##.",
            "...#WW#...",
            "..###G###.",
            "..#LL#GL#.",
            "...#####.."),

        ["work"] = Sprite(
            ".....##...",
            "....#FC#..",
            "...#FBC##.",
            "...#DBBFC#",
            "...#H#BDD#",
            "..#OA###D#",
            ".#OA#...#.",
            "#OA#......",
            "#H#.......",
            ".#........"),

        ["water"] = Sprite(
            ".....###..",
            "....#FBD#.",
            "....#C.D#.",
            "##..#####.",
            "#C#.#WCCB#",
            ".#C#CCCCB#",
            "D.#BCCCBB#",
            "CB.#BBBBD#",
            "D..#DDDD#.",
            "....####.."),

        ["harvest"] = Sprite(
            "......###.",
            "..##.#YL#.",
            "..#L##LG##",
            "...#GL#LL#",
            "..##O##G#.",
            ".#AOOO##..",
            ".#AHT#....",
            "#AOO#.....",
            "#OH#......",
            "###......."),

        ["sow"] = Sprite(
            ".########.",
            ".#WAAAAO#.",
            ".#HOHHHH#.",
            ".#WWWWLW#.",
            ".#WG#LGW#.",
            ".#WLGGWW#.",
            ".#WWGWWW#.",
            ".#OOHHHH#.",
            ".#AAAAOO#.",
            ".########."),

        ["fish"] = Sprite(
            "..........",
            "....##....",
            "...#BC#...",
            "#..#####..",
            "##FCCCCCB#",
            "#BCCCCF#C#",
            "##DDFFFW#.",
            "#..##DD#..",
            ".....##...",
            ".........."),

        ["walk"] = Sprite(
            ".#####....",
            ".#AAAO#...",
            ".#OHOO#...",
            ".#OHHO#...",
            ".#OHOH##..",
            ".#HOOOAO#.",
            ".#HHHOOOH#",
            ".#########",
            ".#HH##HH#.",
            ".###.###.."),

        ["follow"] = Sprite(
            "....##....",
            "....#Y#...",
            "....#YL#..",
            ".####YLL#.",
            "#WYYLLLLG#",
            "#LGGGLLG#.",
            ".####GL#..",
            "....#G#...",
            "....##....",
            ".........."),

        ["return"] = Sprite(
            "....##.##.",
            "...#AO#H#.",
            "..#OTTT##.",
            ".#OTTTTR#.",
            "#OTRRRRRR#",
            "##AAAAAA##",
            ".#WC##HH#.",
            ".#FF#AOH#.",
            ".#AO#HOH#.",
            ".########."),

        ["help"] = Sprite(
            "..........",
            ".###..###.",
            "#WTT##OTT#",
            "#WOTTTTTR#",
            "#TTTTTTRR#",
            ".#TTTTRR#.",
            "..#TTRR#..",
            "...#RR#...",
            "....##....",
            ".........."),

        ["done"] = Sprite(
            "........#.",
            ".......#Y#",
            "......#YL#",
            ".....#YL#.",
            ".##.#YL#..",
            "#YY#YL#...",
            "#GLYL#....",
            ".#GL#.....",
            "..##......",
            ".........."),

        ["blocked"] = Sprite(
            "....##....",
            "...#OO#...",
            "...#TT#...",
            "..#TWWT#..",
            "..#TWWT#..",
            ".#OTWWTR#.",
            ".#TTTTTR#.",
            "#OTTWWTRR#",
            "#TRRRRRRR#",
            "##########"),

        ["empty"] = Sprite(
            "....##....",
            "...#FC#...",
            "...#CB#.##",
            "..#WCC##T#",
            ".#WFCC#TR#",
            ".#FCC#TR##",
            ".#CB#TR#D#",
            ".#B#TR#D#.",
            ".##TR###..",
            ".#TR#....."),

        ["tired"] = Sprite(
            "...####...",
            "..#AW#....",
            ".#AW#..#..",
            ".#AA#.#C#.",
            ".#AA#..#..",
            ".#AO#.....",
            ".#AAO###..",
            "..#AAOOO#.",
            "...#OOO#..",
            "....###..."),

        ["full"] = Sprite(
            "...####...",
            "..#A##O#..",
            ".########.",
            "#OTTTRRRO#",
            "#RRR##RRR#",
            "##HHAAHH##",
            "#OHH##HHO#",
            "#OHAAAAHO#",
            "##HOHHHH##",
            ".########."),

        ["wait"] = Sprite(
            "...####...",
            "..#AAAA#..",
            ".#OWWWWO#.",
            "#AWW#WWWA#",
            "#AWW#WWWA#",
            "#OWW###WO#",
            "#OWWWWWWO#",
            ".#OWWWWO#.",
            "..#OOOO#..",
            "...####..."),
    };

    public static void Draw(SpriteBatch batch, string kind, int x, int y, int scale)
    {
        if (kind == null || scale <= 0 || !Sprites.TryGetValue(kind, out var icon)) return;
        foreach (var run in icon)
            batch.Draw(Game1.staminaRect,
                new Rectangle(x + run.X * scale, y + run.Y * scale, run.Width * scale, run.Height * scale),
                run.Ink);
    }
}
