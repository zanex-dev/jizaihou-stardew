using System;
using System.IO;
using System.Net;
using System.Net.Sockets;
using System.Text;
using System.Text.Json;
using System.Threading.Tasks;

namespace StardewBridge;

// 只有游戏主线程发布快照。回环端只读快照，不碰 Game1。
public sealed class JrpServer
{
    private const string Slot = "stardew-host";
    private record Frame(long Rev, object Value);
    private volatile Frame current = new(0, null);

    public void Publish(object value) => current = new(current.Rev + 1, value);

    public int Start(int port)
    {
        var listener = new TcpListener(IPAddress.Loopback, port);
        listener.Start();
        _ = Task.Run(async () =>
        {
            while (true)
            {
                using var client = await listener.AcceptTcpClientAsync();
                client.ReceiveTimeout = 2000;
                using var stream = client.GetStream();
                using var reader = new StreamReader(stream, Encoding.UTF8);
                using var writer = new StreamWriter(stream, new UTF8Encoding(false)) { NewLine = "\n" };
                try
                {
                    string line = reader.ReadLine();
                    if (line != null) writer.WriteLine(Reply(line));
                }
                catch (JsonException)
                {
                    writer.WriteLine("{\"jsonrpc\":\"2.0\",\"id\":null,\"error\":{\"code\":-32700,\"message\":\"Parse error\"}}");
                }
                catch (IOException) { /* 读取时客户端已断开或超时。 */ }
            }
        });
        return ((IPEndPoint)listener.LocalEndpoint).Port;
    }

    private static bool IsRootQuery(JsonElement request)
    {
        if (!request.TryGetProperty("params", out var args)) return true;
        if (args.ValueKind != JsonValueKind.Object) return false;
        if (!args.TryGetProperty("path", out var path) && !args.TryGetProperty("address", out path)) return true;
        return path.ValueKind == JsonValueKind.String && path.GetString() == ".";
    }

    private string Reply(string line)
    {
        using var request = JsonDocument.Parse(line);
        var root = request.RootElement;
        var id = root.GetProperty("id");
        var frame = current;
        var rev = frame.Rev;
        const string jsonrpc = "2.0";
        switch (root.GetProperty("method").GetString())
        {
            case "jrp.handshake":
                return JsonSerializer.Serialize(new { jsonrpc, id, result = new {
                    protocol = "JRP", version = "1.1", slot_id = Slot, app_name = "StardewBridge",
                    rev, access_mode = "inspect_only", inspect_only = true, auth_required = false,
                    capabilities = new { root_kind = "snapshot", path_mode = "root", rev_scope = "publish" },
                    methods = new[] { "jrp.handshake", "jrp.inspect" }
                } });
            case "jrp.inspect":
                if (!IsRootQuery(root))
                    return JsonSerializer.Serialize(new { jsonrpc, id, error = new { code = -32602, message = "Use path ." } });
                return JsonSerializer.Serialize(new { jsonrpc, id, result = new {
                    slot_id = Slot, rev, path = ".", value = frame.Value
                } });
            default:
                return JsonSerializer.Serialize(new { jsonrpc, id, error = new { code = -32601, message = "Method not found" } });
        }
    }
}
