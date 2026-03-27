namespace GoldScalpingBot.Models;

public class MarketData
{
    public string Symbol    { get; set; } = "XAUUSD";
    public double Bid       { get; set; }
    public double Ask       { get; set; }
    public double Spread    { get; set; }
    public double High      { get; set; }
    public double Low       { get; set; }
    public double Open      { get; set; }
    public double Close     { get; set; }
    public double Volume    { get; set; }
    public DateTime Time    { get; set; }

    // Indicator values from MT5
    public double ATR       { get; set; }
    public double RSI       { get; set; }
    public double BB_Upper  { get; set; }
    public double BB_Middle { get; set; }
    public double BB_Lower  { get; set; }
    public double EMA9      { get; set; }
    public double EMA21     { get; set; }
    public double EMA50     { get; set; }
    public double MACD_Main { get; set; }
    public double MACD_Signal { get; set; }
    public double MACD_Hist { get; set; }
    public double Stoch_K   { get; set; }
    public double Stoch_D   { get; set; }

    public double MidPrice => (Bid + Ask) / 2;
}
