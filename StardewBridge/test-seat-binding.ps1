param([string]$Game)
$ErrorActionPreference = 'Stop'
$cases = @'
public static class SeatBindingCases
{
    private static int checks;
    private static void Check(bool ok, string label)
    {
        if (!ok) throw new InvalidOperationException(label);
        checks++;
    }

    public static int Run()
    {
        var world = new SeatBinding.World("farm-A", "session-A", 101);
        var names = new Dictionary<string, string> { ["p2"] = "青禾" };
        var host = new SeatBinding.Player(101, "Host", true, false, true, 0);
        var helper = new SeatBinding.Player(202, "青禾", true, true, true, 1);
        var human = helper with { Id = 303 };
        var here = new SeatBinding.Local(1, 202, "青禾", true, true, false, true);
        var roster = new[] { host, helper };
        SeatBinding New() => new(world, "p2", helper, 1);

        // 1. 房主明确选定 202，未核实当前屏之前不具备控制权。
        var old = New();
        Check(!old.Bound, "a reservation alone cannot authorize input");
        Check(old.Check(world, names, roster, here) && old.Bound, "202 on screen 1");
        Check(old.Check(world, names, roster, here), "same uninterrupted binding");
        Check(!New().Check(world, names, roster, here with { Id=101, Screen=0, Main=true }), "host is excluded");

        // 2. 303 独占同名和原屏，即使 202 不在候选表也不能接单。
        var replaced = new[] { host, human };
        Check(!old.Check(world, names, replaced, here with { Id=303 }) && !old.Bound, "303 took screen 1");
        Check(!old.Check(world, names, roster, here), "old job cannot resume when 202 returns");
        Check(!New().Check(world, names, replaced, here with { Id=303 }), "original reservation cannot select 303");

        // 3. 屏 2 重连，重名消除后另行确认。屏 1 仍有真人。
        var again = helper with { Screen=2 };
        var there = here with { Screen=2 };
        var conflict = new[] { host, human, again };
        Check(!new SeatBinding(world, "p2", helper, 2).Check(world, names, conflict, there), "two namesakes");
        var joined = new[] { host, human with { Name="访客" }, again };
        Check(!New().Check(world, names, joined, there), "old screen cannot follow the farmer");
        var fresh = new SeatBinding(world, "p2", helper, 2);
        Check(fresh.Check(world, names, joined, there) && fresh.Screen == 2 && fresh.Farmer == 202, "new job on 2");
        Check(!fresh.Owns(1, 303) && !fresh.Owns(1, 202) && fresh.Owns(2, 202), "screen 1 stays visible");

        // 4. 存档、房主、会话分别核对；退出后即使原样重进也不复活旧绑定。
        Check(!fresh.Check(world with { Save="farm-B" }, names, joined, there), "save changed");
        Check(!fresh.Owns(2, 202), "stale layout ownership");
        Check(!New().Check(world with { Session="next" }, names, roster, here), "same save reopened");
        Check(!New().Check(world with { Host=404 }, names, new[] { host with { Id=404 }, helper }, here), "wrong host");
        var exited = New();
        exited.Revoke();
        Check(!exited.Check(world, names, roster, here), "return to title");

        // 席位名与屏幕顺序互不绑定。ID 取有符号 64 位，实例编号可能超出 1..3。
        var all = new[] { helper, new SeatBinding.Player(-9007199254740993, "小麦", true, true, true, 7),
            new SeatBinding.Player(404, "白露", true, true, true, 3) };
        var team = new List<SeatBinding.Player> { host };
        for (int n=1; n<=3; n++)
        {
            var added = all[n-1];
            names["p" + (n+1)] = added.Name;
            team.Insert(1, added);
            for (int i=0; i<n; i++)
            {
                var actor = all[i];
                var seat = "p" + (i+2);
                int screen = actor.Screen.Value;
                var binding = new SeatBinding(world, seat, actor, screen);
                Check(binding.Check(world, names, team, here with { Screen=screen, Id=actor.Id, Name=actor.Name }),
                    $"{n} assistants, {seat}, farmer {actor.Id}");
            }
        }

        SeatBinding.Issue Find(string seat, params SeatBinding.Player[] people) =>
            SeatBinding.Find(world, names, seat, people, out _);
        Check(Find("p1", roster)==SeatBinding.Issue.Configuration, "p1 cannot be configured");
        Check(Find("p5", roster)==SeatBinding.Issue.Configuration, "unknown seat");
        Check(SeatBinding.Find(world with { Save="" }, names, "p2", roster, out _)==SeatBinding.Issue.Host, "no save");
        Check(SeatBinding.Find(world with { Session=null }, names, "p2", roster, out _)==SeatBinding.Issue.Host, "no session");
        Check(SeatBinding.Find(world with { Host=0 }, names, "p2", roster, out _)==SeatBinding.Issue.Host, "no host ID");
        Check(Find("p2", helper)==SeatBinding.Issue.Host, "no local host");
        Check(Find("p2", host with { Online=false }, helper)==SeatBinding.Issue.Host, "host offline");
        Check(Find("p2", host with { Screen=3 }, helper)==SeatBinding.Issue.Host, "wrong host screen");
        Check(Find("p2", host with { Name="青禾" }, helper)==SeatBinding.Issue.Ambiguous, "host namesake");
        Check(Find("p2", host)==SeatBinding.Issue.Missing, "absent character");
        Check(Find("p2", host, helper with { Customized=false })==SeatBinding.Issue.Unclaimed, "not created");
        Check(Find("p2", host, helper with { HasCabin=false })==SeatBinding.Issue.NoCabin, "missing cabin");
        Check(Find("p2", host, helper with { Id=0 })!=SeatBinding.Issue.None, "empty ID");
        Check(Find("p2", host, helper, helper with { Name="访客", Screen=3 })==SeatBinding.Issue.Ambiguous, "duplicate ID");
        Check(Find("p2", host, helper, human with { Name="访客" })==SeatBinding.Issue.Ambiguous, "duplicate screen");
        Check(Find("p2", host, helper, human with { Name=" 青禾 ", Online=false, Screen=null })==SeatBinding.Issue.Ambiguous,
            "offline namesake");
        names["p3"]=" 青禾 ";
        Check(Find("p2", roster)==SeatBinding.Issue.Ambiguous, "ambiguous configuration");
        names["p2"]="Alex";
        names["p3"]="alex";
        Check(Find("p2", host, helper with { Name="Alex" })==SeatBinding.Issue.Ambiguous, "configuration case collision");
        names.Remove("p3");
        Check(Find("p2", host, helper with { Name="alex" })!=SeatBinding.Issue.None, "spelling must match exactly");
        names["p2"]="青禾";
        var offline = new[] { host, helper with { Online=false, Screen=null } };
        Check(SeatBinding.Find(world, names, "p2", offline, out var candidate)==SeatBinding.Issue.None && candidate.Id==202,
            "offline discovery for a join request");
        Check(!New().Check(world, names, offline, here), "offline cannot act");
        Check(!New().Check(world, names, new[] { host, helper with { Screen=null } }, here), "remote peer");
        Check(!New().Check(world, names, new[] { host, helper with { Screen=2 } }, here), "peer screen changed");
        Check(!New().Check(world, names, new[] { host, helper with { Online=false } }, here), "stale screen after disconnect");
        Check(!New().Check(world, names, roster, here with { Ready=false }), "world not ready");
        Check(!New().Check(world, names, roster, here with { IsLocal=false }), "nonlocal farmer");
        Check(!New().Check(world, names, roster, here with { Split=false }), "not split-screen");
        Check(!New().Check(world, names, roster, here with { Main=true }), "main screen");
        Check(!New().Check(world, names, roster, here with { Id=303 }), "current farmer drift");
        Check(!New().Check(world, names, roster, here with { Name="访客" }), "current name drift");
        Check(!New().Check(world, names, roster, here with { Screen=2 }), "wrong local screen");
        Check(!new SeatBinding(world, "p2", helper, 0).Check(world, names, roster, here), "reserved screen 0");
        var signed = world with { Host=-101 };
        Check(new SeatBinding(signed, "p2", helper, 1).Check(signed, names, new[] { host with { Id=-101 }, helper }, here),
            "negative host ID");
        names["p2"]="访客";
        Check(!New().Check(world, names, new[] { host, helper with { Name="访客" } }, here with { Name="访客" }),
            "configuration changed during approval");
        return checks;
    }
}
'@
$source = [IO.File]::ReadAllText((Join-Path $PSScriptRoot 'SeatBinding.cs'))
Add-Type -TypeDefinition ($source + "`n" + $cases)
$count = [StardewBridge.SeatBindingCases]::Run()
Write-Output "Seat binding passed $count offline checks."

