using CommunityToolkit.Mvvm.ComponentModel;
using GoldScalpingBot.Models;
using GoldScalpingBot.Services;

namespace GoldScalpingBot.ViewModels;

public partial class SettingsViewModel : BaseViewModel
{
    private readonly ConfigService _config;

    public BotSettings CurrentSettings { get; private set; }

    // Connection
    [ObservableProperty] private string _tcpHost = "127.0.0.1";
    [ObservableProperty] private int    _tcpPort = 9090;

    // Trading
    [ObservableProperty] private Timeframe _primaryTimeframe = Timeframe.M5;
    [ObservableProperty] private LotMode   _lotMode          = LotMode.RiskBased;
    [ObservableProperty] private double    _fixedLotSize     = 0.01;
    [ObservableProperty] private double    _riskPercent      = 1.0;
    [ObservableProperty] private int       _maxOpenPositions = 3;

    // Indicators
    [ObservableProperty] private int    _bollingerPeriod    = 20;
    [ObservableProperty] private double _bollingerDeviation = 2.0;
    [ObservableProperty] private int    _rsiPeriod          = 14;
    [ObservableProperty] private double _rsiOverbought      = 65;
    [ObservableProperty] private double _rsiOversold        = 35;
    [ObservableProperty] private int    _ema9Period         = 9;
    [ObservableProperty] private int    _ema21Period        = 21;
    [ObservableProperty] private int    _ema50Period        = 50;
    [ObservableProperty] private int    _atrPeriod          = 14;
    [ObservableProperty] private double _atrSLMultiplier    = 1.5;
    [ObservableProperty] private double _atrTPMultiplier    = 3.0;

    // Risk
    [ObservableProperty] private double _dailyLossLimitPct  = 3.0;
    [ObservableProperty] private double _drawdownLimitPct   = 5.0;
    [ObservableProperty] private double _minSLPips          = 15;
    [ObservableProperty] private double _maxSLPips          = 50;

    // Features
    [ObservableProperty] private bool   _useBreakeven       = true;
    [ObservableProperty] private double _breakevenTrigger   = 50;
    [ObservableProperty] private bool   _useTrailingStop    = true;
    [ObservableProperty] private bool   _usePartialClose    = true;
    [ObservableProperty] private double _partialClosePct    = 50;

    // Sessions
    [ObservableProperty] private bool _useLondonSession     = true;
    [ObservableProperty] private bool _useNewYorkSession    = true;
    [ObservableProperty] private bool _useAsiaSession       = false;

    // News
    [ObservableProperty] private bool _useNewsFilter        = true;
    [ObservableProperty] private int  _newsFilterMinutes    = 30;

    // Signal
    [ObservableProperty] private int  _minSignalCount       = 3;

    // Combo items
    public IEnumerable<Timeframe> Timeframes => Enum.GetValues<Timeframe>();
    public IEnumerable<LotMode>   LotModes   => Enum.GetValues<LotMode>();

    public SettingsViewModel(ConfigService config)
    {
        _config          = config;
        CurrentSettings  = config.Load();
        LoadFromSettings(CurrentSettings);
    }

    private void LoadFromSettings(BotSettings s)
    {
        TcpHost           = s.TcpHost;
        TcpPort           = s.TcpPort;
        PrimaryTimeframe  = s.PrimaryTimeframe;
        LotMode           = s.LotMode;
        FixedLotSize      = s.FixedLotSize;
        RiskPercent       = s.RiskPercent;
        MaxOpenPositions  = s.MaxOpenPositions;
        BollingerPeriod   = s.BollingerPeriod;
        BollingerDeviation= s.BollingerDeviation;
        RsiPeriod         = s.RSIPeriod;
        RsiOverbought     = s.RSIOverbought;
        RsiOversold       = s.RSIOversold;
        Ema9Period        = s.EMA9Period;
        Ema21Period       = s.EMA21Period;
        Ema50Period       = s.EMA50Period;
        AtrPeriod         = s.ATRPeriod;
        AtrSLMultiplier   = s.ATRSLMultiplier;
        AtrTPMultiplier   = s.ATRTPMultiplier;
        DailyLossLimitPct = s.DailyLossLimitPct;
        DrawdownLimitPct  = s.DrawdownLimitPct;
        MinSLPips         = s.MinSLPips;
        MaxSLPips         = s.MaxSLPips;
        UseBreakeven      = s.UseBreakeven;
        BreakevenTrigger  = s.BreakevenTriggerPct;
        UseTrailingStop   = s.UseTrailingStop;
        UsePartialClose   = s.UsePartialClose;
        PartialClosePct   = s.PartialClosePct;
        UseLondonSession  = s.UseLondonSession;
        UseNewYorkSession = s.UseNewYorkSession;
        UseAsiaSession    = s.UseAsiaSession;
        UseNewsFilter     = s.UseNewsFilter;
        NewsFilterMinutes = s.NewsFilterMinutes;
        MinSignalCount    = s.MinSignalCount;
    }

    public BotSettings BuildSettings()
    {
        CurrentSettings = new BotSettings
        {
            TcpHost           = TcpHost,
            TcpPort           = TcpPort,
            PrimaryTimeframe  = PrimaryTimeframe,
            LotMode           = LotMode,
            FixedLotSize      = FixedLotSize,
            RiskPercent       = RiskPercent,
            MaxOpenPositions  = MaxOpenPositions,
            BollingerPeriod   = BollingerPeriod,
            BollingerDeviation= BollingerDeviation,
            RSIPeriod         = RsiPeriod,
            RSIOverbought     = RsiOverbought,
            RSIOversold       = RsiOversold,
            EMA9Period        = Ema9Period,
            EMA21Period       = Ema21Period,
            EMA50Period       = Ema50Period,
            ATRPeriod         = AtrPeriod,
            ATRSLMultiplier   = AtrSLMultiplier,
            ATRTPMultiplier   = AtrTPMultiplier,
            DailyLossLimitPct = DailyLossLimitPct,
            DrawdownLimitPct  = DrawdownLimitPct,
            MinSLPips         = MinSLPips,
            MaxSLPips         = MaxSLPips,
            UseBreakeven      = UseBreakeven,
            BreakevenTriggerPct = BreakevenTrigger,
            UseTrailingStop   = UseTrailingStop,
            UsePartialClose   = UsePartialClose,
            PartialClosePct   = PartialClosePct,
            UseLondonSession  = UseLondonSession,
            UseNewYorkSession = UseNewYorkSession,
            UseAsiaSession    = UseAsiaSession,
            UseNewsFilter     = UseNewsFilter,
            NewsFilterMinutes = NewsFilterMinutes,
            MinSignalCount    = MinSignalCount,
        };
        return CurrentSettings;
    }
}
