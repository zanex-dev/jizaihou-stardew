param([string]$Game = "${env:ProgramFiles(x86)}\Steam\steamapps\common\Stardew Valley")
$ErrorActionPreference='Stop'
$native=@'
namespace StardewBridge {
    using StardewValley;
    using StardewModdingAPI;
    public static partial class FestivalChecks {
        public static int Native() {
            var map=Game1.currentLocation=new GameLocation();
            var a=Game1.player=new Farmer{Name="A",UniqueMultiplayerID=1,TilePoint=new(10,10),StandingPixel=new(672,672)};
            map.farmers.Add(a);
            var e=Game1.CurrentEvent=new Event{id="spring13",playerControlSequenceID="eggFestival",
                Actor=new NPC{Name="Lewis",TilePoint=new(9,10)}};
            Context.IsMainPlayer=false;
            Check(!Has("mayor"),"host only");
            Context.IsMainPlayer=true;
            Act("mayor");
            Check(e.Opens==1 && f.Result.phase=="submitted","only talk");
            Act("leave");
            Check(f.Result.phase=="submitted" && e.Leaves==1,"waiting for others");
            e.playerControlSequenceID="eggHunt";
            Check(!Has("eggs") && !Has("mayor") && !Has("leave"),"countdown");
            e.festivalTimer=35000;
            e.festivalProps.AddRange(new Prop[]{new(11,10),new(10,9)});
            var one=Find("eggs"," 1 枚");
            Check(one.GetProperty("max").GetInt32()==1 && Find("eggs"," 12 枚").GetProperty("max").GetInt32()==12 && !Has("leave"),"limits");
            Game1.activeClickableMenu=Ask("out");
            f.Run("festival.eggs",one);
            Check(!f.Busy && f.Result.phase=="blocked","menu");
            Game1.activeClickableMenu=null;
            a.UniqueMultiplayerID++;
            f.Run("festival.eggs",one);
            Check(!f.Busy,"stale actor");
            a.UniqueMultiplayerID--;
            f.Run("festival.eggs",one);
            Check(f.Busy && f.Result.phase=="started","start without artificial score");
            f.Tick();f.Tick();
            Check(!f.Busy && f.Result.phase=="completed" && a.festivalScore==1 && f.Result.quantity==1 && e.festivalProps.Count==1,"exact cap");
            f.Run("festival.eggs",one);
            Check(!f.Busy,"stale score");
            e.AwardEgg=false;
            Act("eggs");f.Tick();f.Tick();
            Check(!f.Busy && a.festivalScore==1 && f.Result.phase=="unknown","no score, no retry");
            e.AwardEgg=true;
            Act("eggs");f.Stop();f.Tick();
            Check(!f.Busy && a.festivalScore==1,"takeover");
            Act("eggs");a.currentLocation=new GameLocation();f.Tick();
            Check(!f.Busy && a.festivalScore==1,"other map");
            a.currentLocation=map;
            Act("eggs");e.festivalTimer=0;f.Tick();
            Check(!f.Busy && a.festivalScore==1,"expired timer");
            Game1.CurrentEvent=null;
            var room=new GameLocation{NameOrUniqueName="SkullCave"};
            Visit(room,"DesertFestival");
            Check(!View().GetProperty("returned").GetBoolean(),"first visit");
            f.MockExit(a);
            Check(View().GetProperty("returned").GetBoolean(),"same player exit");
            a.UniqueMultiplayerID++;
            Check(!View().GetProperty("returned").GetBoolean(),"foreign exit");
            return checks;
        }
    }
    internal sealed partial class Festivals {
        public void MockExit(Farmer a){exitReport="unrelated localized text";exitFarmer=a.UniqueMultiplayerID;exitRun=new {op="guard"};}
    }
}
'@
& "$PSScriptRoot/test-festivals.ps1" -Game $Game -NativeCases $native
