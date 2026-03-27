namespace GoldScalpingBot.Indicators;

public class RSIIndicator
{
    private readonly int _period;
    private double _avgGain;
    private double _avgLoss;
    private double _prevClose;
    private int    _count;

    public double Value       { get; private set; }
    public bool   IsReady     { get; private set; }
    public bool   IsOverbought(double level = 65.0) => Value >= level;
    public bool   IsOversold  (double level = 35.0) => Value <= level;
    public bool   IsNeutral   (double ob = 65.0, double os = 35.0) => !IsOverbought(ob) && !IsOversold(os);

    // Divergence tracking
    private readonly Queue<(double Price, double RSI)> _history = new();
    private const int DivergenceWindow = 10;

    public RSIIndicator(int period = 14) => _period = period;

    public void Update(double close)
    {
        if (_count == 0) { _prevClose = close; _count++; return; }

        var change = close - _prevClose;
        var gain   = change > 0 ? change : 0;
        var loss   = change < 0 ? -change : 0;

        if (_count <= _period)
        {
            _avgGain += gain;
            _avgLoss += loss;
            if (_count == _period)
            {
                _avgGain /= _period;
                _avgLoss /= _period;
                Value     = _avgLoss == 0 ? 100 : 100 - 100 / (1 + _avgGain / _avgLoss);
                IsReady   = true;
            }
        }
        else
        {
            _avgGain = (_avgGain * (_period - 1) + gain) / _period;
            _avgLoss = (_avgLoss * (_period - 1) + loss) / _period;
            Value    = _avgLoss == 0 ? 100 : 100 - 100 / (1 + _avgGain / _avgLoss);
        }

        _history.Enqueue((close, Value));
        if (_history.Count > DivergenceWindow) _history.Dequeue();

        _prevClose = close;
        _count++;
    }

    /// <summary>Bullish divergence: fiyat düşerken RSI yükseliyorsa +1, bearish -1, yok 0</summary>
    public int DivergenceSignal()
    {
        if (_history.Count < DivergenceWindow) return 0;
        var arr = _history.ToArray();

        var firstPrice = arr[0].Price; var lastPrice = arr[^1].Price;
        var firstRsi   = arr[0].RSI;   var lastRsi   = arr[^1].RSI;

        if (lastPrice < firstPrice && lastRsi > firstRsi) return  1; // Bullish divergence
        if (lastPrice > firstPrice && lastRsi < firstRsi) return -1; // Bearish divergence
        return 0;
    }
}
