using GoldScalpingBot.Indicators;
using GoldScalpingBot.Models;

namespace GoldScalpingBot.Services;

public class StrategyEngine
{
    private BollingerBands      _bb        = new();
    private EMAIndicator        _ema9      = new(9);
    private EMAIndicator        _ema21     = new(21);
    private EMAIndicator        _ema50     = new(50);
    private RSIIndicator        _rsi       = new(14);
    private MACDIndicator       _macd      = new();
    private StochasticIndicator _stoch     = new();
    private ATRIndicator        _atr       = new(14);
    private VolumeAnalysis      _volume    = new();
    private SupportResistance   _sr        = new();
    private PivotPoints         _pivots    = new();

    private readonly Queue<CandleData>  _candles  = new();
    private const int CandleBuffer = 100;

    private double _prevEma9  = 0;
    private double _prevEma21 = 0;
    private double _prevPrice = 0;

    public void Reinitialize(BotSettings s)
    {
        _bb    = new BollingerBands(s.BollingerPeriod, s.BollingerDeviation);
        _ema9  = new EMAIndicator(s.EMA9Period);
        _ema21 = new EMAIndicator(s.EMA21Period);
        _ema50 = new EMAIndicator(s.EMA50Period);
        _rsi   = new RSIIndicator(s.RSIPeriod);
        _macd  = new MACDIndicator(s.MACDFastPeriod, s.MACDSlowPeriod, s.MACDSignalPeriod);
        _stoch = new StochasticIndicator(s.StochKPeriod, s.StochDPeriod);
        _atr   = new ATRIndicator(s.ATRPeriod);
    }

    public void Update(MarketData md, CandleData? newCandle = null)
    {
        var price = md.MidPrice;

        // If MT5 sends indicator values directly, use them
        if (md.ATR > 0)
        {
            // Trust MT5 calculated values when available
            return;
        }

        _bb.Update(price);
        _prevEma9  = _ema9.Value;
        _prevEma21 = _ema21.Value;
        _ema9.Update(price);
        _ema21.Update(price);
        _ema50.Update(price);
        _rsi.Update(price);
        _macd.Update(price);
        _stoch.Update(md.High, md.Low, md.Close);
        _atr.Update(md.High, md.Low, md.Close);
        _volume.Update(md.Volume);

        if (newCandle != null)
        {
            _candles.Enqueue(newCandle);
            if (_candles.Count > CandleBuffer) _candles.Dequeue();
            _sr.Update(_candles.ToArray());
        }

        _prevPrice = price;
    }

