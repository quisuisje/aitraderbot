using System.Collections.Specialized;
using System.Windows.Controls;
using GoldScalpingBot.ViewModels;

namespace GoldScalpingBot.Views;

public partial class LogView : UserControl
{
    public LogView()
    {
        InitializeComponent();
        DataContextChanged += (_, _) => SubscribeToEntries();
    }

    private void SubscribeToEntries()
    {
        if (DataContext is LogViewModel vm)
            vm.Entries.CollectionChanged += OnEntriesChanged;
    }

    private void OnEntriesChanged(object? sender, NotifyCollectionChangedEventArgs e)
    {
        if (DataContext is LogViewModel { AutoScroll: true } && LogList.Items.Count > 0)
            LogList.ScrollIntoView(LogList.Items[^1]);
    }
}
