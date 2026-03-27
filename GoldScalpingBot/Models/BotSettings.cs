using Newtonsoft.Json;

namespace GoldScalpingBot.Models;

public enum Timeframe { M1 = 1, M5 = 5, M15 = 15 }
public enum LotMode   { Fixed, RiskBased }

public class BotSettings
{
    // Connection
    public string TcpHost { get; set; } = "127.0.0.1";
    public int    TcpPort { get; set; } = 9090;

    // Trading
    public string    Symbol           { get; set; } = "XAUUSD";
    public Timeframe PrimaryTimeframe { get; set; } = Timeframe.M5;
    public LotMode   LotMode          { get; set; } = LotMode.RiskBased;
    public double    FixedLotSize     { get; set; } = 0.01;
    public double    RiskPercent      { get; set; } = 1.0;
    public int       MaxOpenPositions { get; set; } = 3;

    // Indicators
    public int    BollingerPeriod    { get; set; } = 20;
    public double BollingerDeviation { get; set; } = 2.0;
    public int    RSIPeriod          { get; set; } = 14;
    public double RSIOverbought      { get; set; } = 65.0;
    public double RSIOversold        { get; set; } = 35.0;
    public int    EMA9Period         { get; set; } = 9;
    public int    EMA21Period        { get; set; } = 21;
    public int    EMA50Period        { get; set; } = 50;
    public int    ATRPeriod          { get; set; } = 14;
    public double ATRSLMultiplier    { get; set; } = 1.5;
    public double ATRTPMultiplier    { get; set; } = 3.0;
    public int    StochKPeriod       { get; set; } = 5;
    public int    StochDPeriod       { get; set; } = 3;
    public double StochOverbought    { get; set; } = 80.0;
    public double StochOversold      { get; set; } = 20.0;
    public int    MACDFastPeriod     { get; set; } = 12;
    public int    MACDSlowPeriod     { get; set; } = 26;
    public int    MACDSignalPeriod   { get; set; } = 9;

    // Risk Management
    public double DailyLossLimitPct  { get; set; } = 3.0;
    public double DrawdownLimitPct   { get; set; } = 5.0;
    public double MinSLPips          { get; set; } = 15.0;
    public double MaxSLPips          { get; set; } = 50.0;
    public double MinRiskReward      { get; set; } = 2.0;

    // Features
    public bool UseBreakeven         { get; set; } = true;
    public double BreakevenTriggerPct{ get; set; } = 50.0;
    public bool UseTrailingStop      { get; set; } = true;
    public bool UsePartialClose      { get; set; } = true;
    public double PartialClosePct    { get; set; } = 50.0;

    // Session Filter
    public bool UseLondonSession     { get; set; } = true;
    public bool UseNewYorkSession    { get; set; } = true;
    public bool UseAsiaSession       { get; set; } = false;

    // News Filter
    public bool UseNewsFilter        { get; set; } = true;
    public int  NewsFilterMinutes    { get; set; } = 30;

    // Signal
    public int MinSignalCount        { get; set; } = 3;
}
