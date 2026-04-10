using GoldScalpingBot.Models;

namespace GoldScalpingBot.Indicators;

public class SupportResistance
{
    private readonly int _lookback;
    private readonly double _tolerance;

    public List<double> Supports   { get; } = new();
    public List<double> Resistances{ get; } = new();

    // GOLD'un önemli psikolojik seviyeleri
    private static readonly double[] PsychologicalLevels =
        Enumerable.Range(17, 20).Select(i => i * 100.0).ToArray(); // 1700-3600

    public SupportResistance(int lookback = 50, double tolerance = 5.0)
    {
        _lookback  = lookback;
        _tolerance = tolerance;
    }

    public void Update(CandleData[] candles)
    {
        if (candles.Length < _lookback) return;

        Supports.Clear();
        Resistances.Clear();

        var recent = candles.TakeLast(_lookback).ToArray();

        // Swing highs and lows
        for (int i = 2; i < recent.Length - 2; i++)
        {
            // Swing high
            if (recent[i].High > recent[i-1].High && recent[i].High > recent[i-2].High &&
                recent[i].High > recent[i+1].High && recent[i].High > recent[i+2].High)
            {
                AddLevel(Resistances, recent[i].High);
            }

            // Swing low
            if (recent[i].Low < recent[i-1].Low && recent[i].Low < recent[i-2].Low &&
                recent[i].Low < recent[i+1].Low && recent[i].Low < recent[i+2].Low)
            {
                AddLevel(Supports, recent[i].Low);
            }
        }

        // Add psychological levels near current price
        if (recent.Length > 0)
        {
            var currentPrice = recent[^1].Close;
            foreach (var level in PsychologicalLevels)
            {
                if (Math.Abs(level - currentPrice) < 200)
                {
                    if (level < currentPrice) AddLevel(Supports, level);
                    else                       AddLevel(Resistances, level);
                }
            }
        }

        Supports.Sort();
        Resistances.Sort();
    }

    public double? NearestSupport(double price)
    {
        var candidates = Supports.Where(s => s < price).ToArray();
        return candidates.Length > 0 ? candidates[^1] : null;
    }

    public double? NearestResistance(double price)
    {
        var candidates = Resistances.Where(r => r > price).ToArray();
        return candidates.Length > 0 ? candidates[0] : null;
    }

    public bool IsNearLevel(double price, double tolerance = 0)
    {
        var tol = tolerance > 0 ? tolerance : _tolerance;
        return Supports.Any(s   => Math.Abs(price - s) < tol) ||
               Resistances.Any(r => Math.Abs(price - r) < tol);
    }

    private void AddLevel(List<double> list, double level)
    {
        if (!list.Any(l => Math.Abs(l - level) < _tolerance))
            list.Add(level);
    }
}
