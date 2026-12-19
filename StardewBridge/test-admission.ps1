param([string]$Game = "${env:ProgramFiles(x86)}\Steam\steamapps\common\Stardew Valley")
$ErrorActionPreference = 'Stop'
$refs = foreach ($name in 'System.Private.CoreLib','netstandard','mscorlib','System.Runtime','System.Collections',
    'System.Xml.ReaderWriter','System.Private.Xml','System.Text.Json','System.Memory','System.ObjectModel','System.ComponentModel',
    'MonoGame.Framework','Stardew Valley','StardewValley.GameData','xTile','StardewModdingAPI',
    'smapi-internal\SMAPI.Toolkit.CoreInterfaces') {
    [Microsoft.CodeAnalysis.MetadataReference]::CreateFromFile((Join-Path $Game "$name.dll"))
}
# 只构造本进程内的游戏菜单、网络字段和角色，不加载存档或进入游戏。
$fixture = @'
using System;
using System.Collections.Generic;
using System.Reflection;
using System.Runtime.CompilerServices;
using System.Text.Json;
using Microsoft.Xna.Framework;
using Microsoft.Xna.Framework.Input;
using StardewValley;
using StardewValley.Locations;
using StardewValley.Minigames;
using StardewValley.Menus;
using StardewValley.Network;

namespace StardewBridge;
internal static class Budget
{
    public static int Gold=500, Limit=1100;
    public static int ClubLimit() => Limit;
    public static string Blocked(int price) => price>Gold ? "超限" : null;
}

public static class AdmissionCases
{
    static readonly Casino casino = new();
    static int tests;
    static T Empty<T>() => (T)RuntimeHelpers.GetUninitializedObject(typeof(T));
    static void GameField(string name, object value) =>
        typeof(Game1).GetField(name, BindingFlags.NonPublic | BindingFlags.Static).SetValue(null, value);
    static void Seed(object obj,string name,object value=null)
    {
        var f = obj.GetType().GetField(name, BindingFlags.Public | BindingFlags.NonPublic | BindingFlags.Instance);
        f.SetValue(obj,value??Activator.CreateInstance(f.FieldType));
    }
    static void Check(bool ok, string title)
    {
        if (!ok) throw new Exception(title);
        tests++;
    }
    static JsonElement View() => JsonSerializer.SerializeToElement(Admission.Read(casino));
    static JsonElement Rows() => View().GetProperty("actions");
    static JsonElement VerifyEntry(string name,int price)
    {
        var rows=Rows();
        var row=rows[0];
        Check(rows.GetArrayLength()==1 && row.GetProperty("op").GetString()=="entry.play" &&
            row.GetProperty("confirm").GetBoolean(), "single confirmed entry");
        var args=row.GetProperty("args");
        Check(args.GetProperty("Name").GetString()==name && args.GetProperty("Price").GetInt32()==price, name+" exact quote");
        return args;
    }
    static DialogueBox Ask(string key, params string[] responses)
    {
        Game1.currentLocation.lastQuestionKey=key;
        var box=Empty<DialogueBox>();
        box.width=600;
        box.dialogues=new() {"Ready?"};
        box.characterIndexInDialogue=5;
        box.isQuestion=true;
        box.responses=Array.ConvertAll(responses, r=>new Response(r, r));
        box.responseCC=new();
        int y=48+StardewValley.BellsAndWhistles.SpriteText.getHeightOfString(box.dialogues[0],box.width-16);
        for(int i=0;i<responses.Length;i++)
        {
            int height=StardewValley.BellsAndWhistles.SpriteText.getHeightOfString(responses[i],box.width-16);
            box.responseCC.Add(new ClickableComponent(new Rectangle(0,y,box.width,height),responses[i]));
            y+=height+16;
        }
        GameField("_activeClickableMenu",box);
        return box;
    }

    // 不读贴图或本地化资源，返回占位文字给原版结算。
    private sealed class OfflineContent : LocalizedContentManager
    {
        private OfflineContent() : base(null,"") {}
        public override string LoadString(string key) => key;
        public override string LoadString(string key,object arg) => key;
        public override T Load<T>(string key) => key==@"Minigames\Darts" ? default : throw new Exception(key);
    }

