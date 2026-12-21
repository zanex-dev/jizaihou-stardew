param([string]$Game = "${env:ProgramFiles(x86)}\Steam\steamapps\common\Stardew Valley")
$ErrorActionPreference = 'Stop'
# 与 HostView 一样，用 PowerShell 自带的 Roslyn 对游戏目录的 .NET 6 程序集编译。
$names = @(
    'System.Private.CoreLib', 'netstandard', 'mscorlib', 'System.Runtime', 'System.Collections','System.ObjectModel',
    'System.Linq', 'xTile', 'System.Threading', 'System.Net.Primitives', 'System.Net.Sockets', 'System.Text.Json', 'System.Memory',
    'System.Threading.Tasks', 'MonoGame.Framework', 'Stardew Valley', 'StardewValley.GameData',
    'StardewModdingAPI', 'smapi-internal\SMAPI.Toolkit.CoreInterfaces',
    'System.Xml.ReaderWriter', 'System.Private.Xml'
)
$refs = foreach ($name in $names) {
    [Microsoft.CodeAnalysis.MetadataReference]::CreateFromFile((Join-Path $Game "$name.dll"))
}
$trees = foreach ($file in 'ModEntry.cs','JrpServer.cs','CrabPots.cs','FarmPreview.cs','FarmRoutine.cs','CommunityNeeds.cs','PotOrder.cs','BaitChest.cs','Depot.cs','Neighbors.cs','Shipping.cs','BinPassage.cs',
        'Actions.cs','Construction.cs','House.cs','Delivery.cs','Workshop.cs','Social.cs','Budget.cs','Seats.cs',
        'SeatBinding.cs','LocalJoin.cs','JobLedger.cs','JobInbox.cs','HelpFeedback.cs','NativeFrame.cs','RouteSearch.cs','IJobAction.cs','SeatWalk.cs','FieldWork.cs',
        'WorldFacts.cs','FarmPaths.cs','Travel.cs','Growing.cs','InventoryWork.cs','Bedtime.cs','SeedPurchase.cs','AnimalWork.cs','Visit.cs','FreeActions.cs',
        'CrewActivity.cs','OutingNote.cs','CompanionSignal.cs','FarmJournal.cs','HostVoice.cs','HostVoiceHud.cs',
        'Arcade.cs','ArcadePlay.cs','Excursion.cs','Booths.cs','Festivals.cs','FestivalDays.cs','FestivalEvents.cs','FestivalTrade.cs','FestivalCavern.cs','FestivalSurvival.cs','FestivalTeam.cs','FestivalEntrance.cs',
        'Casino.cs','Admission.cs','FairGames.cs') {
    $path = Join-Path $PSScriptRoot $file
    [Microsoft.CodeAnalysis.CSharp.CSharpSyntaxTree]::ParseText(
        [IO.File]::ReadAllText($path), [Microsoft.CodeAnalysis.CSharp.CSharpParseOptions]::Default, $path)
}
$options = [Microsoft.CodeAnalysis.CSharp.CSharpCompilationOptions]::new(
    [Microsoft.CodeAnalysis.OutputKind]::DynamicallyLinkedLibrary).WithDeterministic($true)
$compilation = [Microsoft.CodeAnalysis.CSharp.CSharpCompilation]::Create('StardewBridge',
    [Microsoft.CodeAnalysis.SyntaxTree[]]$trees, [Microsoft.CodeAnalysis.MetadataReference[]]$refs, $options)
$buffer = [IO.MemoryStream]::new()
$result = $compilation.Emit($buffer)
$result.Diagnostics | Where-Object Severity -ne 'Hidden' | ForEach-Object { $_.ToString() }
if (!$result.Success) { throw 'StardewBridge compilation failed' }
$out = [IO.Directory]::CreateDirectory((Join-Path $PSScriptRoot 'dist\StardewBridge')).FullName
[IO.File]::WriteAllBytes((Join-Path $out 'StardewBridge.dll'), $buffer.ToArray())
Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'manifest.json') -Destination $out
Write-Output "Built $out"
