using GoldScalpingBot.Models;

namespace GoldScalpingBot.Services;

public class NewsEvent
{
    public string   Name      { get; set; } = "";
    public DateTime Time      { get; set; }
    public string   Impact    { get; set; } = "High";
    public string   Currency  { get; set; } = "USD";
}

public class NewsFilter
{
    private List<NewsEvent> _upcomingNews = new();

    // Kritik GOLD haberleri
    private static readonly string[] HighImpactEvents =
        ["NFP", "CPI", "FED", "FOMC", "GDP", "PPI", "PCE", "Unemployment",
         "Interest Rate", "Inflation", "Gold Reserves", "ECB", "BOE"];

    public bool IsNewsTime(BotSettings settings)
    {
        if (!settings.UseNewsFilter) return false;

        var now = DateTime.UtcNow;

        return _upcomingNews.Any(n =>
            Math.Abs((n.Time - now).TotalMinutes) <= settings.NewsFilterMinutes);
    }

    public NewsEvent? GetNextNews()
    {
        return _upcomingNews
            .Where(n => n.Time > DateTime.UtcNow)
            .OrderBy(n => n.Time)
            .FirstOrDefault();
    }

    public string GetNewsWarning(BotSettings settings)
    {
        if (!settings.UseNewsFilter) return "";
        var next = GetNextNews();
        if (next == null) return "";

        var diff = (next.Time - DateTime.UtcNow).TotalMinutes;
        if (diff > 0 && diff <= settings.NewsFilterMinutes)
            return $"HABER UYARISI: {next.Name} — {diff:F0} dk sonra";
        if (diff < 0 && Math.Abs(diff) <= settings.NewsFilterMinutes)
            return $"HABER SONRASI: {next.Name} — {Math.Abs(diff):F0} dk önce";
        return "";
    }

    /// <summary>Manuel haber ekleme (ileride API entegrasyonu yapılabilir)</summary>
    public void AddNewsEvent(NewsEvent ev) => _upcomingNews.Add(ev);

    public void ClearOldNews()
    {
        _upcomingNews = _upcomingNews
            .Where(n => n.Time > DateTime.UtcNow.AddHours(-2))
            .ToList();
    }

    public List<NewsEvent> GetTodayNews()
        => _upcomingNews.Where(n => n.Time.Date == DateTime.Today).ToList();
}