    // 牌桌构造函数依赖显卡。只替换创建牌桌这一步，保留原版问答的选择和退场。
    private sealed class OfflineClub : Club
    {
        public CalicoJack table;
        public string expected;
        public override bool answerDialogueAction(string action, string[] args)
        {
            Check(action==expected,"native play response");
            GameField("_currentMinigame",table);
            return true;
        }
    }

    static void CardTable(bool high, bool win=true)
    {
        int price=high ? 1000 : 100;
        var jack=Empty<CalicoJack>();
        var club=Empty<OfflineClub>();
        club.table=jack;
        club.expected=high ? "CalicoJackHS_Play" : "CalicoJack_Play";
        Game1.game1.instanceGameLocation=club;
        var box=high ? Ask("CalicoJackHS","Play","Leave") : Ask("CalicoJack","Play","Leave","Rules");
        Game1.dialogueUp=true;
        Seed(jack,"currentBet",price);
        Seed(jack,"highStakes",high);
        Seed(jack,"dealerTurnTimer",-1);
        jack.playerCards=new(){new[]{5,CalicoJack.cardState_up},new[]{7,CalicoJack.cardState_up}};
        int x=0;
        foreach(string button in new[]{"hit","stand","playAgain","doubleOrNothing","quit"})
            Seed(jack,button,new ClickableComponent(new Rectangle(x+=80,0,64,64),button));
        JsonElement Now() => JsonSerializer.SerializeToElement(casino.Read());
        int before=casino.Remaining;
        int balance=Game1.player.clubCoins;
        var quote=VerifyEntry("21 点",price);
        Check(Admission.Run(casino,quote).Contains("已开局") && Admission.InExitDialogue(jack),"confirmed table");
        Check(Admission.Run(casino,quote).Contains("报价已变化"),"cannot enter twice");
        Check(Now().GetProperty("total").GetInt32()==12 && Now().GetProperty("actions").GetArrayLength()==2 &&
            casino.Remaining==before-price,"single charge for hand");
        var player=Game1.player;
        GameField("_player",Empty<Farmer>());
        Check(!Admission.InExitDialogue(jack),"different seat");
        GameField("_player",player);
        Game1.game1.instanceGameLocation=Empty<Club>();
        Check(!Admission.InExitDialogue(jack),"different location");
        Game1.game1.instanceGameLocation=club;
        var row=Now().GetProperty("actions")[1];
        Check(row.GetProperty("op").GetString()=="casino.stand" && row.GetProperty("confirm").GetBoolean() &&
            casino.Run("casino.stand",row.GetProperty("args")).Contains("已点击") && !jack.playButtonsActive() &&
            casino.Remaining==before-price, "native stand does not charge again");
        Check(Now().GetProperty("actions").GetArrayLength()==0,"dealer turn");
        Seed(jack,"dealerCards",new List<int[]> { new[]{9,CalicoJack.cardState_up},new[]{9,CalicoJack.cardState_up} });
        if(win) jack.dealerCards.Add(new[]{5,CalicoJack.cardState_up});
        jack.endGame();
        string delta=(win ? "+" : "-")+price;
        var result=Now();
        Check(Game1.player.clubCoins==balance+(win ? price : -price) && result.GetProperty("last").GetString().Contains(delta)
            && casino.Remaining==before-price,"native settlement, win does not replenish allowance");
        Check(result.GetProperty("actions").GetArrayLength()==(high ? 1 : 2),"no doubling, no unaffordable replay");
        var next=Empty<CalicoJack>();
        GameField("_currentMinigame",next);
        Check(!Admission.InExitDialogue(next),"new hand not authorized yet");
        Admission.Replay(jack);
        Check(Admission.InExitDialogue(next),"confirmed rematch retains native dialogue");
        box.SetChildMenu(Empty<DialogueBox>());
        Check(!Admission.InExitDialogue(next),"modal menu covers 21");
        GameField("_currentMinigame",null);
        GameField("_activeClickableMenu",null);
        Check(Now().GetProperty("last").GetString().Contains(delta),"settlement retained");
    }

