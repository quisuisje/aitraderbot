namespace GoldScalpingBot.Models;

public enum TradeDirection { Buy, Sell }
public enum PositionStatus { Open, PartialClose, Closed }

public class TradePosition
{
    public long           Ticket      { get; set; }
    public string         Symbol      { get; set; } = "XAUUSD";
    public TradeDirection Direction   { get; set; }
    public double         Lots        { get; set; }
    public double         OpenPrice   { get; set; }
    public double         CurrentPrice{ get; set; }
    public double         StopLoss    { get; set; }
    public double         TakeProfit  { get; set; }
    public double         Profit      { get; set; }
    public DateTime       OpenTime    { get; set; }
    public PositionStatus Status      { get; set; } = PositionStatus.Open;
    public string         Comment     { get; set; } = "";
    public bool           BreakevenSet{ get; set; }

    public TimeSpan Duration => DateTime.UtcNow - OpenTime;

    public string DirectionDisplay => Direction == TradeDirection.Buy ? "BUY" : "SELL";
    public string ProfitDisplay    => Profit >= 0 ? $"+${Profit:F2}" : $"-${Math.Abs(Profit):F2}";
}
