namespace StardewBridge;

// 只在已绑定的分屏运行。Tick 申请这一帧输入，ReleaseFrame 松键并观察效果，Stop 可重复调用。
internal interface IJobAction
{
    string Tick(long sample,long nowMs);
    void ReleaseFrame();
    void Stop();
    string Status { get; }
    string Reason { get; }
    string Outcome => Status=="completed" ? "done" : "unknown";
    object Evidence { get; }
    (int X,int Y)? NextTile => null;
    string NextMap => null;
}