    static void DartsEntry(DialogueBox box)
    {
        var quote=VerifyEntry("飞镖",0);
        var booth=new Booths();
        JsonElement Shots()=>JsonSerializer.SerializeToElement(booth.Read()).GetProperty("actions");
        GameField("_currentMinigame",new Darts(20));
        box.transitioning=true;
        Check(Shots().GetArrayLength()==0,"unbound question blocks input");
        GameField("_currentMinigame",null);
        box.transitioning=false;
        Game1.dialogueUp=true;
        Check(Admission.Run(casino,quote).Contains("飞镖") && Game1.currentMinigame is Darts { dartCount:20,points:301 },
            "native pirate dialogue starts darts");
        Check(Shots().GetArrayLength()>0,"accepted question frozen behind actual darts game");
        box.transitioningBigger=true;
        Check(Shots().GetArrayLength()==0,"not exiting");
        box.transitioningBigger=false;
        Game1.dialogueUp=true;
        Check(Shots().GetArrayLength()==0,"active dialogue");
        Game1.dialogueUp=false;
        var other=Ask("DartsGame","Yes","No");
        other.transitioning=true;
        Check(Shots().GetArrayLength()==0,"different question instance");
        GameField("_activeClickableMenu",box);
        var shot=Shots()[0];
        booth.Run(shot.GetProperty("op").GetString(),shot.GetProperty("args"));
        booth.Tick();
        Check(booth.Busy,"aiming with pending native outro");
        Booths.ReleaseFrame();
        GameField("_activeClickableMenu",other);
        booth.Tick();
        Check(!booth.Busy,"new menu cancels aiming");
        GameField("_activeClickableMenu",box);
        var controller=Game1.input.GetType().GetProperty("ControllerState");
        foreach (var state in new[]{
            new GamePadState(Vector2.UnitX, Vector2.Zero, 0, 0, default(Buttons)),
            new GamePadState(Vector2.Zero, Vector2.Zero, 0, 0, Buttons.DPadUp),
            new GamePadState(Vector2.Zero, Vector2.Zero, 0, 1, default(Buttons))})
        {
            booth.Run(shot.GetProperty("op").GetString(),shot.GetProperty("args"));
            Check(booth.Busy,"started before controller takeover");
            controller.SetValue(Game1.input,state);
            booth.Tick();
            Check(!booth.Busy && Game1.input.GetMouseState().LeftButton==ButtonState.Released, "controller takeover");
            controller.SetValue(Game1.input,default(GamePadState));
        }
        GameField("_currentMinigame",Empty<Darts>());
        Check(!Admission.InExitDialogue(Game1.currentMinigame),"different game instance");
        GameField("_currentMinigame",null);
    }

    static void AfterDarts()
    {
        GameField("_activeClickableMenu",null);
        // 原版 Game1._update 在小游戏返回 true 后只设置这两项。
        Game1.fadeIn=true;
        Game1.fadeToBlackAlpha=1f;
        Check(Game1.IsFading() && !Game1.globalFade && !Game1.fadeToBlack,"native post-game flags");
        var progress=View();
        Check(progress.ValueKind==JsonValueKind.Object && progress.GetProperty("dropped").GetInt32()==1,
            "team progress still visible on the seat which just finished darts");
        Check(!Booths.CanMoveInput(),"no general movement during the residual fade");
        var cave=Game1.currentLocation;
        Game1.game1.instanceGameLocation=Empty<Club>();
        Ask("CalicoJack","Play","Leave","Rules");
        Check(View().ValueKind==JsonValueKind.Null,"no fade exception at casino");
        Game1.game1.instanceGameLocation=cave;
        var box=Ask("DartsGame","Yes","No");
        var quote=VerifyEntry("飞镖",0);
        void Blocked(string reason)
        {
            GameField("_activeClickableMenu",null);
            Check(View().ValueKind==JsonValueKind.Null,reason+" hides progress");
            GameField("_activeClickableMenu",box);
            Check(View().ValueKind==JsonValueKind.Null && Admission.Run(casino,quote).Contains("报价已变化")
                && Game1.currentMinigame==null,reason+" blocks replay");
        }
        Game1.globalFade=true; Blocked("global fade"); Game1.globalFade=false;
        Game1.fadeToBlack=true; Blocked("fade to black");
        Game1.fadeIn=false; Blocked("start of fade to clear"); Game1.fadeIn=true;
        Game1.fadeToBlack=false;
        Game1.nonWarpFade=true; Blocked("non-warp fade"); Game1.nonWarpFade=false;
        Game1.eventUp=true; Blocked("event"); Game1.eventUp=false;
        Game1.fadeToBlackAlpha=0.9999f; Blocked("partial fade"); Game1.fadeToBlackAlpha=1f;
        GameField("_isWarping",true); Blocked("warp"); GameField("_isWarping",false);
        Game1.locationRequest=Empty<LocationRequest>(); Blocked("map request"); Game1.locationRequest=null;
        Game1.warpingForForcedRemoteEvent=true; Blocked("forced event"); Game1.warpingForForcedRemoteEvent=false;
        Check(Admission.Run(casino,quote).Contains("飞镖") && Game1.currentMinigame is Darts { dartCount:15,points:301 },
            "second round uses the native 15 dart game");
        var booth=new Booths();
        var shots=JsonSerializer.SerializeToElement(booth.Read()).GetProperty("actions");
        Check(shots.GetArrayLength()>0,"reopened darts offers a throw with the same native flags");
        var shot=shots[0];
        booth.Run(shot.GetProperty("op").GetString(),shot.GetProperty("args"));
        booth.Tick();
        Check(booth.Busy && Game1.input.GetMouseState().LeftButton==ButtonState.Pressed,"reopened darts can aim");
        Booths.ReleaseFrame();
        Game1.globalFade=true;
        booth.Tick();
        Check(!booth.Busy && Game1.input.GetMouseState().LeftButton==ButtonState.Released,"real fade cancels aiming");
        Game1.globalFade=false;
        Check(Game1.fadeIn && Game1.fadeToBlackAlpha==1f,"game fade flags unchanged");
        GameField("_currentMinigame",null);
        GameField("screenFade",Empty<StardewValley.BellsAndWhistles.ScreenFade>());
        Ask("DartsGame","Yes","No");
    }

