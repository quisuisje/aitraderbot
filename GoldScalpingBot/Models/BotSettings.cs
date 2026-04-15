namespace GoldScalpingBot.Models;

public enum Timeframe { M1 = 1, M5 = 5, M15 = 15 }
public enum LotMode   { Fixed, RiskBased }

public class BotSettings
{
    // Connection
    public string TcpHost { get; set; } = "127.0.0.1";
    public int    TcpPort { get; set; } = 9090;

    // Core Trading (template skeleton)
    public string    Symbol           { get; set; } = "XAUUSD";
    public Timeframe PrimaryTimeframe { get; set; } = Timeframe.M5;
    public LotMode   LotMode          { get; set; } = LotMode.RiskBased;
    public double    FixedLotSize     { get; set; } = 0.01;
    public double    RiskPercent      { get; set; } = 1.0;
    public int       MaxOpenPositions { get; set; } = 3;

    // Risk Management
    public double DailyLossLimitPct  { get; set; } = 3.0;
    public double DrawdownLimitPct   { get; set; } = 5.0;

    // Features
    public bool UseBreakeven          { get; set; } = true;
    public double BreakevenTriggerPct { get; set; } = 50.0;

    // Session Filter
    public bool UseLondonSession      { get; set; } = true;
    public bool UseNewYorkSession     { get; set; } = true;
    public bool UseAsiaSession        { get; set; } = false;

    // News Filter
    public bool UseNewsFilter         { get; set; } = true;
    public int  NewsFilterMinutes     { get; set; } = 30;
}
