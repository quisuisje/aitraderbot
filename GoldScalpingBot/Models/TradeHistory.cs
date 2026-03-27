namespace GoldScalpingBot.Models;

public class TradeHistory
{
    public long           Id          { get; set; }
    public long           Ticket      { get; set; }
    public string         Symbol      { get; set; } = "XAUUSD";
    public string         Direction   { get; set; } = "";
    public double         Lots        { get; set; }
    public double         OpenPrice   { get; set; }
    public double         ClosePrice  { get; set; }
    public double         StopLoss    { get; set; }
    public double         TakeProfit  { get; set; }
    public double         Profit      { get; set; }
    public double         Commission  { get; set; }
    public double         Swap        { get; set; }
    public DateTime       OpenTime    { get; set; }
    public DateTime       CloseTime   { get; set; }
    public string         CloseReason { get; set; } = "";
    public string         Signals     { get; set; } = "";
    public double         RiskReward  { get; set; }

    public TimeSpan Duration      => CloseTime - OpenTime;
    public bool     IsWin         => Profit > 0;
    public double   NetProfit     => Profit - Commission - Swap;
}
