using System;
using System.Collections.Generic;

namespace StardewBridge;

internal static class RouteSearch
{
    internal enum Cell { Open, Occupied, Blocked }
    internal enum Status { Arrived, Path, Wait, NoPath, Limit }
    private static readonly (int X, int Y)[] Directions = { (0,-1), (1,0), (0,1), (-1,0) };

    // 只读本次采样。预留格和临时占位均为 Occupied，起点由本席占用。
    internal static (Status State, IReadOnlyList<(int X,int Y)> Steps) Find(
        int width, int height, (int X,int Y) start, (int X,int Y) target, int reach,
        Func<int,int,Cell> read, int budget = 12000)
    {
        var empty = Array.Empty<(int,int)>();
        bool Inside((int X,int Y) p) => p.X >= 0 && p.Y >= 0 && p.X < width && p.Y < height;
        bool Goal((int X,int Y) p) =>
            Math.Abs((long)p.X-target.X) + Math.Abs((long)p.Y-target.Y) == reach;
        if (!Inside(start) || !Inside(target) || reach < 0) return (Status.NoPath,empty);
        if (Goal(start)) return (Status.Arrived,empty);

        var previous = new Dictionary<(int,int),(int,int)> { [start] = start };
        var open = new Queue<(int X,int Y)>();
        var occupied = new Queue<(int X,int Y)>();
        open.Enqueue(start);
        bool limited = false;
        // 先找不经过其他人的最短路。只有全部绕路失败才检查让行是否有用。
        while (open.Count > 0 || occupied.Count > 0)
        {
            bool waiting = open.Count == 0;
            if (waiting && limited) return (Status.Limit,empty);
            var here = (waiting ? occupied : open).Dequeue();
            if (Goal(here))
            {
                if (waiting) return (Status.Wait,empty);
                var steps = new List<(int,int)>();
                for (var p=here; p!=start; p=previous[p]) steps.Add(p);
                steps.Reverse();
                return (Status.Path,steps);
            }
            foreach (var d in Directions)
            {
                var next = (X:here.X+d.X, Y:here.Y+d.Y);
                if (!Inside(next) || previous.ContainsKey(next)) continue;
                if (budget <= 0) { limited = true; continue; }
                budget--;
                previous.Add(next,here);
                var cell = read(next.X,next.Y);
                if (cell == Cell.Open && !waiting) open.Enqueue(next);
                else if (cell == Cell.Occupied || cell == Cell.Open) occupied.Enqueue(next);
            }
        }
        return (limited ? Status.Limit : Status.NoPath,empty);
    }
}
