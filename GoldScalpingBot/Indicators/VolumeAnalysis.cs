namespace GoldScalpingBot.Indicators;

public class VolumeAnalysis
{
    private readonly int _period;
    private readonly Queue<double> _volumes = new();

    public double AverageVolume  { get; private set; }
    public double CurrentVolume  { get; private set; }
    public bool   IsSpike        { get; private set; }
    public double SpikeRatio     { get; private set; }
    public bool   IsReady        { get; private set; }

    private const double SpikeThreshold = 1.5; // %150 of average = spike

    public VolumeAnalysis(int period = 20) => _period = period;

    public void Update(double volume)
    {
        CurrentVolume = volume;
        _volumes.Enqueue(volume);
        if (_volumes.Count > _period) _volumes.Dequeue();

        if (_volumes.Count < _period) return;

        AverageVolume = _volumes.Average();
        SpikeRatio    = AverageVolume > 0 ? volume / AverageVolume : 1;
        IsSpike       = SpikeRatio >= SpikeThreshold;
        IsReady       = true;
    }
}
