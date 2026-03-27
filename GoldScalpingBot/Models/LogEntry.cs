namespace GoldScalpingBot.Models;

public enum LogLevel { Info, Warning, Error, Trade, Signal }

public class LogEntry
{
    public DateTime  Time    { get; set; } = DateTime.Now;
    public LogLevel  Level   { get; set; }
    public string    Message { get; set; } = "";
    public string    Source  { get; set; } = "";

    public string TimeDisplay  => Time.ToString("HH:mm:ss.fff");
    public string LevelDisplay => Level.ToString().ToUpper();
}
