namespace GoldScalpingBot.Indicators;

public class ATRIndicator
{
    private readonly int _period;
    private double _prevClose;
    private double _atr;
    private int    _count;

    public double Value   { get; private set; }
    public bool   IsReady { get; private set; }

    public ATRIndicator(int period = 14) => _period = period;

    public void Update(double high, double low, double close)
    {
        double tr;
        if (_count == 0)
        {
            tr = high - low;
        }
        else
        {
            tr = Math.Max(high - low,
                 Math.Max(Math.Abs(high - _prevClose),
                          Math.Abs(low  - _prevClose)));
        }

        if (_count < _period)
        {
            _atr += tr;
            if (_count == _period - 1)
            {
                Value   = _atr / _period;
                IsReady = true;
            }
        }
        else
        {
            Value = (_atr * (_period - 1) + tr) / _period;
        }

        _atr       = Value;
        _prevClose = close;
        _count++;
    }

    /// <summary>GOLD için ATR bazlı SL ve TP hesapla</summary>
    public (double SL, double TP) CalculateSLTP(double slMultiplier = 1.5, double tpMultiplier = 3.0,
                                                 double minSlPips = 15, double maxSlPips = 50)
    {
        if (!IsReady) return (minSlPips, minSlPips * 2);

        // GOLD için 1 pip = $0.1 (100 pips = $1)
        var slRaw = Value * slMultiplier;
        var sl    = Math.Clamp(slRaw, minSlPips * 0.1, maxSlPips * 0.1);
        var tp    = sl * (tpMultiplier / slMultiplier);
        return (Math.Round(sl, 2), Math.Round(tp, 2));
    }
}
