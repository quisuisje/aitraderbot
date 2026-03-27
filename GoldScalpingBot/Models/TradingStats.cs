namespace GoldScalpingBot.Models;

public class TradingStats
{
    public int    TotalTrades    { get; set; }
    public int    WinTrades      { get; set; }
    public int    LossTrades     { get; set; }
    public double TotalProfit    { get; set; }
    public double TotalLoss      { get; set; }
    public double MaxDrawdown    { get; set; }
    public double MaxDrawdownPct { get; set; }
    public double DailyProfit    { get; set; }
    public double WeeklyProfit   { get; set; }
    public double MonthlyProfit  { get; set; }
    public double PeakEquity     { get; set; }
    public double StartBalance   { get; set; }

    public double WinRate        => TotalTrades > 0 ? (double)WinTrades / TotalTrades * 100 : 0;
    public double ProfitFactor   => TotalLoss != 0 ? Math.Abs(TotalProfit / TotalLoss) : 0;
    public double AverageRR      => TotalTrades > 0 ? (TotalProfit - TotalLoss) / TotalTrades : 0;
    public double NetProfit      => TotalProfit + TotalLoss; // Loss is negative

    public double SharpeRatio    { get; set; }

    // Best/Worst hours
    public Dictionary<int, double> HourlyPnL { get; set; } = new();
}
