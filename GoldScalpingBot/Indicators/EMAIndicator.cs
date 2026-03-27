namespace GoldScalpingBot.Indicators;

public class EMAIndicator
{
    private readonly double _multiplier;
    private bool            _initialized;

    public double Value    { get; private set; }
    public int    Period   { get; }
    public bool   IsReady  { get; private set; }

    private readonly Queue<double> _seedPrices = new();

    public EMAIndicator(int period)
    {
        Period      = period;
        _multiplier = 2.0 / (period + 1);
    }

    public void Update(double price)
    {
        if (!_initialized)
        {
            _seedPrices.Enqueue(price);
            if (_seedPrices.Count >= Period)
            {
                Value        = _seedPrices.Average();
                _initialized = true;
                IsReady      = true;
            }
            return;
        }
        Value   = price * _multiplier + Value * (1 - _multiplier);
        IsReady = true;
    }

    public static int CrossDirection(EMAIndicator fast, EMAIndicator slow,
                                     double fastPrev, double slowPrev)
    {
        bool wasFastAbove = fastPrev > slowPrev;
        bool isFastAbove  = fast.Value > slow.Value;
        if (!wasFastAbove && isFastAbove) return  1; // Golden cross
        if (wasFastAbove  && !isFastAbove) return -1; // Death cross
        return 0;
    }
}
