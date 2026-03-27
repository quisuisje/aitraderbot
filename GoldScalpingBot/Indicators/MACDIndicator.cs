namespace GoldScalpingBot.Indicators;

public class MACDIndicator
{
    private readonly EMAIndicator _emaFast;
    private readonly EMAIndicator _emaSlow;
    private readonly EMAIndicator _emaSignal;

    public double MainLine   { get; private set; }
    public double SignalLine { get; private set; }
    public double Histogram  { get; private set; }
    public bool   IsReady    { get; private set; }

    private double _prevHistogram;

    public MACDIndicator(int fastPeriod = 12, int slowPeriod = 26, int signalPeriod = 9)
    {
        _emaFast   = new EMAIndicator(fastPeriod);
        _emaSlow   = new EMAIndicator(slowPeriod);
        _emaSignal = new EMAIndicator(signalPeriod);
    }

    public void Update(double price)
    {
        _emaFast.Update(price);
        _emaSlow.Update(price);

        if (!_emaFast.IsReady || !_emaSlow.IsReady) return;

        _prevHistogram = Histogram;
        MainLine       = _emaFast.Value - _emaSlow.Value;

        _emaSignal.Update(MainLine);
        if (!_emaSignal.IsReady) return;

        SignalLine = _emaSignal.Value;
        Histogram  = MainLine - SignalLine;
        IsReady    = true;
    }

    /// <summary>+1 bullish cross, -1 bearish cross, 0 none</summary>
    public int CrossDirection()
    {
        if (!IsReady) return 0;
        if (_prevHistogram <= 0 && Histogram > 0) return  1;
        if (_prevHistogram >= 0 && Histogram < 0) return -1;
        return 0;
    }

    public bool IsHistogramGrowing   => Histogram > _prevHistogram;
    public bool IsHistogramShrinking => Histogram < _prevHistogram;
    public bool IsBullish            => MainLine > SignalLine;
    public bool IsBearish            => MainLine < SignalLine;
}
