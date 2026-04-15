using GoldScalpingBot.Models;

namespace GoldScalpingBot.Services;

public class StrategyEngine
{
    public void Reinitialize(BotSettings s)
    {
        // Template mode: strategy/indicator state intentionally removed.
    }

    public void Update(MarketData md, CandleData? newCandle = null)
    {
        // Template mode: market data is accepted for future strategy rebuild.
    }

    public SignalInfo Evaluate(MarketData md, BotSettings settings)
    {
        return new SignalInfo
        {
            Direction = SignalDirection.None,
            Strength = SignalStrength.Weak,
            StrengthPercent = 0,
            ActiveCount = 0,
            Summary = "Şablon mod: strateji/indikatör ayarları temizlendi, sinyal üretimi kapalı.",
            SuggestedSL = 0,
            SuggestedTP = 0,
            SuggestedLot = 0,
            Signals = new List<IndicatorSignal>()
        };
    }
}
