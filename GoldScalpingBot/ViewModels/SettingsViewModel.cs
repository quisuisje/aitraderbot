using CommunityToolkit.Mvvm.ComponentModel;
using GoldScalpingBot.Models;
using GoldScalpingBot.Services;

namespace GoldScalpingBot.ViewModels;

public partial class SettingsViewModel : BaseViewModel
{
    private readonly ConfigService _config;

    public BotSettings CurrentSettings { get; private set; }

    [ObservableProperty] private string _tcpHost = "127.0.0.1";
    [ObservableProperty] private int    _tcpPort = 9090;

    public SettingsViewModel(ConfigService config)
    {
        _config          = config;
        CurrentSettings  = config.Load();
        LoadFromSettings(CurrentSettings);
    }

    private void LoadFromSettings(BotSettings s)
    {
        TcpHost = s.TcpHost;
        TcpPort = s.TcpPort;
    }

    public BotSettings BuildSettings()
    {
        CurrentSettings = new BotSettings
        {
            TcpHost = TcpHost,
            TcpPort = TcpPort,
            Symbol  = "XAUUSD"
        };
        return CurrentSettings;
    }
}
