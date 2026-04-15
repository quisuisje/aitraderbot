namespace GoldScalpingBot.Models;

public class BotSettings
{
    // Connection
    public string TcpHost { get; set; } = "127.0.0.1";
    public int    TcpPort { get; set; } = 9090;

    // Core template
    public string Symbol { get; set; } = "XAUUSD";
}
