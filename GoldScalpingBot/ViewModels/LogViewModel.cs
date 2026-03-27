using System.Collections.ObjectModel;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using GoldScalpingBot.Models;

namespace GoldScalpingBot.ViewModels;

public partial class LogViewModel : BaseViewModel
{
    public ObservableCollection<LogEntry> Entries { get; } = new();

    [ObservableProperty] private bool _autoScroll   = true;
    [ObservableProperty] private bool _showInfo     = true;
    [ObservableProperty] private bool _showWarning  = true;
    [ObservableProperty] private bool _showError    = true;
    [ObservableProperty] private bool _showTrade    = true;
    [ObservableProperty] private bool _showSignal   = true;
    [ObservableProperty] private string _filterText = "";

    private readonly List<LogEntry> _allEntries = new();
    private const int MaxEntries = 1000;

    public void Add(Models.LogLevel level, string message, string source = "")
    {
        var entry = new LogEntry { Level = level, Message = message, Source = source };
        _allEntries.Add(entry);
        if (_allEntries.Count > MaxEntries) _allEntries.RemoveAt(0);

        if (ShouldShow(entry))
        {
            App.Current.Dispatcher.Invoke(() =>
            {
                Entries.Add(entry);
                if (Entries.Count > MaxEntries) Entries.RemoveAt(0);
            });
        }

        // Also write to Serilog
        var msg = $"[{source}] {message}";
        switch (level)
        {
            case Models.LogLevel.Error:   Serilog.Log.Error(msg);   break;
            case Models.LogLevel.Warning: Serilog.Log.Warning(msg); break;
            case Models.LogLevel.Trade:   Serilog.Log.Information("[TRADE] {Msg}", msg); break;
            default:                      Serilog.Log.Information(msg); break;
        }
    }

    private bool ShouldShow(LogEntry e)
    {
        if (!string.IsNullOrEmpty(FilterText) &&
            !e.Message.Contains(FilterText, StringComparison.OrdinalIgnoreCase)) return false;

        return e.Level switch
        {
            Models.LogLevel.Info    => ShowInfo,
            Models.LogLevel.Warning => ShowWarning,
            Models.LogLevel.Error   => ShowError,
            Models.LogLevel.Trade   => ShowTrade,
            Models.LogLevel.Signal  => ShowSignal,
            _                       => true
        };
    }

    [RelayCommand]
    private void Clear()
    {
        Entries.Clear();
        _allEntries.Clear();
    }

    [RelayCommand]
    private void ApplyFilter()
    {
        Entries.Clear();
        foreach (var e in _allEntries.Where(ShouldShow))
            Entries.Add(e);
    }

    partial void OnFilterTextChanged(string value) => ApplyFilter();
    partial void OnShowInfoChanged(bool value)     => ApplyFilter();
    partial void OnShowWarningChanged(bool value)  => ApplyFilter();
    partial void OnShowErrorChanged(bool value)    => ApplyFilter();
    partial void OnShowTradeChanged(bool value)    => ApplyFilter();
    partial void OnShowSignalChanged(bool value)   => ApplyFilter();
}
