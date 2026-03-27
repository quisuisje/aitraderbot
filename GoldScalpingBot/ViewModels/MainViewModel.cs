using System.Collections.ObjectModel;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using GoldScalpingBot.Models;
using GoldScalpingBot.Services;
using Serilog;

namespace GoldScalpingBot.ViewModels;

public enum BotState { Stopped, Running, Paused, Error }

public partial class MainViewModel : BaseViewModel
{
    private readonly TcpBridgeService _tcp;
    private readonly StrategyEngine   _strategy;
    private readonly RiskManager      _risk;
    private readonly DatabaseService  _db;
    private readonly SessionFilter    _session;
    private readonly NewsFilter       _news;
    private readonly ConfigService    _config;

    public SettingsViewModel Settings { get; }
    public LogViewModel       Logs    { get; }

    // ── Observable Properties ──────────────────────────────────────────────

    [ObservableProperty] private double    _currentPrice;
    [ObservableProperty] private double    _bidPrice;
    [ObservableProperty] private double    _askPrice;
    [ObservableProperty] private double    _spread;
    [ObservableProperty] private double    _balance;
    [ObservableProperty] private double    _equity;
    [ObservableProperty] private double    _margin;
    [ObservableProperty] private double    _freeMargin;
    [ObservableProperty] private double    _dailyPnL;
    [ObservableProperty] private double    _weeklyPnL;
    [ObservableProperty] private double    _monthlyPnL;
    [ObservableProperty] private BotState  _botState   = BotState.Stopped;
    [ObservableProperty] private string    _botStateText = "DURDURULDU";
    [ObservableProperty] private string    _connectionStatus = "Bağlı Değil";
    [ObservableProperty] private bool      _isConnected;
    [ObservableProperty] private string    _sessionName    = "—";
    [ObservableProperty] private string    _newsWarning    = "";
    [ObservableProperty] private bool      _hasNewsWarning;
    [ObservableProperty] private string    _signalSummary  = "Sinyal Yok";
    [ObservableProperty] private double    _signalStrength;
    [ObservableProperty] private string    _signalDirectionText = "—";
    [ObservableProperty] private string    _riskStatusText = "";
    [ObservableProperty] private bool      _isRiskBlocked;
    [ObservableProperty] private int       _openPositionCount;
    [ObservableProperty] private TradingStats? _stats;
    [ObservableProperty] private string    _lastUpdateTime = "—";
    [ObservableProperty] private double    _atrValue;
    [ObservableProperty] private double    _rsiValue;

    public ObservableCollection<TradePosition>   Positions      { get; } = new();
    public ObservableCollection<IndicatorSignal> ActiveSignals  { get; } = new();

    // ── Constructor ────────────────────────────────────────────────────────

    public MainViewModel(TcpBridgeService tcp, StrategyEngine strategy,
                         RiskManager risk, DatabaseService db,
                         SessionFilter session, NewsFilter news,
                         ConfigService config,
                         SettingsViewModel settingsVm, LogViewModel logVm)
    {
        _tcp      = tcp;
        _strategy = strategy;
        _risk     = risk;
        _db       = db;
        _session  = session;
        _news     = news;
        _config   = config;
        Settings  = settingsVm;
        Logs      = logVm;

        WireEvents();
        _ = InitializeAsync();
        _ = SessionTimerAsync();
    }

    private void WireEvents()
    {
        _tcp.OnMarketData       += OnMarketData;
        _tcp.OnAccountUpdate    += OnAccountUpdate;
        _tcp.OnPositionsUpdate  += OnPositionsUpdate;
        _tcp.OnConnected        += addr => App.Current.Dispatcher.Invoke(() => {
            IsConnected      = true;
            ConnectionStatus = $"Bağlı: {addr}";
            Logs.Add(LogLevel.Info, $"MT5 bağlandı: {addr}", "TCP");
        });
        _tcp.OnDisconnected += () => App.Current.Dispatcher.Invoke(() => {
            IsConnected      = false;
            ConnectionStatus = "Bağlantı Kesildi";
            Logs.Add(LogLevel.Warning, "MT5 bağlantısı kesildi", "TCP");
        });
        _tcp.OnLog   += msg => Logs.Add(LogLevel.Info, msg, "TCP");
        _tcp.OnError += err => Logs.Add(LogLevel.Error, err, "TCP");
    }

