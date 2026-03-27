using System.Globalization;
using System.Windows;
using System.Windows.Data;
using System.Windows.Media;
using GoldScalpingBot.Models;
using GoldScalpingBot.ViewModels;

namespace GoldScalpingBot.Converters;

public class PnlToColorConverter : IValueConverter
{
    public object Convert(object value, Type targetType, object parameter, CultureInfo culture)
    {
        if (value is double d)
            return d >= 0 ? new SolidColorBrush(Color.FromRgb(76, 175, 80))    // green
                          : new SolidColorBrush(Color.FromRgb(244, 67, 54));    // red
        return new SolidColorBrush(Colors.White);
    }
    public object ConvertBack(object v, Type t, object p, CultureInfo c) => v;
}

public class BotStateToColorConverter : IValueConverter
{
    public object Convert(object value, Type targetType, object parameter, CultureInfo culture)
    {
        if (value is BotState state)
            return state switch
            {
                BotState.Running => new SolidColorBrush(Color.FromRgb(76, 175, 80)),
                BotState.Paused  => new SolidColorBrush(Color.FromRgb(255, 193, 7)),
                BotState.Error   => new SolidColorBrush(Color.FromRgb(244, 67, 54)),
                _                => new SolidColorBrush(Color.FromRgb(158, 158, 158)),
            };
        return new SolidColorBrush(Colors.Gray);
    }
    public object ConvertBack(object v, Type t, object p, CultureInfo c) => v;
}

public class LogLevelToColorConverter : IValueConverter
{
    public object Convert(object value, Type targetType, object parameter, CultureInfo culture)
    {
        if (value is LogLevel lv)
            return lv switch
            {
                LogLevel.Error   => new SolidColorBrush(Color.FromRgb(244, 67, 54)),
                LogLevel.Warning => new SolidColorBrush(Color.FromRgb(255, 193, 7)),
                LogLevel.Trade   => new SolidColorBrush(Color.FromRgb(33, 150, 243)),
                LogLevel.Signal  => new SolidColorBrush(Color.FromRgb(156, 39, 176)),
                _                => new SolidColorBrush(Color.FromRgb(200, 200, 200)),
            };
        return new SolidColorBrush(Colors.White);
    }
    public object ConvertBack(object v, Type t, object p, CultureInfo c) => v;
}

public class BoolToVisibilityConverter : IValueConverter
{
    public object Convert(object value, Type targetType, object parameter, CultureInfo culture)
        => value is bool b && b ? Visibility.Visible : Visibility.Collapsed;
    public object ConvertBack(object v, Type t, object p, CultureInfo c) => v;
}

public class InverseBoolConverter : IValueConverter
{
    public object Convert(object value, Type targetType, object parameter, CultureInfo culture)
        => value is bool b && !b;
    public object ConvertBack(object v, Type t, object p, CultureInfo c) => v;
}

public class SignalDirectionToColorConverter : IValueConverter
{
    public object Convert(object value, Type targetType, object parameter, CultureInfo culture)
    {
        if (value is SignalDirection dir)
            return dir switch
            {
                SignalDirection.Buy  => new SolidColorBrush(Color.FromRgb(76, 175, 80)),
                SignalDirection.Sell => new SolidColorBrush(Color.FromRgb(244, 67, 54)),
                _                   => new SolidColorBrush(Color.FromRgb(158, 158, 158)),
            };
        return new SolidColorBrush(Colors.Gray);
    }
    public object ConvertBack(object v, Type t, object p, CultureInfo c) => v;
}

public class PnlToSignConverter : IValueConverter
{
    public object Convert(object value, Type targetType, object parameter, CultureInfo culture)
    {
        if (value is double d) return d >= 0 ? $"+${d:F2}" : $"-${Math.Abs(d):F2}";
        return "$0.00";
    }
    public object ConvertBack(object v, Type t, object p, CultureInfo c) => v;
}
