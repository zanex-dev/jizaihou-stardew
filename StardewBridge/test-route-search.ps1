$ErrorActionPreference = 'Stop'
$tests = @'
public static class RouteTests
{
    public static int Run()
    {
        int count = 0;
        void Check(bool ok, string name)
        {
            if (!ok) throw new Exception(name);
            count++;
        }
        void RunCase(string label, string[] rows, (int X,int Y) from, (int X,int Y) target,
                     int reach, RouteSearch.Status expected, int steps = 0, int budget = 500)
        {
            int visits = 0;
            var seen = new HashSet<(int,int)>();
            RouteSearch.Cell Read(int x, int y)
            {
                if (!seen.Add((x,y)) || ++visits > budget) throw new Exception(label+" duplicate or budget");
                return rows[y][x] switch {
                    '#' => RouteSearch.Cell.Blocked,
                    '@' => RouteSearch.Cell.Occupied,
                    _ => RouteSearch.Cell.Open
                };
            }
            var copy = (string[])rows.Clone();
            var result = RouteSearch.Find(rows[0].Length,rows.Length,from,target,reach,Read,budget);
            Check(result.State==expected, label+" state "+result.State);
            Check(result.Steps.Count==steps,label+" length");
            var p = from;
            foreach (var next in result.Steps)
            {
                Check(rows[next.Y][next.X]=='.' && Math.Abs(next.X-p.X)+Math.Abs(next.Y-p.Y)==1,label+" step");
                p=next;
            }
            if (steps>0 || expected==RouteSearch.Status.Arrived)
                Check(Math.Abs(target.X-p.X)+Math.Abs(target.Y-p.Y)==reach,label+" goal");
            for(int y=0;y<rows.Length;y++) Check(rows[y]==copy[y],label+" mutated");
        }
        var start=(0,0);
        var goal=(4,0);
        var clear = new[]{"....."};
        RunCase("clear",clear,start,goal,0,RouteSearch.Status.Path,4,4);
        RunCase("visible beside",new[]{".....","##@##"},start,goal,0,RouteSearch.Status.Path,4);
        RunCase("occupied",new[]{"..@.."},start,goal,0,RouteSearch.Status.Wait);
        RunCase("vacated",clear,start,goal,0,RouteSearch.Status.Path,4);
        RunCase("wall",new[]{"..#.."},start,goal,0,RouteSearch.Status.NoPath);
        RunCase("irrelevant occupant",new[]{".@.#."},start,goal,0,RouteSearch.Status.NoPath);
        RunCase("detour",new[]{"..@..","....."},start,goal,0,RouteSearch.Status.Path,6);
        RunCase("budget",clear,start,goal,0,RouteSearch.Status.Limit,0,2);
        RunCase("water",new[]{"....#"},start,goal,0,RouteSearch.Status.NoPath);
        RunCase("shore",new[]{"....#"},start,goal,1,RouteSearch.Status.Path,3);
        RunCase("beside",new[]{"....#"},(3,0),goal,1,RouteSearch.Status.Arrived);
        RunCase("standing",clear,goal,goal,0,RouteSearch.Status.Arrived);
        RunCase("off map",clear,start,(-1,0),1,RouteSearch.Status.NoPath);
        RunCase("bad start",clear,(0,1),goal,0,RouteSearch.Status.NoPath);
        RunCase("exit target",clear,start,start,1,RouteSearch.Status.Path,1);
        RunCase("mutual block",new[]{".@@"},start,(2,0),0,RouteSearch.Status.Wait);
        return count;
    }
}
'@
$source = [IO.File]::ReadAllText((Join-Path $PSScriptRoot 'RouteSearch.cs'))
Add-Type -TypeDefinition ($source + [Environment]::NewLine + $tests)
Write-Output "$([StardewBridge.RouteTests]::Run()) route checks passed."