    public static int Run(Type inputType)
    {
        Game1.game1=Empty<Game1>();
        GC.SuppressFinalize(Game1.game1);
        Game1.content=Empty<OfflineContent>();
        GC.SuppressFinalize(Game1.content);
        Game1.game1.localMultiplayerWindow=new Rectangle(0,0,640,640);
        Game1.game1.zoomModifier=1;
        Game1.sounds=new StardewValley.Audio.SoundsHelper();
        Game1.soundBank=new DummySoundBank();
        Seed(Game1.game1,"_instanceRequestedMusicTracks");
        GameField("screenFade", Empty<StardewValley.BellsAndWhistles.ScreenFade>());
        GameField("_player", Empty<Farmer>());
        Seed(Game1.player,"songsHeard",new HashSet<string>{"none"});
        Seed(Game1.player,"uniqueMultiplayerID");
        Seed(Game1.player,"temporaryItem");
        Game1.game1.instanceOptions=Empty<Options>();
        Seed(Game1.options,"baseZoomLevel",1f);
        Game1.options.useToolButton=Game1.options.actionButton=Array.Empty<InputButton>();
        Game1.input=(InputState)Activator.CreateInstance(inputType);
        Game1.game1.instanceGameLocation=Empty<Club>();
        Game1.player.clubCoins=2000;
        var box=Ask("CalicoJackHS","Play","Leave");
        var quote=VerifyEntry("21 点",1000);
        box.characterIndexInDialogue=1;
        box.selectedResponse=0;
        Check(View().ValueKind==JsonValueKind.Null, "an incomplete question must not offer a 1000 coin stake");
        Check(Admission.Run(casino,quote).Contains("报价已变化") && casino.Remaining==1100,
            "no authorization spent just revealing the text");
        box.characterIndexInDialogue=5;
        box.SetChildMenu(Empty<DialogueBox>());
        Check(View().ValueKind==JsonValueKind.Null,"covered entry");
        box=Ask("CalicoJackHS","Play","Leave");
        Game1.player.clubCoins=999;
        Check(Rows().GetArrayLength()==0 && Admission.Run(casino,quote).Contains("报价已变化"),"balance changed");
        Game1.player.clubCoins=2000;
        Budget.Limit=999;
        Check(Rows().GetArrayLength()==0,"high table denied by budget");
        Ask("CalicoJack","Play","Leave","Rules");
        VerifyEntry("21 点",100);
        Check(Admission.Run(casino,quote).Contains("报价已变化") && casino.Remaining==999,"wrong table");
        Ask("CalicoJackHS","Play","Leave","Rules");
        Check(View().ValueKind==JsonValueKind.Null,"unrelated question");
        Ask("CalicoJack","Play","Leave");
        Check(View().ValueKind==JsonValueKind.Null,"regular table needs all responses");

        var team=Empty<FarmerTeam>();
        Game1.player.teamRoot=new();
        Seed(Game1.player.teamRoot,"value",team);
        Seed(team,"limitedNutDrops");
        Seed(team,"money");
        Seed(team,"useSeparateWallets");
        Check(Game1.player.Money>=0,"initial money");
        var movie=Empty<MovieTheater>();
        Game1.game1.instanceGameLocation=movie;
        var cb=typeof(MovieTheater).GetMethod("tryToStartCraneGame",BindingFlags.Instance|BindingFlags.NonPublic)
            .CreateDelegate<GameLocation.afterQuestionBehavior>(movie);
        Ask(null,"Yes","No");
        Game1.player.team.money.Value=900;
        Check(View().ValueKind==JsonValueKind.Null,"no generic Yes");
        movie.afterQuestion=cb;
        var grab=VerifyEntry("抓娃娃",500);
        movie.afterQuestion+=cb;
        Check(View().ValueKind==JsonValueKind.Null,"combined callbacks denied");
        movie.afterQuestion=cb;
        Budget.Gold=499;
        Check(Rows().GetArrayLength()==0,"gold limit");
        Budget.Gold=500;
        Game1.player.team.money.Value=499;
        Check(Rows().GetArrayLength()==0,"not enough shared gold");
        Game1.player.team.money.Value=900;
        var map=movie.map=new xTile.Map();
        var layer=new xTile.Layers.Layer("Buildings",map,new xTile.Dimensions.Size(8,12),new xTile.Dimensions.Size(16,16));
        map.AddLayer(layer);
        var sheet=new xTile.Tiles.TileSheet("test",map,"test",new xTile.Dimensions.Size(1,1),new xTile.Dimensions.Size(16,16));
        map.AddTileSheet(sheet);
        layer.Tiles[2,9]=new xTile.Tiles.StaticTile(layer,sheet,xTile.Tiles.BlendMode.Alpha,0);
        Check(View().ValueKind==JsonValueKind.Null,"occupied crane");
        Check(Admission.Run(casino,grab).Contains("报价已变化") && Game1.player.Money==900,"occupied after quote");
        layer.Tiles[2,9]=null;
        VerifyEntry("抓娃娃",500);
        Game1.fadeIn=true;
        Game1.fadeToBlackAlpha=1f;
        Check(View().ValueKind==JsonValueKind.Object,"native crane rematch after complete exit");
        Check(Game1.player.Money==900 && Game1.IsFading(),"viewing rematch does not pay or edit fade");
        Game1.globalFade=true;
        Check(View().ValueKind==JsonValueKind.Null,"no crane entry while fading");
        Game1.globalFade=false;
        Game1.fadeToBlackAlpha=.9999f;
        Check(View().ValueKind==JsonValueKind.Null,"no crane entry with partial fade");
        Game1.fadeToBlackAlpha=1f;
        VerifyEntry("抓娃娃",500);
        // 由原版问答和影院回调扣费，验证进入淡出阶段后同一报价不能再扣一次。
        Check(Admission.Run(casino,grab).Contains("已付 500") && Game1.player.Money==400 &&
            movie.afterQuestion==null && Game1.IsFading() && Game1.globalFade,"movie theater 500g payment and fade");
        Check(Admission.Run(casino,grab).Contains("报价已变化") && Game1.player.Money==400,"do not pay twice");
        GameField("screenFade",Empty<StardewValley.BellsAndWhistles.ScreenFade>());

        var world=Empty<NetWorldState>();
        Game1.netWorldState=new();
        Seed(Game1.netWorldState,"value",world);
        Seed(world,"locationWeather");
        Seed(world,"goldenWalnuts");
        Seed(world,"goldenWalnutsFound");
        Check(Game1.netWorldState.Value.GoldenWalnuts==0,"initial walnuts");
        Game1.locationContextData=new Dictionary<string,StardewValley.GameData.LocationContexts.LocationContextData>();
        var cave=Empty<IslandSouthEastCave>();
        Seed(cave,"parrotPlatforms");
        Seed(cave,"parrotUpgradePerches");
        cave.locationContextId="Island";
        Game1.game1.instanceGameLocation=cave;
        Game1.dayOfMonth=2;
        Game1.timeOfDay=2000;
        Check(IslandSouthEastCave.isPirateNight(),"pirate night");
        Ask("DartsGame","Yes","No");
        var first=VerifyEntry("飞镖",0);
        Game1.timeOfDay=1950;
        Check(View().ValueKind==JsonValueKind.Null,"outside pirate hours");
        Game1.timeOfDay=2000;
        Game1.dayOfMonth=3;
        Check(View().ValueKind==JsonValueKind.Null,"odd day");
        Game1.dayOfMonth=2;
        var weather=world.GetWeatherForLocation("Island");
        weather.IsRaining=true;
        Check(View().ValueKind==JsonValueKind.Null,"rain");
        weather.IsRaining=false;
        Check(Rows()[0].GetProperty("label").GetString().Contains("20 镖"),"first round");
        team.limitedNutDrops["Darts"]=1;
        Check(Admission.Run(casino,first).Contains("报价已变化"),"teammate changed starting darts");
        Check(Rows()[0].GetProperty("label").GetString().Contains("15 镖"),"second round");
        AfterDarts();
        team.limitedNutDrops["Darts"]=2;
        Check(Rows()[0].GetProperty("label").GetString().Contains("10 镖"),"third round");
        GameField("_activeClickableMenu",null);
        Check(View().GetProperty("dropped").GetInt32()==2 && View().GetProperty("found").GetInt32()==0 &&
            Rows().GetArrayLength()==0,"team drops do not imply pickup");
        world.GoldenWalnutsFound=23;
        world.GoldenWalnuts=6;
        team.limitedNutDrops["Darts"]=3;
        Check(View().GetProperty("dropped").GetInt32()==3 && View().GetProperty("found").GetInt32()==23 &&
            View().GetProperty("walnuts").GetInt32()==6,"read team totals separately");
        Ask("DartsGame","Yes","No");
        Check(Rows()[0].GetProperty("label").GetString().Contains("20 镖") &&
            Rows()[0].GetProperty("label").GetString().Contains("无核桃"),"replay after team limit");
        DartsEntry((DialogueBox)Game1.activeClickableMenu);
        Game1.game1.instanceGameLocation=movie;
        movie.afterQuestion=null;
        Check(View().ValueKind==JsonValueKind.Null,"leave cave");

        Budget.Limit=1100;
        CardTable(false);
        CardTable(true);
        Budget.Limit=2100;
        CardTable(true,false);
        return tests;
    }
}
'@
$trees = foreach ($code in $fixture, (Get-Content -LiteralPath "$PSScriptRoot/Admission.cs" -Encoding utf8 -Raw),
    (Get-Content -LiteralPath "$PSScriptRoot/Booths.cs" -Encoding utf8 -Raw),
    (Get-Content -LiteralPath "$PSScriptRoot/Casino.cs" -Encoding utf8 -Raw)) {
    [Microsoft.CodeAnalysis.CSharp.CSharpSyntaxTree]::ParseText($code)
}
$opts = [Microsoft.CodeAnalysis.CSharp.CSharpCompilationOptions]::new(
    [Microsoft.CodeAnalysis.OutputKind]::DynamicallyLinkedLibrary)
$build = [Microsoft.CodeAnalysis.CSharp.CSharpCompilation]::Create('AdmissionCheck',
    [Microsoft.CodeAnalysis.SyntaxTree[]]$trees,[Microsoft.CodeAnalysis.MetadataReference[]]$refs,$opts)
$buffer = [IO.MemoryStream]::new()
$result = $build.Emit($buffer)
$result.Diagnostics | Where-Object Severity -ne 'Hidden' | ForEach-Object { $_.ToString() }
if (!$result.Success) { throw 'Admission compilation failed' }
foreach ($name in 'MonoGame.Framework','StardewValley.GameData','xTile','Stardew Valley','StardewModdingAPI') {
    $dll = [Reflection.Assembly]::LoadFrom((Join-Path $Game "$name.dll"))
}
$checks = [Reflection.Assembly]::Load($buffer.ToArray()).GetType('StardewBridge.AdmissionCases')
$count = $checks::Run($dll.GetType('StardewModdingAPI.Framework.Input.SInputState', $true))
Write-Output "$count admission checks passed."
