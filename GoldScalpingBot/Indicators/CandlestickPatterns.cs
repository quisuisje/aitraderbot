using GoldScalpingBot.Models;

namespace GoldScalpingBot.Indicators;

public enum CandlePattern
{
    None,
    BullishPinBar,
    BearishPinBar,
    BullishEngulfing,
    BearishEngulfing,
    Doji,
    MorningStar,
    EveningStar,
    Hammer,
    ShootingStar,
    BullishHarami,
    BearishHarami
}

public static class CandlestickPatterns
{
    private const double DojiBodyRatio      = 0.1;
    private const double PinBarShadowRatio  = 2.5;
    private const double HammerBodyRatio    = 0.3;

    public static CandlePattern Detect(CandleData[] candles)
    {
        if (candles.Length == 0) return CandlePattern.None;
        var c = candles[^1]; // Current candle

        if (candles.Length >= 1)
        {
            if (IsDoji(c))           return CandlePattern.Doji;
            if (IsBullishPinBar(c))  return CandlePattern.BullishPinBar;
            if (IsBearishPinBar(c))  return CandlePattern.BearishPinBar;
            if (IsHammer(c))         return CandlePattern.Hammer;
            if (IsShootingStar(c))   return CandlePattern.ShootingStar;
        }

        if (candles.Length >= 2)
        {
            var prev = candles[^2];
            if (IsBullishEngulfing(prev, c)) return CandlePattern.BullishEngulfing;
            if (IsBearishEngulfing(prev, c)) return CandlePattern.BearishEngulfing;
            if (IsBullishHarami(prev, c))    return CandlePattern.BullishHarami;
            if (IsBearishHarami(prev, c))    return CandlePattern.BearishHarami;
        }

        if (candles.Length >= 3)
        {
            var c1 = candles[^3]; var c2 = candles[^2];
            if (IsMorningStar(c1, c2, c)) return CandlePattern.MorningStar;
            if (IsEveningStar(c1, c2, c)) return CandlePattern.EveningStar;
        }

        return CandlePattern.None;
    }

    public static bool IsBullish(CandlePattern p) => p is
        CandlePattern.BullishPinBar or CandlePattern.BullishEngulfing or
        CandlePattern.MorningStar   or CandlePattern.Hammer           or
        CandlePattern.BullishHarami;

    public static bool IsBearish(CandlePattern p) => p is
        CandlePattern.BearishPinBar or CandlePattern.BearishEngulfing or
        CandlePattern.EveningStar   or CandlePattern.ShootingStar     or
        CandlePattern.BearishHarami;

    private static bool IsDoji(CandleData c)
        => c.Range > 0 && c.Body / c.Range < DojiBodyRatio;

    private static bool IsBullishPinBar(CandleData c)
        => c.LowerShadow > c.Body * PinBarShadowRatio && c.UpperShadow < c.Body;

    private static bool IsBearishPinBar(CandleData c)
        => c.UpperShadow > c.Body * PinBarShadowRatio && c.LowerShadow < c.Body;

    private static bool IsHammer(CandleData c)
        => c.IsBullish && c.LowerShadow > c.Body * 2 && c.UpperShadow < c.Body * 0.3;

    private static bool IsShootingStar(CandleData c)
        => c.IsBearish && c.UpperShadow > c.Body * 2 && c.LowerShadow < c.Body * 0.3;

    private static bool IsBullishEngulfing(CandleData prev, CandleData curr)
        => prev.IsBearish && curr.IsBullish &&
           curr.Open  < prev.Close &&
           curr.Close > prev.Open;

    private static bool IsBearishEngulfing(CandleData prev, CandleData curr)
        => prev.IsBullish && curr.IsBearish &&
           curr.Open  > prev.Close &&
           curr.Close < prev.Open;

    private static bool IsBullishHarami(CandleData prev, CandleData curr)
        => prev.IsBearish && curr.IsBullish &&
           curr.Open > prev.Close && curr.Close < prev.Open &&
           curr.Body < prev.Body * 0.5;

    private static bool IsBearishHarami(CandleData prev, CandleData curr)
        => prev.IsBullish && curr.IsBearish &&
           curr.Open < prev.Close && curr.Close > prev.Open &&
           curr.Body < prev.Body * 0.5;

    private static bool IsMorningStar(CandleData c1, CandleData c2, CandleData c3)
        => c1.IsBearish && IsDoji(c2) && c3.IsBullish &&
           c2.Close < c1.Close && c3.Close > (c1.Open + c1.Close) / 2;

    private static bool IsEveningStar(CandleData c1, CandleData c2, CandleData c3)
        => c1.IsBullish && IsDoji(c2) && c3.IsBearish &&
           c2.Close > c1.Close && c3.Close < (c1.Open + c1.Close) / 2;
}