    private async Task InitializeAsync()
    {
        var s = Settings.CurrentSettings;
        await _tcp.StartAsync(s.TcpHost, s.TcpPort);
        _strategy.Reinitialize(s);
        _stats = await _db.ComputeStatsAsync();
        if (_stats != null)
        {
            DailyPnL   = _stats.DailyProfit;
            WeeklyPnL  = _stats.WeeklyProfit;
            MonthlyPnL = _stats.MonthlyProfit;
        }
        Logs.Add(LogLevel.Info, "Uygulama başlatıldı. MT5 EA bağlantısı bekleniyor...", "App");
    }

    private async Task SessionTimerAsync()
    {
        while (true)
        {
            await Task.Delay(10_000);
            App.Current.Dispatcher.Invoke(() =>
            {
                SessionName = _session.GetSessionName();
                var warn = _news.GetNewsWarning(Settings.CurrentSettings);
                NewsWarning    = warn;
                HasNewsWarning = !string.IsNullOrEmpty(warn);
            });
        }
    }

    // ── Event Handlers ─────────────────────────────────────────────────────

    private void OnMarketData(MarketData md)
    {
        App.Current.Dispatcher.Invoke(async () =>
        {
            BidPrice     = md.Bid;
            AskPrice     = md.Ask;
            CurrentPrice = md.MidPrice;
            Spread       = md.Spread;
            AtrValue     = md.ATR;
            RsiValue     = md.RSI;
            LastUpdateTime = DateTime.Now.ToString("HH:mm:ss.fff");

            if (BotState != BotState.Running) return;

            _strategy.Update(md);
            var signal = _strategy.Evaluate(md, Settings.CurrentSettings);

            App.Current.Dispatcher.Invoke(() =>
            {
                SignalSummary   = signal.Summary;
                SignalStrength  = signal.StrengthPercent;
                SignalDirectionText = signal.Direction == SignalDirection.Buy ? "BUY ▲"
                                   : signal.Direction == SignalDirection.Sell ? "SELL ▼" : "—";

                ActiveSignals.Clear();
                foreach (var s in signal.Signals.Where(s => s.IsActive))
                    ActiveSignals.Add(s);
            });

            if (!signal.IsValid || signal.Direction == SignalDirection.None) return;
            if (!_risk.IsTradingAllowed) return;
            if (!_session.IsTradingAllowed(Settings.CurrentSettings)) return;
            if (_news.IsNewsTime(Settings.CurrentSettings)) return;
            if (!_risk.CanOpenPosition(new AccountInfo { Balance = Balance, Equity = Equity,
                    Margin = Margin, FreeMargin = FreeMargin },
                    Settings.CurrentSettings, OpenPositionCount)) return;

            // Send trade command
            var s2 = Settings.CurrentSettings;
            var (sl, tp) = (signal.SuggestedSL, signal.SuggestedTP);
            var price    = CurrentPrice;
            string comment = $"GSB|{signal.ActiveCount}sig|{signal.StrengthPercent:F0}%";

            if (signal.Direction == SignalDirection.Buy)
            {
                double actualSL = price - sl;
                double actualTP = price + tp;
                await _tcp.SendBuyAsync(signal.SuggestedLot > 0 ? signal.SuggestedLot : s2.FixedLotSize,
                                        actualSL, actualTP, comment);
                Logs.Add(LogLevel.Trade,
                    $"BUY emri gönderildi @ {price:F2} | SL:{actualSL:F2} TP:{actualTP:F2}", "Strategy");
            }
            else
            {
                double actualSL = price + sl;
                double actualTP = price - tp;
                await _tcp.SendSellAsync(signal.SuggestedLot > 0 ? signal.SuggestedLot : s2.FixedLotSize,
                                         actualSL, actualTP, comment);
                Logs.Add(LogLevel.Trade,
                    $"SELL emri gönderildi @ {price:F2} | SL:{actualSL:F2} TP:{actualTP:F2}", "Strategy");
            }
        });
    }

