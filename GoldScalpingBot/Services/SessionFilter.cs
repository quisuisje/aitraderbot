using GoldScalpingBot.Models;

namespace GoldScalpingBot.Services;

public enum TradingSession { None, Asia, London, NewYork, LondonNewYork }

public class SessionFilter
{
    // UTC saatleri
    private static readonly TimeSpan AsiaOpen    = TimeSpan.FromHours(0);
    private static readonly TimeSpan AsiaClose   = TimeSpan.FromHours(9);
    private static readonly TimeSpan LondonOpen  = TimeSpan.FromHours(8);
    private static readonly TimeSpan LondonClose = TimeSpan.FromHours(17);
    private static readonly TimeSpan NYOpen       = TimeSpan.FromHours(13);
    private static readonly TimeSpan NYClose      = TimeSpan.FromHours(22);

    public TradingSession GetCurrentSession()
    {
        var utcNow = DateTime.UtcNow.TimeOfDay;

        bool inAsia   = utcNow >= AsiaOpen   && utcNow < AsiaClose;
        bool inLondon = utcNow >= LondonOpen && utcNow < LondonClose;
        bool inNY     = utcNow >= NYOpen     && utcNow < NYClose;

        if (inLondon && inNY) return TradingSession.LondonNewYork;
        if (inLondon)         return TradingSession.London;
        if (inNY)             return TradingSession.NewYork;
        if (inAsia)           return TradingSession.Asia;
        return TradingSession.None;
    }

    public bool IsTradingAllowed(BotSettings settings)
    {
        var session = GetCurrentSession();
        return session switch
        {
            TradingSession.Asia          => settings.UseAsiaSession,
            TradingSession.London        => settings.UseLondonSession,
            TradingSession.NewYork       => settings.UseNewYorkSession,
            TradingSession.LondonNewYork => settings.UseLondonSession || settings.UseNewYorkSession,
            _                            => false
        };
    }

    public string GetSessionName()
    {
        return GetCurrentSession() switch
        {
            TradingSession.Asia          => "ASYA",
            TradingSession.London        => "LONDRA",
            TradingSession.NewYork       => "NEW YORK",
            TradingSession.LondonNewYork => "LONDRA / NEW YORK",
            _                            => "KAPALI"
        };
    }

    public string GetNextSession()
    {
        var utcNow = DateTime.UtcNow.TimeOfDay;
        if (utcNow < LondonOpen)  return $"Londra açılışına {(LondonOpen - utcNow):hh\\:mm} kaldı";
        if (utcNow < NYOpen)      return $"New York açılışına {(NYOpen - utcNow):hh\\:mm} kaldı";
        if (utcNow < NYClose)     return $"New York kapanışına {(NYClose - utcNow):hh\\:mm} kaldı";
        return $"Londra açılışına {(TimeSpan.FromHours(24) - utcNow + LondonOpen):hh\\:mm} kaldı";
    }
}
