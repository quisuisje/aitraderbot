namespace GoldScalpingBot.Models;

public class CandleData
{
    public DateTime Time   { get; set; }
    public double   Open   { get; set; }
    public double   High   { get; set; }
    public double   Low    { get; set; }
    public double   Close  { get; set; }
    public double   Volume { get; set; }

    public bool   IsBullish    => Close > Open;
    public bool   IsBearish    => Close < Open;
    public double Body         => Math.Abs(Close - Open);
    public double UpperShadow  => High - Math.Max(Open, Close);
    public double LowerShadow  => Math.Min(Open, Close) - Low;
    public double Range        => High - Low;
}
