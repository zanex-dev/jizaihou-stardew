$ErrorActionPreference='Stop'
$fixture=@'
using System;
using System.Collections.Generic;
namespace Microsoft.Xna.Framework { public record struct Vector2(int x,int y); }
namespace StardewValley {
    using Microsoft.Xna.Framework;
    public class Farm {
        public Farm Map=>this;
        public Farm GetLayer(string name)=>this;
        public int LayerWidth=40,LayerHeight=20;
        public Dictionary<Vector2,object> Objects=new(),terrainFeatures=new();
        public HashSet<Vector2> Walls=new();
        public HashSet<Vector2> Water=new(),Ponds=new(),Closed=new();
        public bool Allowed=true;
        public int WaterChecks;
        public bool canFishHere()=>Allowed;
        public bool isTileOnMap(int x,int y)=>x>=0 && x<LayerWidth && y>=0 && y<LayerHeight;
        public bool isWaterTile(int x,int y){
            if (!isTileOnMap(x,y)) throw new Exception("water outside map");
            WaterChecks++;
            return Water.Contains(new(x,y));
        }
        public bool isTileFishable(int x,int y)=>Water.Contains(new(x,y)) && !Closed.Contains(new(x,y));
        public bool isTileBuildingFishable(int x,int y)=>Ponds.Contains(new(x,y));
    }
    static class Game1 {
        public static bool isGreenRain,isLightning,isSnowing,isRaining;
        public static Farm farm=new();
        public static Farm getFarm()=>farm;
        public static Game1Date Date=new();
        public class Game1Date { public int TotalDays=4; }
    }
}
namespace StardewBridge {
    using StardewValley;
    static class SeatWalk {
        public static int Reads;
        public static bool Blocked(Farm f,int x,int y){
            Reads++;
            return f.Walls.Contains(new(x,y)) || f.Objects.ContainsKey(new(x,y)) ||
                f.terrainFeatures.ContainsKey(new(x,y));
        }
    }
    public static class Checks {
        class Tree {}
        public static void Run(){
            var paths=new FarmPaths();
            var farm=Game1.farm;
            farm.Walls.Add(new(0,1));
            farm.terrainFeatures[new(15,18)]=new Tree();
            farm.Objects[new(27,14)]=new object();
            paths.Tick(1000);
            if(SeatWalk.Reads<=0 || SeatWalk.Reads>192 || paths.Latest!=null) throw new Exception("partial map published");
            for(int i=1;i<=50 && paths.Latest==null;i++) paths.Tick(1000+i*16);
            var first=paths.Latest;
            if(first?.shores.Length!=0 || farm.WaterChecks!=0) throw new Exception("dry day water scan");
            if(first==null || first.cells.Length!=800 || first.cells[40]!='#' ||
                first.cells[15+18*40]!='T' || first.cells[27+14*40]!='O' || first.cells[12]!='.' ||
                first.day!=4 || first.width!=40 || first.height!=20 || first.started!=1000 ||
                first.updated<=1000 || farm.terrainFeatures.Count!=1) throw new Exception("map facts");
            farm.terrainFeatures.Clear();
            for(int i=0;i<60 && paths.Latest==first;i++) paths.Tick(2200+i*16);
            if(paths.Latest.cells[15+18*40]!='.' || first.cells[15+18*40]!='T') throw new Exception("snapshot mutated");
            paths.Tick(4000);
            Game1.Date.TotalDays++;
            paths.Tick(4016);
            if(paths.Latest!=null) throw new Exception("day carried a partial survey");
            for(int i=0;i<50 && paths.Latest==null;i++) paths.Tick(4032+i*16);
            if(paths.Latest?.day!=5 || paths.Latest.started!=4016) throw new Exception("new day");
            farm.Water.UnionWith(new Vector2[]{new(1,0),new(10,10),new(20,10),new(35,8)});
            farm.Closed.Add(new(35,8));
            farm.Ponds.Add(new(15,10));
            farm.Ponds.Add(new(20,16));
            farm.Walls.Add(new(10,9));
            farm.Objects[new(11,10)]=new object();
            Game1.isRaining=true;
            int now=5200;
            FarmPaths.Survey Survey(){
                var last=paths.Latest;
                for(int i=0;i<100;i++){
                    int reads=SeatWalk.Reads;
                    paths.Tick(now);
                    now+=16;
                    if(SeatWalk.Reads-reads>192) throw new Exception("rain exceeded tile budget");
                    if(paths.Latest!=null && paths.Latest!=last) return paths.Latest;
                }
                throw new Exception("survey did not finish");
            }
            var wet=Survey();
            bool Shore(int x,int y)=>Array.Exists(wet.shores,p=>p.Length==2 && p[0]==x && p[1]==y);
            if (!Shore(0,0) || !Shore(1,1) || !Shore(10,11) || !Shore(20,9) ||
                Shore(9,10) || Shore(10,9) || Shore(11,10) || Shore(8,10) || Shore(1,0) || Shore(34,8))
                throw new Exception("wrong shore, crop, adjacent water or pond range");
            Game1.isGreenRain=true;
            if(Survey().shores.Length!=0 || !Shore(0,0)) throw new Exception("green rain or mutated snapshot");
            Game1.isGreenRain=false;
            Game1.isSnowing=true;
            if(Survey().shores.Length!=0) throw new Exception("snow");
            Game1.isSnowing=false;
            Game1.isGreenRain=Game1.isRaining=false;
            Game1.isLightning=true;
            if(Survey().shores.Length==0) throw new Exception("thunderstorm");
            farm.Allowed=false;
            if(Survey().shores.Length!=0) throw new Exception("fishing forbidden");
            farm.Allowed=true;
            for(int y=0;y<farm.LayerHeight;y+=2)
                for(int x=0;x<farm.LayerWidth;x+=2) farm.Water.Add(new(x,y));
            if(Survey().shores.Length!=128) throw new Exception("unbounded shore list");
            Game1.farm=new Farm();
            paths.Tick(now);
            if(paths.Latest!=null) throw new Exception("different farm");
            Game1.farm.LayerWidth=0;
            paths.Tick(now+300);
            if(paths.Latest!=null) throw new Exception("invalid map");
        }
    }
}
'@
$src=[IO.File]::ReadAllText("$PSScriptRoot/FarmPaths.cs")
$src=$src.Replace("namespace StardewBridge;","namespace StardewBridge {")+"}"
Add-Type -TypeDefinition ($src+$fixture.Replace('using System;','').Replace('using System.Collections.Generic;',''))
[StardewBridge.Checks]::Run()
'Farm collision survey passed.'