    public SignalInfo Evaluate(MarketData md, BotSettings settings)
    {
        var signals   = new List<IndicatorSignal>();
        var price     = md.MidPrice;

        // Use MT5 values if available, otherwise use local calculations
        var rsiVal    = md.RSI   > 0 ? md.RSI   : _rsi.Value;
        var atrVal    = md.ATR   > 0 ? md.ATR   : _atr.Value;
        var bbUpper   = md.BB_Upper  > 0 ? md.BB_Upper  : _bb.Upper;
        var bbLower   = md.BB_Lower  > 0 ? md.BB_Lower  : _bb.Lower;
        var bbMid     = md.BB_Middle > 0 ? md.BB_Middle : _bb.Middle;
        var ema9Val   = md.EMA9  > 0 ? md.EMA9  : _ema9.Value;
        var ema21Val  = md.EMA21 > 0 ? md.EMA21 : _ema21.Value;
        var ema50Val  = md.EMA50 > 0 ? md.EMA50 : _ema50.Value;
        var macdMain  = md.MACD_Main   != 0 ? md.MACD_Main   : _macd.MainLine;
        var macdSig   = md.MACD_Signal != 0 ? md.MACD_Signal : _macd.SignalLine;
        var macdHist  = md.MACD_Hist   != 0 ? md.MACD_Hist   : _macd.Histogram;
        var stochK    = md.Stoch_K > 0 ? md.Stoch_K : _stoch.K;
        var stochD    = md.Stoch_D > 0 ? md.Stoch_D : _stoch.D;

        // 1. Bollinger Band breakout / squeeze
        if (bbUpper > 0)
        {
            if (_bb.IsSqueezing && price > bbMid)
                signals.Add(new IndicatorSignal { Name = "BB Sıkışma+Yukarı", Direction = SignalDirection.Buy,
                    Value = price, Description = "BB sıkışmasından yukarı çıkış beklentisi" });
            else if (_bb.IsSqueezing && price < bbMid)
                signals.Add(new IndicatorSignal { Name = "BB Sıkışma+Aşağı", Direction = SignalDirection.Sell,
                    Value = price, Description = "BB sıkışmasından aşağı kırılım beklentisi" });
            else if (price > bbUpper)
                signals.Add(new IndicatorSignal { Name = "BB Üst Kırılım", Direction = SignalDirection.Sell,
                    Value = price, Description = "Fiyat üst bant üzerinde - aşırı alım" });
            else if (price < bbLower)
                signals.Add(new IndicatorSignal { Name = "BB Alt Kırılım", Direction = SignalDirection.Buy,
                    Value = price, Description = "Fiyat alt bant altında - aşırı satım" });
        }

        // 2. EMA trend
        if (ema9Val > 0 && ema21Val > 0 && ema50Val > 0)
        {
            if (ema9Val > ema21Val && ema21Val > ema50Val)
                signals.Add(new IndicatorSignal { Name = "EMA Yükseliş Trendi", Direction = SignalDirection.Buy,
                    Value = ema9Val, Description = "EMA 9 > 21 > 50 — güçlü yükseliş trendi" });
            else if (ema9Val < ema21Val && ema21Val < ema50Val)
                signals.Add(new IndicatorSignal { Name = "EMA Düşüş Trendi", Direction = SignalDirection.Sell,
                    Value = ema9Val, Description = "EMA 9 < 21 < 50 — güçlü düşüş trendi" });
        }

        // 3. RSI
        if (rsiVal > 0)
        {
            if (rsiVal < settings.RSIOversold)
                signals.Add(new IndicatorSignal { Name = "RSI Aşırı Satım", Direction = SignalDirection.Buy,
                    Value = rsiVal, Description = $"RSI {rsiVal:F1} — aşırı satım bölgesi" });
            else if (rsiVal > settings.RSIOverbought)
                signals.Add(new IndicatorSignal { Name = "RSI Aşırı Alım", Direction = SignalDirection.Sell,
                    Value = rsiVal, Description = $"RSI {rsiVal:F1} — aşırı alım bölgesi" });

            var div = _rsi.DivergenceSignal();
            if (div == 1) signals.Add(new IndicatorSignal { Name = "RSI Bullish Diverjans", Direction = SignalDirection.Buy,
                Value = rsiVal, Description = "Fiyat düşerken RSI yükseliyor" });
            else if (div == -1) signals.Add(new IndicatorSignal { Name = "RSI Bearish Diverjans", Direction = SignalDirection.Sell,
                Value = rsiVal, Description = "Fiyat yükselirken RSI düşüyor" });
        }

        // 4. MACD
        if (macdMain != 0 || macdSig != 0)
        {
            if (macdMain > macdSig && macdHist > 0)
                signals.Add(new IndicatorSignal { Name = "MACD Bullish", Direction = SignalDirection.Buy,
                    Value = macdHist, Description = "MACD ana hat sinyal üstünde, histogram pozitif" });
            else if (macdMain < macdSig && macdHist < 0)
                signals.Add(new IndicatorSignal { Name = "MACD Bearish", Direction = SignalDirection.Sell,
                    Value = macdHist, Description = "MACD ana hat sinyal altında, histogram negatif" });
        }

        // 5. Stochastic
        if (stochK > 0)
        {
            if (stochK < settings.StochOversold && stochD < settings.StochOversold && stochK > stochD)
                signals.Add(new IndicatorSignal { Name = "Stoch Oversold Cross", Direction = SignalDirection.Buy,
                    Value = stochK, Description = "Stoch aşırı satım bölgesinde yukarı kesişim" });
            else if (stochK > settings.StochOverbought && stochD > settings.StochOverbought && stochK < stochD)
                signals.Add(new IndicatorSignal { Name = "Stoch Overbought Cross", Direction = SignalDirection.Sell,
                    Value = stochK, Description = "Stoch aşırı alım bölgesinde aşağı kesişim" });
        }

        // 6. Volume spike
        if (_volume.IsReady && _volume.IsSpike)
            signals.Add(new IndicatorSignal { Name = "Hacim Spike", Direction = SignalDirection.Buy,
                Value = _volume.SpikeRatio,
                Description = $"Hacim normal x{_volume.SpikeRatio:F1} — ani hareket beklentisi" });

        // 7. Candlestick patterns
        if (_candles.Count >= 3)
        {
            var pattern = CandlestickPatterns.Detect(_candles.ToArray());
            if (CandlestickPatterns.IsBullish(pattern))
                signals.Add(new IndicatorSignal { Name = $"Mum: {pattern}", Direction = SignalDirection.Buy,
                    Value = price, Description = $"Bullish mum formasyonu tespit edildi" });
            else if (CandlestickPatterns.IsBearish(pattern))
                signals.Add(new IndicatorSignal { Name = $"Mum: {pattern}", Direction = SignalDirection.Sell,
                    Value = price, Description = $"Bearish mum formasyonu tespit edildi" });
        }

        // 8. Support/Resistance levels
        if (_sr.IsNearLevel(price))
        {
            var nearestS = _sr.NearestSupport(price);
            var nearestR = _sr.NearestResistance(price);
            if (nearestS.HasValue && price - nearestS.Value < 5)
                signals.Add(new IndicatorSignal { Name = "Destek Seviyesi", Direction = SignalDirection.Buy,
                    Value = nearestS.Value, Description = $"Destek seviyesine yakın: {nearestS.Value:F2}" });
            if (nearestR.HasValue && nearestR.Value - price < 5)
                signals.Add(new IndicatorSignal { Name = "Direnç Seviyesi", Direction = SignalDirection.Sell,
                    Value = nearestR.Value, Description = $"Direnç seviyesine yakın: {nearestR.Value:F2}" });
        }

        // Pivot levels
        if (_pivots.IsReady && _pivots.IsNearPivot(price))
        {
            var levelName = _pivots.GetNearestLevel(price);
            signals.Add(new IndicatorSignal { Name = $"Pivot {levelName}", Direction = SignalDirection.None,
                Value = price, Description = $"Pivot seviyesine yakın: {levelName}" });
        }

        // Compute final signal
        return BuildSignal(signals, price, atrVal, settings);
    }

