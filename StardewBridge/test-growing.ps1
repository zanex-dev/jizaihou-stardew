param([string]$Game = "${env:ProgramFiles(x86)}\Steam\steamapps\common\Stardew Valley")
$ErrorActionPreference = 'Stop'
# 快照与作业共用同一份地图、工具与背包。只模拟游戏帧，真实程序集另作编译核验。
$world = & (Join-Path $PSScriptRoot 'test-routine.ps1') -Game $Game -FixtureOnly
$cases = @'
using System;
using System.Text.Json;
using Microsoft.Xna.Framework;
using StardewValley;
using StardewValley.TerrainFeatures;
using StardewValley.Tools;
namespace StardewModdingAPI {
    static class Context { public static int ScreenId=1; public static bool IsWorldReady=true,IsPlayerFree=true; }
}
namespace StardewValley.TerrainFeatures {
    public partial class HoeDirt {
        public bool Forbidden;
        public bool canPlantThisSeedHere(string id,bool fertilizer)=>!Forbidden && !fertilizer && crop==null;
    }
}
namespace StardewValley {
    public class Counter { public int Value; public uint DirtHoed; public int TotalDays=7; }
    public static partial class Game1 {
        public static Farmer player;
        public static Farm currentLocation=>Farm;
        public static Counter Date=new(),stats=new();
        public static int timeOfDay=900;
    }
    public partial class Farmer {
        public int CurrentToolIndex,Calls;
        public Tool CurrentTool=>Items[CurrentToolIndex] as Tool;
        public Object ActiveObject=>Items[CurrentToolIndex] as Object;
        public Counter toolPower=new();
        public float Stamina=30;
        public bool CanMove=true,UsingTool;
        public bool isMoving()=>false;
        public object toolOverrideFunction;
        public Vector2 lastClick;
        public Vector2 GetToolLocation()=>Utility.Effect=="bad_aim" ? Vector2.Zero : lastClick;
        public void faceDirection(int dir) {}
        public static void useTool(Farmer p){
            p.Calls++;
            var aim=p.GetToolLocation();
            var tile=new Vector2((int)aim.X/64,(int)aim.Y/64);
            if(tile!=new Vector2(3,7) || p.toolPower.Value!=0) throw new Exception("wrong tool target");
            p.CurrentTool.User=Utility.Effect=="other_user" ? new Farmer() : p;
            if(p.CurrentTool is WateringCan can){
                can.WaterLeft=Utility.Effect=="partial" ? 1 : can.waterCanMax;
                if(Utility.Effect=="replace") p.Items[p.CurrentToolIndex]=new WateringCan("金壶",40);
            } else {
                if(Utility.Effect!="no_stat") Game1.stats.DirtHoed++;
                if(Utility.Effect!="no_soil") Game1.Farm.terrainFeatures[tile]=new HoeDirt{crop=null};
            }
        }
    }
    public static class Utility {
        public static string Effect;
        public static bool tryToPlaceItem(Farm farm,Object seed,int x,int y){
            var p=Game1.player;
            p.Calls++;
            if(seed!=p.ActiveObject || x/64!=3 || y/64!=7) throw new Exception("wrong slot or tile");
            if(Effect!="no_crop"){
                var crop=((HoeDirt)farm.terrainFeatures[new(3,7)]).crop=new();
                crop.netSeedIndex.Value=Effect=="wrong_crop" ? "999" : seed.ItemId;
                crop.indexOfHarvest.Value=Game1.cropData[seed.ItemId].HarvestItemId;
            }
            if(Effect=="other_stack") p.Items[0].Stack--;
            else if(Effect!="no_cost" && --seed.Stack==0) p.Items[p.CurrentToolIndex]=null;
            if(Effect=="extra_cost") p.Items[0].Stack--;
            return true;
        }
    }
}
namespace StardewBridge {
    class SeatBinding { public int Screen=1; public bool Owns(int screen,long id)=>screen==Screen && id==-99; }
    class JobRequest {
        public string op,seat="p2";
        public int day=7;
        public (string owner,string map,int[] tile) args=("p2","Farm",new[]{3,7});
    }
    class JobLedger { public bool Active=true; public bool Owns(JobRequest cmd)=>Active; }
    class SeatWalk {
        public SeatWalk(SeatBinding b,JobLedger l,JobRequest c,long s,long d,int reach,Func<int,int,bool> r){
            if(reach!=1) throw new Exception("stand on adjacent tile");
        }
        public string Tick(long sample,long now)=>"completed";
        public string Reason=>"arrived";
        public (int X,int Y)? NextTile=>null;
        public void ReleaseFrame() {}
        public void Stop() {}
    }
    static class Booths { public static bool CanMoveInput()=>true; }
    public static class GrowingChecks {
        public static int Run(){
            int checks=0;
            Farmer p=null; Farm farm=null; HoeDirt soil=null; Growing work=null; JobLedger ledger=null;
            var tile=new Vector2(3,7);
            void Check(bool ok,string name){
                if(!ok) throw new Exception(name+" ("+work.Status+", "+work.Reason+")");
                checks++;
            }
            JsonElement Facts()=>JsonSerializer.SerializeToElement(work.Evidence);
            StardewValley.Object Seed(string id="472",int count=4)=>new(){Name="种子",ItemId=id,Stack=count};
            Game1.objectData["24"]=Game1.objectData["190"]=new(){Price=50};
            Game1.objectData["472"]=Game1.objectData["474"]=new(){Name="种子",Price=10};
            Game1.cropData["472"]=new(){Seasons=new(){Season.Spring},DaysInPhase=new(){2,2},HarvestItemId="24"};
            Game1.cropData["474"]=new(){Seasons=new(){Season.Spring},DaysInPhase=new(){12},HarvestItemId="190"};
            GiantCrop.Giant="(O)190"; GiantCrop.Name="Cauliflower";
            void Start(string op="sow", Item selected=null,int[] plot=null,string stamp=null){
                Game1.season=Season.Spring; Game1.dayOfMonth=7; Utility.Effect="";
                farm=Game1.Farm=new();
                p=Game1.player=new(){TilePoint=new(2,7),UniqueMultiplayerID=-99,currentLocation=farm};
                p.Items.Add(Seed());
                selected??=op switch { "sow"=>Seed(), "till"=>new Hoe{Name="铱锄头"}, _=>new WateringCan("金壶",0) };
                p.Items.Add(selected);
                if(op=="sow") farm.terrainFeatures[tile]=soil=new(){crop=null};
                if(op=="till") { farm.Map.Tiles[3,7]=new();farm.Map.Tiles[3,7].Properties["Diggable"]="T"; }
                if(op=="refill") { farm.Sources.Add(tile);farm.Obstacles[tile]=CollisionMask.Buildings; }
                var job=new JobRequest{op=op};
                work=new Growing(new(),ledger=new(),job,1,5000,plot??new[]{3,7,4,7},1,stamp??selected.Stamp,selected.ItemId);
            }
            void Act(){ work.Tick(2,20);work.ReleaseFrame();work.Tick(3,30); }
            void Blocked(string name){ Act();Check(work.Status=="blocked" && p.Calls==0,name); }
            Start(); Act();work.Tick(4,40);
            Check(work.Outcome=="done" && p.Calls==1 && p.Items[0].Stack==4 && p.Items[1].Stack==3 &&
                Facts().GetProperty("itemDelta").GetInt32()==-1 && Facts().GetProperty("cropAfter").GetString()=="472" &&
                Facts().GetProperty("stamp").GetString()==p.Items[1].Stamp &&
                Facts().GetProperty("afterSample").GetInt64()>Facts().GetProperty("beforeSample").GetInt64(),"second stack only");
            Start(selected:Seed(count:1));Act();Check(work.Outcome=="done" && p.Items[1]==null,"last seed");
            foreach(string effect in new[]{"no_cost","no_crop","wrong_crop","other_stack","extra_cost"}){
                Start();Utility.Effect=effect;Act();work.Tick(4,40);
                Check(work.Outcome=="unknown" && work.Status=="unknown" && p.Calls==1,"no blind retry "+effect);
            }
            Start();work.Tick(2,20);p.Items[1]=Seed();Blocked("same-id replacement");
            Start(stamp:"stale");Blocked("old snapshot stamp");
            Start();work.Tick(2,20);((StardewValley.Object)p.Items[1]).questItem.Value=true;Blocked("quest seed");
            Start();((StardewValley.Object)p.Items[1]).Quality=2;Blocked("quality seed");
            Start();farm.Denied.Add(tile);Blocked("location");
            Start();soil.Forbidden=true;Blocked("soil refused");
            Start();Game1.season=Season.Winter;Blocked("winter");
            Start();Game1.dayOfMonth=25;Blocked("too late");
            Start(selected:Seed("474"));work.Tick(2,20);
            farm.terrainFeatures[new(20,20)]=new HoeDirt{crop=new(){dead=new(){Value=true},indexOfHarvest=new(){Value="190"}}};
            Blocked("giant risk even outside plot");
            Start();work.Tick(2,20);soil.crop=new();Act();Check(work.Outcome=="skipped" && p.Calls==0,"already planted");
            Start();work.Tick(2,20);farm.terrainFeatures[tile]=new HoeDirt{crop=null};Blocked("replacement soil");
            Start("till",plot:new[]{5,7,6,7});Blocked("outside plot");
            Start("till");farm.Map.Tiles[3,7]=null;Blocked("not diggable");
            Start("till");farm.terrainFeatures[tile]="grass";Blocked("no grass removal");
            Start("till");work.Tick(2,20);farm.Objects[tile]=new(){Name="Artifact Spot"};Blocked("no digging objects");
            Start("till");p.toolPower.Value=1;Blocked("charged tool");
            Start("till");p.toolOverrideFunction=new object();Blocked("external tool override");
            Start("till");Utility.Effect="bad_aim";Blocked("different target");
            Start("till");p.Stamina=3;Blocked("low stamina");
            Start("till");p.Items[0]=new Hoe{Name="Hoe"};Blocked("preview slot changed during approach");
            Start("till");p.Items[0]=new Tool{Name="Hoe"};p.Items.Add(new Hoe{Name="Hoe"});
            var preview=JsonSerializer.SerializeToElement(FarmRoutine.Worker(p));Act();
            Check(work.Outcome=="done" && preview.GetProperty("hoeSlot").GetInt32()==p.CurrentToolIndex &&
                preview.GetProperty("hoeStamp").GetString()==Facts().GetProperty("stamp").GetString(),"preview hoe is used");
            Start("till");Act();work.ReleaseFrame();work.Tick(4,40);
            Check(work.Outcome=="done" && p.Calls==1 && p.CurrentToolIndex==1 &&
                  Facts().GetProperty("hoedDelta").GetInt32()==1,"single hoe swing");
            foreach(string effect in new[]{"no_stat","no_soil","other_user"}){
                Start("till");Utility.Effect=effect;Act();work.Tick(4,40);
                Check(work.Status=="unknown" && p.Calls==1,"unconfirmed till "+effect);
            }
            Start("till");farm.terrainFeatures[tile]=new HoeDirt{crop=null};Act();
            Check(work.Outcome=="skipped" && p.Calls==0,"already tilled");
            Start("refill");farm.Sources.Clear();farm.WaterTiles.Add(tile);Blocked("unusable water");
            Start("refill");farm.Obstacles[tile]=CollisionMask.Characters;Blocked("occupied well");
            Start("refill");p.Items[0]=new Tool{Name="Watering Can"};p.Items.Add(new WateringCan("Watering Can",0));
            preview=JsonSerializer.SerializeToElement(FarmRoutine.Worker(p));Act();
            Check(work.Outcome=="done" && preview.GetProperty("canSlot").GetInt32()==p.CurrentToolIndex &&
                preview.GetProperty("canStamp").GetString()==Facts().GetProperty("stamp").GetString() &&
                ((WateringCan)p.Items[2]).WaterLeft==0,"preview can is used");
            Start("refill",new WateringCan("无限",0){IsBottomless=true});Act();
            Check(work.Outcome=="skipped" && p.Calls==0 && Facts().GetProperty("bottomless").GetBoolean(),"bottomless");
            Start("refill",new WateringCan("满",40));Act();Check(work.Outcome=="skipped" && p.Calls==0,"full can");
            Start("refill",plot:new[]{8,8,9,9});Act();work.ReleaseFrame();
            Check(work.Outcome=="done" && p.Calls==1 && Facts().GetProperty("waterAfter").GetInt32()==40,"well outside field");
            Start("refill");work.Tick(2,20);((WateringCan)p.Items[1]).WaterLeft=40;work.Tick(3,30);
            Check(work.Outcome=="skipped" && p.Calls==0,"changed between frames");
            foreach(string effect in new[]{"replace","partial","other_user"}){
                Start("refill");Utility.Effect=effect;Act();work.Tick(4,40);
                Check(work.Status=="unknown" && p.Calls==1,"unconfirmed refill "+effect);
            }
            Start();work.Tick(2,20);ledger.Active=false;work.Tick(3,30);
            Check(work.Status=="cancelled" && p.Calls==0,"revoked");
            Start("till");work.Tick(2,20);work.Stop();work.Tick(3,30);
            Check(work.Status=="cancelled" && p.Calls==0,"stop before tool use");
            Start("till");Act();work.Stop();work.Tick(4,40);Check(work.Outcome=="done" && p.Calls==1,"stop after tool use");
            return checks;
        }
    }
}
'@
$files = 'IJobAction.cs','FarmRoutine.cs','Growing.cs'
$refs = 'System.Private.CoreLib','mscorlib','netstandard','System.Runtime','System.Collections','System.ObjectModel','System.Text.Json','System.Memory','MonoGame.Framework'
function Test-GrowingCompilation([string[]]$Fixtures,[IO.Stream]$Stream) {
    $references = foreach ($name in $refs) {
        [Microsoft.CodeAnalysis.MetadataReference]::CreateFromFile((Join-Path $Game "$name.dll"))
    }
    $trees = foreach ($file in $files) {
        $path = Join-Path $PSScriptRoot $file
        [Microsoft.CodeAnalysis.CSharp.CSharpSyntaxTree]::ParseText([IO.File]::ReadAllText($path),[Microsoft.CodeAnalysis.CSharp.CSharpParseOptions]::Default,$path)
    }
    foreach ($source in $Fixtures) { $trees += [Microsoft.CodeAnalysis.CSharp.CSharpSyntaxTree]::ParseText($source) }
    $opts = [Microsoft.CodeAnalysis.CSharp.CSharpCompilationOptions]::new([Microsoft.CodeAnalysis.OutputKind]::DynamicallyLinkedLibrary)
    $build = [Microsoft.CodeAnalysis.CSharp.CSharpCompilation]::Create('GrowingChecks',
        [Microsoft.CodeAnalysis.SyntaxTree[]]$trees,[Microsoft.CodeAnalysis.MetadataReference[]]$references,$opts)
    $result = $build.Emit($Stream)
    if (!$result.Success) { throw (($result.Diagnostics | Where-Object Severity -eq 'Error') -join [Environment]::NewLine) }
}
$buffer = [IO.MemoryStream]::new()
Test-GrowingCompilation @($world,$cases) $buffer
[void][Reflection.Assembly]::LoadFrom((Join-Path $Game 'MonoGame.Framework.dll'))
$type = [Reflection.Assembly]::Load($buffer.ToArray()).GetType('StardewBridge.GrowingChecks')
Write-Output "$($type::Run()) growing checks passed in simulated frames."
$files += 'SeatBinding.cs','SeatWalk.cs','RouteSearch.cs','JobLedger.cs','Budget.cs','Seats.cs','CommunityNeeds.cs','Depot.cs'
$refs += 'System.Xml.ReaderWriter','System.Private.Xml','xTile','Stardew Valley','StardewValley.GameData','StardewModdingAPI','smapi-internal\SMAPI.Toolkit.CoreInterfaces'
$inputSignatures = @'
namespace StardewBridge;
static class Booths {
    public static bool CanMoveInput(bool allowFade=false) => throw new System.NotSupportedException();
    public static bool HoldMove(int direction) => throw new System.NotSupportedException();
    public static void ReleaseFrame() => throw new System.NotSupportedException();
}
'@
Test-GrowingCompilation $inputSignatures ([IO.Stream]::Null)
Write-Output 'Growing and SeatWalk compiled against game and SMAPI assemblies.'
