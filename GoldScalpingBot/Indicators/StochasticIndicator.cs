namespace GoldScalpingBot.Indicators;

public class StochasticIndicator
{
    private readonly int _kPeriod;
    private readonly int _dPeriod;
    private readonly Queue<double> _highs  = new();
    private readonly Queue<double> _lows   = new();
    private readonly Queue<double> _kValues = new();

    public double K { get; private set; }
    public double D { get; private set; }
    public bool IsReady { get; private set; }

    private double _prevK;
    private double _prevD;

    public StochasticIndicator(int kPeriod = 5, int dPeriod = 3)
    {
        _kPeriod = kPeriod;
        _dPeriod = dPeriod;
    }

    public void Update(double high, double low, double close)
    {
        _highs.Enqueue(high);
        _lows.Enqueue(low);
        if (_highs.Count > _kPeriod) { _highs.Dequeue(); _lows.Dequeue(); }
        if (_highs.Count < _kPeriod) return;

        var highestHigh = _highs.Max();
        var lowestLow   = _lows.Min();
        var range       = highestHigh - lowestLow;

        _prevK = K;
        _prevD = D;
        K      = range == 0 ? 50 : (close - lowestLow) / range * 100;

        _kValues.Enqueue(K);
        if (_kValues.Count > _dPeriod) _kValues.Dequeue();
        if (_kValues.Count < _dPeriod) return;

        D       = _kValues.Average();
        IsReady = true;
    }

    /// <summary>+1 bullish cross, -1 bearish cross, 0 none</summary>
    public int CrossDirection()
    {
        if (!IsReady) return 0;
        if (_prevK <= _prevD && K > D) return  1;
        if (_prevK >= _prevD && K < D) return -1;
        return 0;
    }

    public bool IsOverbought(double level = 80.0) => K >= level && D >= level;
    public bool IsOversold  (double level = 20.0) => K <= level && D <= level;
}
