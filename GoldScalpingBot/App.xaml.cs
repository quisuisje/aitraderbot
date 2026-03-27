using System.IO;
using System.Windows;
using GoldScalpingBot.Services;
using GoldScalpingBot.ViewModels;
using Serilog;

namespace GoldScalpingBot;

public partial class App : Application
{
    protected override void OnStartup(StartupEventArgs e)
    {
        base.OnStartup(e);

        // Configure Serilog
        Log.Logger = new LoggerConfiguration()
            .MinimumLevel.Debug()
            .WriteTo.File(
                path: Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "logs", "gold-bot-.log"),
                rollingInterval: RollingInterval.Day,
                retainedFileCountLimit: 30,
                outputTemplate: "[{Timestamp:HH:mm:ss.fff} {Level:u3}] {Message:lj}{NewLine}{Exception}")
            .CreateLogger();

        Log.Information("Gold Scalping Bot başlatılıyor...");

        // Compose services
        var config   = new ConfigService();
        var db       = new DatabaseService();
        var tcp      = new TcpBridgeService();
        var strategy = new StrategyEngine();
        var risk     = new RiskManager();
        var session  = new SessionFilter();
        var news     = new NewsFilter();

        // Compose viewmodels
        var settingsVm = new SettingsViewModel(config);
        var logVm      = new LogViewModel();
        var mainVm     = new MainViewModel(tcp, strategy, risk, db, session, news,
                                           config, settingsVm, logVm);

        var window = new MainWindow(mainVm);
        window.Show();
    }

    protected override void OnExit(ExitEventArgs e)
    {
        Log.CloseAndFlush();
        base.OnExit(e);
    }
}
