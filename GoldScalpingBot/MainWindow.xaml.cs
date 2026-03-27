using System.Windows;
using GoldScalpingBot.ViewModels;

namespace GoldScalpingBot;

public partial class MainWindow : Window
{
    public MainWindow(MainViewModel vm)
    {
        InitializeComponent();
        DataContext = vm;
    }

    protected override void OnClosed(EventArgs e)
    {
        base.OnClosed(e);
        Serilog.Log.CloseAndFlush();
    }
}
