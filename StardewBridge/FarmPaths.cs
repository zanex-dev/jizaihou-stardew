using System;
using System.Collections.Generic;
using System.Diagnostics;
using Microsoft.Xna.Framework;
using StardewValley;

namespace StardewBridge;

// 房主逐帧采集固定碰撞。只交付完整的一轮，控制器在游戏线程之外算各席的可达区域。
internal sealed class FarmPaths
{
    internal sealed record Survey(int day,int width,int height,long started,long updated,string cells,int[][] shores);
    internal Survey Latest { get; private set; }
    private Farm source;
    private int day, width, height, next;
    private long started;
    private char[] cells;
    private bool rain;
    private const int ShoreLimit=128;
    private readonly List<int[]> shores=new();

    private static bool Shore(Farm farm,int x,int y)
    {
        // 只找紧靠自然水面的空地。和 FreeActions.Fish 一样排除抛竿方向六格内的鱼塘。
        if (farm.isWaterTile(x,y)) return false;
        for (int d=0;d<4;d++)
        {
            int dx=d==1 ? 1 : d==3 ? -1 : 0, dy=d==2 ? 1 : d==0 ? -1 : 0;
            int i=x+dx,j=y+dy;
            if (!farm.isTileOnMap(i,j) || !farm.isWaterTile(i,j) || !farm.isTileFishable(i,j)) continue;
            var tile=new Vector2(x,y);
            if (farm.Objects.ContainsKey(tile) || farm.terrainFeatures.ContainsKey(tile)) return false;
            bool pond=false;
            for (int n=1;n<=6 && farm.isTileOnMap(i,j);n++,i+=dx,j+=dy)
                if (farm.isTileBuildingFishable(i,j)) { pond=true; break; }
            if (!pond) return true;
        }
        return false;
    }

    public void Tick(long now)
    {
        var farm=Game1.getFarm();
        var layer=farm?.Map?.GetLayer("Back");
        int today=Game1.Date.TotalDays;
        if (layer==null || layer.LayerWidth is <1 or >301 || layer.LayerHeight is <1 or >301)
        {
            source=null;
            Latest=null;
            return;
        }
        bool wet=!Game1.isGreenRain && !Game1.isSnowing && (Game1.isRaining || Game1.isLightning) && farm.canFishHere();
        if (source!=farm || day!=today || width!=layer.LayerWidth || height!=layer.LayerHeight || now<started || wet!=rain)
        {
            source=farm;
            rain=wet;
            day=today;
            width=layer.LayerWidth;
            height=layer.LayerHeight;
            next=0;
            cells=new char[width*height];
            Latest=null;
        }
        if (next==0)
        {
            if (Latest!=null && now-started<900) return;
            started=now;
            shores.Clear();
        }
        // 先到 192 格或约 1 ms 就让出本帧，任何游戏对象只在当前更新中读。
        long until=Stopwatch.GetTimestamp()+Stopwatch.Frequency/1000;
        int end=Math.Min(next+192,cells.Length);
        for (;next<end;next++)
        {
            int x=next%width, y=next/width;
            char kind='.';
            if (SeatWalk.Blocked(farm,x,y))
            {
                var tile=new Vector2(x,y);
                kind=farm.Objects.ContainsKey(tile) ? 'O' : '#';
                if (farm.terrainFeatures.TryGetValue(tile,out var feature) &&
                    feature?.GetType().Name is "Tree" or "FruitTree") kind='T';
            }
            else if (rain && shores.Count<ShoreLimit && Shore(farm,x,y)) shores.Add(new[]{x,y});
            cells[next]=kind;
            if ((next&15)==15 && Stopwatch.GetTimestamp()>=until) { next++; break; }
        }
        if (next!=cells.Length) return;
        Latest=new Survey(day,width,height,started,now,new string(cells),shores.ToArray());
        next=0;
    }
}