    private SignalInfo BuildSignal(List<IndicatorSignal> signals, double price,
                                   double atr, BotSettings settings)
    {
        var buyCount  = signals.Count(s => s.Direction == SignalDirection.Buy);
        var sellCount = signals.Count(s => s.Direction == SignalDirection.Sell);
        var total     = signals.Count(s => s.Direction != SignalDirection.None);

        SignalDirection dir = buyCount > sellCount ? SignalDirection.Buy
                           : sellCount > buyCount ? SignalDirection.Sell
                           : SignalDirection.None;

        int activeCount = dir == SignalDirection.Buy ? buyCount : sellCount;

        double strengthPct = total > 0 ? (double)activeCount / Math.Max(total, 8) * 100 : 0;
        strengthPct = Math.Min(100, strengthPct);

        SignalStrength strength = strengthPct >= 80 ? SignalStrength.VeryStrong
                                : strengthPct >= 60 ? SignalStrength.Strong
                                : strengthPct >= 40 ? SignalStrength.Moderate
                                : SignalStrength.Weak;

        var (sl, tp) = _atr.IsReady
            ? _atr.CalculateSLTP(settings.ATRSLMultiplier, settings.ATRTPMultiplier,
                                  settings.MinSLPips, settings.MaxSLPips)
            : (settings.MinSLPips * 0.1, settings.MinSLPips * 0.2);

        return new SignalInfo
        {
            Direction       = dir,
            Strength        = strength,
            StrengthPercent = Math.Round(strengthPct, 1),
            Signals         = signals,
            ActiveCount     = activeCount,
            Summary         = activeCount >= settings.MinSignalCount
                              ? $"{dir} — {activeCount} indikatör uyumlu"
                              : $"Yeterli sinyal yok ({activeCount}/{settings.MinSignalCount})",
            SuggestedSL     = sl,
            SuggestedTP     = tp,
        };
    }

    // Expose indicator state for UI
    public (double BB_Upper, double BB_Mid, double BB_Lower, bool Squeeze)
        GetBBState() => (_bb.Upper, _bb.Middle, _bb.Lower, _bb.IsSqueezing);

    public (double K, double D) GetStochState() => (_stoch.K, _stoch.D);
    public double GetRSI()  => _rsi.Value;
    public double GetATR()  => _atr.Value;
    public (double Main, double Signal, double Hist) GetMACDState()
        => (_macd.MainLine, _macd.SignalLine, _macd.Histogram);
}
