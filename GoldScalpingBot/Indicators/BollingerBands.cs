namespace GoldScalpingBot.Indicators;

public class BollingerBands
{
    private readonly int    _period;
    private readonly double _deviation;
    private readonly Queue<double> _prices = new();

    public double Upper  { get; private set; }
    public double Middle { get; private set; }
    public double Lower  { get; private set; }
    public double Width  => Upper - Lower;
    public bool   IsSqueezing { get; private set; }

    // Historical band widths for squeeze detection
    private readonly Queue<double> _widthHistory = new();
    private const int WidthHistorySize = 50;

    public BollingerBands(int period = 20, double deviation = 2.0)
    {
        _period    = period;
        _deviation = deviation;
    }

    public void Update(double price)
    {
        _prices.Enqueue(price);
        if (_prices.Count > _period) _prices.Dequeue();

        if (_prices.Count < _period) return;

        var arr = _prices.ToArray();
        Middle   = arr.Average();
        var stdDev = Math.Sqrt(arr.Average(p => Math.Pow(p - Middle, 2)));
        Upper    = Middle + _deviation * stdDev;
        Lower    = Middle - _deviation * stdDev;

        _widthHistory.Enqueue(Width);
        if (_widthHistory.Count > WidthHistorySize) _widthHistory.Dequeue();

        // Squeeze: current width is in bottom 25% of recent history
        if (_widthHistory.Count >= 10)
        {
            var sorted = _widthHistory.OrderBy(w => w).ToArray();
            var threshold = sorted[(int)(sorted.Length * 0.25)];
            IsSqueezing = Width <= threshold;
        }
    }

    public bool IsPriceAboveUpper(double price) => price > Upper;
    public bool IsPriceBelowLower(double price) => price < Lower;
    public bool IsPriceNearMiddle(double price, double tolerance = 0.5)
        => Math.Abs(price - Middle) < Width * tolerance / 2;

    /// <summary>Breakout yönü: +1 yukarı, -1 aşağı, 0 yok</summary>
    public int BreakoutDirection(double prevPrice, double currentPrice)
    {
        if (prevPrice <= Upper && currentPrice > Upper) return  1;
        if (prevPrice >= Lower && currentPrice < Lower) return -1;
        return 0;
    }
}
