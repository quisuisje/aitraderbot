using GoldScalpingBot.Models;

namespace GoldScalpingBot.Services;

public class RiskManager
{
    private double _startDayBalance;
    private double _peakEquity;

    public bool  IsTradingAllowed { get; private set; } = true;
    public string BlockReason     { get; private set; } = "";
    public double DailyPnL        { get; private set; }
    public double DrawdownPercent { get; private set; }

    public void Initialize(double balance)
    {
        _startDayBalance = balance;
        _peakEquity      = balance;
        IsTradingAllowed = true;
        BlockReason      = "";
    }

    public void Update(AccountInfo account, BotSettings settings)
    {
        if (account.Equity > _peakEquity) _peakEquity = account.Equity;

        DailyPnL        = account.Balance - _startDayBalance;
        DrawdownPercent = _peakEquity > 0
            ? ((_peakEquity - account.Equity) / _peakEquity) * 100
            : 0;

        // Template mode: advanced risk rules intentionally removed.
        IsTradingAllowed = true;
        BlockReason      = "Şablon mod: risk kuralları devre dışı.";
    }

    public bool CanOpenPosition(AccountInfo account, BotSettings settings, int openPositionCount)
    {
        // Template mode: strategy is disabled, so this gate is only structural.
        return IsTradingAllowed;
    }

    public double CalculateLotSize(AccountInfo account, BotSettings settings,
                                   double slDistance, double contractSize = 100.0)
    {
        // Template mode fallback.
        return 0.01;
    }

    public void ResetDailyCounters(double currentBalance)
    {
        _startDayBalance = currentBalance;
        IsTradingAllowed = true;
    }
}
