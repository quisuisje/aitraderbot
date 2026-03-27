using System.IO;
using GoldScalpingBot.Models;
using Newtonsoft.Json;

namespace GoldScalpingBot.Services;

public class ConfigService
{
    private static readonly string ConfigPath =
        Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "settings.json");

    public BotSettings Load()
    {
        try
        {
            if (File.Exists(ConfigPath))
            {
                var json = File.ReadAllText(ConfigPath);
                return JsonConvert.DeserializeObject<BotSettings>(json) ?? new BotSettings();
            }
        }
        catch { /* Use defaults */ }
        return new BotSettings();
    }

    public void Save(BotSettings settings)
    {
        var json = JsonConvert.SerializeObject(settings, Formatting.Indented);
        File.WriteAllText(ConfigPath, json);
    }
}