    private void OnAccountUpdate(AccountInfo acc)
    {
        App.Current.Dispatcher.Invoke(() =>
        {
            Balance    = acc.Balance;
            Equity     = acc.Equity;
            Margin     = acc.Margin;
            FreeMargin = acc.FreeMargin;

            _risk.Update(acc, Settings.CurrentSettings);
            IsRiskBlocked   = !_risk.IsTradingAllowed;
            RiskStatusText  = _risk.BlockReason;
            DailyPnL        = _risk.DailyPnL;
        });
        _ = _db.RecordEquityAsync(acc.Equity, acc.Balance);
    }

    private void OnPositionsUpdate(List<TradePosition> positions)
    {
        App.Current.Dispatcher.Invoke(() =>
        {
            Positions.Clear();
            foreach (var p in positions) Positions.Add(p);
            OpenPositionCount = positions.Count;

            // Breakeven check
            if (Settings.CurrentSettings.UseBreakeven)
            {
                foreach (var pos in positions.Where(p => !p.BreakevenSet))
                {
                    var priceDiff = pos.Direction == TradeDirection.Buy
                        ? pos.CurrentPrice - pos.OpenPrice
                        : pos.OpenPrice - pos.CurrentPrice;
                    var tpDiff = pos.Direction == TradeDirection.Buy
                        ? pos.TakeProfit - pos.OpenPrice
                        : pos.OpenPrice - pos.TakeProfit;

                    if (tpDiff > 0 && priceDiff / tpDiff >= Settings.CurrentSettings.BreakevenTriggerPct / 100)
                    {
                        _ = _tcp.SendModifyAsync(pos.Ticket, pos.OpenPrice, pos.TakeProfit);
                        Logs.Add(LogLevel.Trade, $"Breakeven set: Ticket #{pos.Ticket}", "Risk");
                    }
                }
            }
        });
    }

    // ── Commands ───────────────────────────────────────────────────────────

    [RelayCommand]
    private void StartBot()
    {
        if (!IsConnected)
        {
            Logs.Add(LogLevel.Warning, "MT5 bağlı değil, bot başlatılamaz", "Bot");
            return;
        }
        _risk.Initialize(Balance);
        _strategy.Reinitialize(Settings.CurrentSettings);
        BotState     = BotState.Running;
        BotStateText = "ÇALIŞIYOR";
        Logs.Add(LogLevel.Info, "Bot başlatıldı — GOLD scalping aktif", "Bot");
    }

    [RelayCommand]
    private void StopBot()
    {
        BotState     = BotState.Stopped;
        BotStateText = "DURDURULDU";
        Logs.Add(LogLevel.Info, "Bot durduruldu", "Bot");
    }

    [RelayCommand]
    private async Task EmergencyCloseAsync()
    {
        BotState     = BotState.Stopped;
        BotStateText = "DURDURULDU";
        await _tcp.SendCloseAllAsync();
        Logs.Add(LogLevel.Warning, "ACİL KAPAT — Tüm pozisyonlar kapatılıyor!", "Bot");
    }

    [RelayCommand]
    private async Task ClosePositionAsync(TradePosition pos)
    {
        await _tcp.SendCloseAsync(pos.Ticket);
        Logs.Add(LogLevel.Trade, $"Pozisyon kapatma: Ticket #{pos.Ticket}", "Manual");
    }

    [RelayCommand]
    private async Task RefreshStatsAsync()
    {
        _stats     = await _db.ComputeStatsAsync();
        if (_stats != null)
        {
            DailyPnL   = _stats.DailyProfit;
            WeeklyPnL  = _stats.WeeklyProfit;
            MonthlyPnL = _stats.MonthlyProfit;
        }
    }

    [RelayCommand]
    private void SaveSettings()
    {
        _config.Save(Settings.CurrentSettings);
        _strategy.Reinitialize(Settings.CurrentSettings);
        Logs.Add(LogLevel.Info, "Ayarlar kaydedildi ve uygulandı", "Config");
    }
}