# 可选编译探针。仅用 Roslyn 读取元数据，不执行游戏代码，不生成 DLL。
if ($Game) {
    $probe = @'
using System;
using Microsoft.Xna.Framework;
using StardewModdingAPI;
using StardewValley;
using StardewValley.Locations;
using StardewValley.Menus;

static class SeatApi
{
    static void Signatures(IModHelper helper, FarmhandMenu menu, FarmhandMenu.FarmhandSlot slot)
    {
        var runner = GameRunner.instance;
        Func<bool> canJoin = Game1.game1.IsLocalCoopJoinable, showMenu = Game1.game1.ShowLocalCoopJoinMenu;
        Action<PlayerIndex> add = runner.AddGameInstance;
        Action<Game1> remove = runner.RemoveGameInstance;
        Action<Action> exit = Game1.ExitToTitle;
        Action select = slot.Activate;
        Farmer actor = slot.Farmer;
        bool pending = menu.gettingFarmhands || menu.approvingFarmhand || menu.loading || slot.BelongsToAnotherPlayer();
        int count = menu.MenuSlots.Count + runner.gameInstances.Count + runner.gameInstancesToRemove.Count;
        int limit = runner.GetMaxSimultaneousPlayers();
        PlayerIndex pad = Game1.game1.instancePlayerOneIndex;
        long id = actor.UniqueMultiplayerID;
        int? screen = helper.Multiplayer.GetConnectedPlayer(id)?.ScreenID;
        bool local = actor.IsLocalPlayer && Context.IsWorldReady && Context.IsSplitScreen && !Context.IsMainPlayer
            && Context.ScreenId == Game1.game1.instanceId;
        foreach (var player in Game1.getAllFarmhands())
            if (Game1.getLocationFromName(player.homeLocation.Value) is Cabin cabin)
                _ = cabin.OwnerId==id && !cabin.isInventoryOpen() && player.isCustomized.Value &&
                    !player.isUnclaimedFarmhand && !player.isActive() && !Game1.Multiplayer.isDisconnecting(id);
    }
}
'@
    $refs = foreach ($name in 'System.Private.CoreLib','netstandard','mscorlib','System.Runtime','System.Collections',
            'System.Xml.ReaderWriter','System.Private.Xml','xTile','MonoGame.Framework','Stardew Valley',
            'StardewValley.GameData','StardewModdingAPI','smapi-internal\SMAPI.Toolkit.CoreInterfaces') {
        [Microsoft.CodeAnalysis.MetadataReference]::CreateFromFile((Join-Path $Game "$name.dll"))
    }
    $trees = foreach ($text in $source, $probe) { [Microsoft.CodeAnalysis.CSharp.CSharpSyntaxTree]::ParseText($text) }
    $options = [Microsoft.CodeAnalysis.CSharp.CSharpCompilationOptions]::new(
        [Microsoft.CodeAnalysis.OutputKind]::DynamicallyLinkedLibrary)
    $build = [Microsoft.CodeAnalysis.CSharp.CSharpCompilation]::Create('SeatApiCheck',
        [Microsoft.CodeAnalysis.SyntaxTree[]]$trees,[Microsoft.CodeAnalysis.MetadataReference[]]$refs,$options)
    $result = $build.Emit([IO.Stream]::Null)
    if (!$result.Success) { throw ($result.Diagnostics -join [Environment]::NewLine) }
    foreach ($name in 'Stardew Valley', 'StardewModdingAPI') {
        $version = [Reflection.AssemblyName]::GetAssemblyName((Join-Path $Game "$name.dll")).Version
        Write-Output "Seat API compiled against $name $version."
    }
}
