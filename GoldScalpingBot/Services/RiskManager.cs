using GoldScalpingBot.Models;

namespace GoldScalpingBot.Services;

public class RiskManager
{
    private double _startDayBalance;
    private double _peakEquity;
    private bool   _dailyLimitHit;
    private bool   _drawdownLimitHit;

    public bool  IsTradingAllowed   { get; private set; } = true;
    public string BlockReason       { get; private set; } = "";
    public double DailyPnL          { get; private set; }
    public double DrawdownPercent   { get; private set; }

    public void Initialize(double balance)
    {
        _startDayBalance = balance;
        _peakEquity      = balance;
        _dailyLimitHit   = false;
        _drawdownLimitHit= false;
        IsTradingAllowed = true;
    }

    public void Update(AccountInfo account, BotSettings settings)
    {
        if (account.Equity > _peakEquity) _peakEquity = account.Equity;

        DailyPnL        = account.Balance - _startDayBalance;
        DrawdownPercent = _peakEquity > 0
            ? ((_peakEquity - account.Equity) / _peakEquity) * 100
            : 0;

        var dailyLossPct   = -DailyPnL / _startDayBalance * 100;
        _dailyLimitHit     = dailyLossPct   >= settings.DailyLossLimitPct;
        _drawdownLimitHit  = DrawdownPercent >= settings.DrawdownLimitPct;

        if (_dailyLimitHit)
        {
            IsTradingAllowed = false;
            BlockReason      = $"Günlük zarar limiti aşıldı: {dailyLossPct:F1}%";
        }
        else if (_drawdownLimitHit)
        {
            IsTradingAllowed = false;
            BlockReason      = $"Drawdown limiti aşıldı: {DrawdownPercent:F1}%";
        }
        else
        {
            IsTradingAllowed = true;
            BlockReason      = "";
        }
    }

    public bool CanOpenPosition(AccountInfo account, BotSettings settings, int openPositionCount)
    {
        if (!IsTradingAllowed) return false;
        if (openPositionCount >= settings.MaxOpenPositions) return false;
        if (account.FreeMargin < account.Balance * 0.1) return false; // Margin koruma
        return true;
    }

    /// <summary>Hesaba ve riske göre lot büyüklüğü hesapla</summary>
    public double CalculateLotSize(AccountInfo account, BotSettings settings,
                                   double slDistance, double contractSize = 100.0)
    {
        if (settings.LotMode == LotMode.Fixed)
            return settings.FixedLotSize;

        // Risk bazlı: RiskAmount = Balance * RiskPercent / 100
        // Lot = RiskAmount / (SL pips * pip value)
        // GOLD: 1 pip = 0.1 USD, 1 lot = 100 oz
        var riskAmount = account.Balance * settings.RiskPercent / 100;
        var pipValue   = contractSize * 0.01; // XAUUSD için pip değeri
        var lot        = riskAmount / (slDistance * pipValue);
        return Math.Max(0.01, Math.Round(lot, 2));
    }

    public void ResetDailyCounters(double currentBalance)
    {
        _startDayBalance = currentBalance;
        _dailyLimitHit   = false;
        _drawdownLimitHit= false;
        if (DrawdownPercent < 1) IsTradingAllowed = true;
    }
}
