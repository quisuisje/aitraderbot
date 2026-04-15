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

    // Risk
    [ObservableProperty] private double _dailyLossLimitPct  = 3.0;
    [ObservableProperty] private double _drawdownLimitPct   = 5.0;

    // Features
    [ObservableProperty] private bool   _useBreakeven       = true;
    [ObservableProperty] private double _breakevenTrigger   = 50;

    // Sessions
    [ObservableProperty] private bool _useLondonSession     = true;
    [ObservableProperty] private bool _useNewYorkSession    = true;
    [ObservableProperty] private bool _useAsiaSession       = false;

    // News
    [ObservableProperty] private bool _useNewsFilter        = true;
    [ObservableProperty] private int  _newsFilterMinutes    = 30;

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
        DailyLossLimitPct = s.DailyLossLimitPct;
        DrawdownLimitPct  = s.DrawdownLimitPct;
        UseBreakeven      = s.UseBreakeven;
        BreakevenTrigger  = s.BreakevenTriggerPct;
        UseLondonSession  = s.UseLondonSession;
        UseNewYorkSession = s.UseNewYorkSession;
        UseAsiaSession    = s.UseAsiaSession;
        UseNewsFilter     = s.UseNewsFilter;
        NewsFilterMinutes = s.NewsFilterMinutes;
    }

    public BotSettings BuildSettings()
    {
        CurrentSettings = new BotSettings
        {
            TcpHost             = TcpHost,
            TcpPort             = TcpPort,
            PrimaryTimeframe    = PrimaryTimeframe,
            LotMode             = LotMode,
            FixedLotSize        = FixedLotSize,
            RiskPercent         = RiskPercent,
            MaxOpenPositions    = MaxOpenPositions,
            DailyLossLimitPct   = DailyLossLimitPct,
            DrawdownLimitPct    = DrawdownLimitPct,
            UseBreakeven        = UseBreakeven,
            BreakevenTriggerPct = BreakevenTrigger,
            UseLondonSession    = UseLondonSession,
            UseNewYorkSession   = UseNewYorkSession,
            UseAsiaSession      = UseAsiaSession,
            UseNewsFilter       = UseNewsFilter,
            NewsFilterMinutes   = NewsFilterMinutes,
        };
        return CurrentSettings;
    }
}
