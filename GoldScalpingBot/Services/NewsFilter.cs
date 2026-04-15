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

    public bool IsNewsTime(BotSettings settings)
    {
        // Template mode: news filter setting removed.
        return false;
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
