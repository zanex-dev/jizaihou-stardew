param([Parameter(Mandatory)] [string] $Game)
$ErrorActionPreference = 'Stop'
$files = @(
    'System.Private.CoreLib.dll', 'netstandard.dll', 'mscorlib.dll',
    'System.Runtime.dll', 'System.Collections.dll', 'System.Linq.dll',
    'System.Reflection.Emit.dll','System.Reflection.Emit.ILGeneration.dll',
    'System.Reflection.Primitives.dll','System.Runtime.Extensions.dll',
    'MonoGame.Framework.dll', 'xTile.dll', 'Stardew Valley.dll', 'StardewValley.GameData.dll',
    'StardewModdingAPI.dll', 'smapi-internal\SMAPI.Toolkit.CoreInterfaces.dll',
    'smapi-internal\0Harmony.dll'
)
$references = foreach ($file in $files) {
    [Microsoft.CodeAnalysis.MetadataReference]::CreateFromFile((Join-Path $Game $file))
}
$trees = foreach ($file in 'ModEntry.cs','CrewHud.cs','CrewIcons.cs','CrewJournal.cs') {
    $source = Join-Path $PSScriptRoot $file
    [Microsoft.CodeAnalysis.CSharp.CSharpSyntaxTree]::ParseText(
        [IO.File]::ReadAllText($source), [Microsoft.CodeAnalysis.CSharp.CSharpParseOptions]::Default, $source)
}
$options = [Microsoft.CodeAnalysis.CSharp.CSharpCompilationOptions]::new(
    [Microsoft.CodeAnalysis.OutputKind]::DynamicallyLinkedLibrary).WithOptimizationLevel(
    [Microsoft.CodeAnalysis.OptimizationLevel]::Release).WithDeterministic($true)
$build = [Microsoft.CodeAnalysis.CSharp.CSharpCompilation]::Create('HostView',
    [Microsoft.CodeAnalysis.SyntaxTree[]]$trees, [Microsoft.CodeAnalysis.MetadataReference[]]$references, $options)
$buffer = [IO.MemoryStream]::new()
try {
    $result = $build.Emit($buffer)
    $result.Diagnostics | Where-Object Severity -ne 'Hidden' | ForEach-Object { $_.ToString() }
    if (!$result.Success) { throw 'Host View compilation failed' }
    [IO.File]::WriteAllBytes((Join-Path $PSScriptRoot 'HostView.dll'), $buffer.ToArray())
    "Built HostView.dll ($($buffer.Length) bytes)"
} finally {
    $buffer.Dispose()
}
