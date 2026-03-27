using System.Net;
using System.Net.Sockets;
using System.Text;
using GoldScalpingBot.Models;
using Newtonsoft.Json;
using Serilog;

namespace GoldScalpingBot.Services;

public class MT5Packet
{
    public string Type    { get; set; } = "";
    public object? Data   { get; set; }
}

public class MT5MarketPacket
{
    public double Bid      { get; set; }
    public double Ask      { get; set; }
    public double High     { get; set; }
    public double Low      { get; set; }
    public double Open     { get; set; }
    public double Close    { get; set; }
    public double Spread   { get; set; }
    public double Volume   { get; set; }
    public double ATR      { get; set; }
    public double RSI      { get; set; }
    public double BB_Upper { get; set; }
    public double BB_Mid   { get; set; }
    public double BB_Lower { get; set; }
    public double EMA9     { get; set; }
    public double EMA21    { get; set; }
    public double EMA50    { get; set; }
    public double MACD_Main{ get; set; }
    public double MACD_Sig { get; set; }
    public double MACD_Hist{ get; set; }
    public double Stoch_K  { get; set; }
    public double Stoch_D  { get; set; }
    public long   TimeStamp{ get; set; }
}

public class MT5AccountPacket
{
    public double Balance    { get; set; }
    public double Equity     { get; set; }
    public double Margin     { get; set; }
    public double FreeMargin { get; set; }
    public double Profit     { get; set; }
    public string Currency   { get; set; } = "USD";
    public string Server     { get; set; } = "";
    public int    Login      { get; set; }
}

public class MT5PositionPacket
{
    public long   Ticket    { get; set; }
    public string Symbol    { get; set; } = "";
    public int    Direction { get; set; } // 0=Buy 1=Sell
    public double Lots      { get; set; }
    public double OpenPrice { get; set; }
    public double CurPrice  { get; set; }
    public double SL        { get; set; }
    public double TP        { get; set; }
    public double Profit    { get; set; }
    public long   OpenTime  { get; set; }
    public string Comment   { get; set; } = "";
}

public class TcpBridgeService : IDisposable
{
    private TcpListener?    _listener;
    private TcpClient?      _client;
    private NetworkStream?  _stream;
    private CancellationTokenSource _cts = new();
    private readonly object _lock = new();

    public bool IsConnected { get; private set; }
    public int  Port        { get; private set; }

    public event Action<MarketData>?          OnMarketData;
    public event Action<AccountInfo>?         OnAccountUpdate;
    public event Action<List<TradePosition>>? OnPositionsUpdate;
    public event Action<string>?              OnConnected;
    public event Action?                      OnDisconnected;
    public event Action<string>?              OnError;
    public event Action<string>?              OnLog;

    public async Task StartAsync(string host, int port)
    {
        Port = port;
        _cts = new CancellationTokenSource();

        _listener = new TcpListener(IPAddress.Parse(host), port);
        _listener.Start();
        OnLog?.Invoke($"TCP sunucu başlatıldı: {host}:{port} — MT5 bağlantısı bekleniyor...");

        _ = Task.Run(() => AcceptLoop(_cts.Token));
    }

    private async Task AcceptLoop(CancellationToken ct)
    {
        while (!ct.IsCancellationRequested)
        {
            try
            {
                _client = await _listener!.AcceptTcpClientAsync(ct);
                _client.NoDelay = true;
                _stream  = _client.GetStream();
                IsConnected = true;
                OnConnected?.Invoke(_client.Client.RemoteEndPoint?.ToString() ?? "MT5");
                OnLog?.Invoke("MT5 EA bağlandı!");

                await ReceiveLoop(ct);
            }
            catch (OperationCanceledException) { break; }
            catch (Exception ex)
            {
                IsConnected = false;
                OnDisconnected?.Invoke();
                OnLog?.Invoke($"Bağlantı kesildi: {ex.Message}. Yeniden bekleniyor...");
                await Task.Delay(2000, ct);
            }
        }
    }

    private async Task ReceiveLoop(CancellationToken ct)
    {
        var buffer  = new byte[65536];
        var sb      = new StringBuilder();

        while (!ct.IsCancellationRequested && _client?.Connected == true)
        {
            try
            {
                int read = await _stream!.ReadAsync(buffer, ct);
                if (read == 0) break;

                sb.Append(Encoding.UTF8.GetString(buffer, 0, read));

                // Process all complete JSON messages (newline delimited)
                string content = sb.ToString();
                int idx;
                while ((idx = content.IndexOf('\n')) >= 0)
                {
                    var line = content[..idx].Trim();
                    content  = content[(idx + 1)..];
                    if (!string.IsNullOrEmpty(line))
                        ProcessMessage(line);
                }
                sb.Clear();
                sb.Append(content);
            }
            catch { break; }
        }

        IsConnected = false;
        OnDisconnected?.Invoke();
    }

    private void ProcessMessage(string json)
    {
        try
        {
            var packet = JsonConvert.DeserializeObject<MT5Packet>(json);
            if (packet == null) return;

            switch (packet.Type)
            {
                case "MARKET":
                    var mp = JsonConvert.DeserializeObject<MT5MarketPacket>(packet.Data!.ToString()!);
                    if (mp != null) OnMarketData?.Invoke(MapMarket(mp));
                    break;
                case "ACCOUNT":
                    var ap = JsonConvert.DeserializeObject<MT5AccountPacket>(packet.Data!.ToString()!);
                    if (ap != null) OnAccountUpdate?.Invoke(MapAccount(ap));
                    break;
                case "POSITIONS":
                    var pp = JsonConvert.DeserializeObject<List<MT5PositionPacket>>(packet.Data!.ToString()!);
                    if (pp != null) OnPositionsUpdate?.Invoke(pp.Select(MapPosition).ToList());
                    break;
            }
        }
        catch (Exception ex)
        {
            OnError?.Invoke($"Mesaj işleme hatası: {ex.Message}");
        }
    }

    public async Task SendCommandAsync(string command, object? data = null)
    {
        if (!IsConnected || _stream == null) return;
        try
        {
            var packet = JsonConvert.SerializeObject(new MT5Packet { Type = command, Data = data });
            var bytes  = Encoding.UTF8.GetBytes(packet + "\n");
            lock (_lock)
            {
                _stream.WriteAsync(bytes).AsTask().Wait();
            }
        }
        catch (Exception ex)
        {
            OnError?.Invoke($"Komut gönderme hatası: {ex.Message}");
        }
    }

    public Task SendBuyAsync (double lots, double sl, double tp, string comment = "")
        => SendCommandAsync("BUY",  new { lots, sl, tp, comment });
    public Task SendSellAsync(double lots, double sl, double tp, string comment = "")
        => SendCommandAsync("SELL", new { lots, sl, tp, comment });
    public Task SendCloseAsync(long ticket)
        => SendCommandAsync("CLOSE", new { ticket });
    public Task SendCloseAllAsync()
        => SendCommandAsync("CLOSE_ALL", null);
    public Task SendModifyAsync(long ticket, double sl, double tp)
        => SendCommandAsync("MODIFY", new { ticket, sl, tp });

    private static MarketData MapMarket(MT5MarketPacket p) => new()
    {
        Bid = p.Bid, Ask = p.Ask, High = p.High, Low = p.Low,
        Open = p.Open, Close = p.Close, Spread = p.Spread, Volume = p.Volume,
        ATR = p.ATR, RSI = p.RSI, BB_Upper = p.BB_Upper, BB_Middle = p.BB_Mid,
        BB_Lower = p.BB_Lower, EMA9 = p.EMA9, EMA21 = p.EMA21, EMA50 = p.EMA50,
        MACD_Main = p.MACD_Main, MACD_Signal = p.MACD_Sig, MACD_Hist = p.MACD_Hist,
        Stoch_K = p.Stoch_K, Stoch_D = p.Stoch_D,
        Time = DateTimeOffset.FromUnixTimeSeconds(p.TimeStamp).UtcDateTime
    };

    private static AccountInfo MapAccount(MT5AccountPacket p) => new()
    {
        Balance = p.Balance, Equity = p.Equity, Margin = p.Margin,
        FreeMargin = p.FreeMargin, Profit = p.Profit,
        Currency = p.Currency, Server = p.Server, Login = p.Login
    };

    private static TradePosition MapPosition(MT5PositionPacket p) => new()
    {
        Ticket     = p.Ticket,
        Symbol     = p.Symbol,
        Direction  = p.Direction == 0 ? TradeDirection.Buy : TradeDirection.Sell,
        Lots       = p.Lots,
        OpenPrice  = p.OpenPrice,
        CurrentPrice = p.CurPrice,
        StopLoss   = p.SL,
        TakeProfit = p.TP,
        Profit     = p.Profit,
        OpenTime   = DateTimeOffset.FromUnixTimeSeconds(p.OpenTime).UtcDateTime,
        Comment    = p.Comment
    };

    public void Stop()
    {
        _cts.Cancel();
        _stream?.Close();
        _client?.Close();
        _listener?.Stop();
        IsConnected = false;
    }

    public void Dispose() => Stop();
}
