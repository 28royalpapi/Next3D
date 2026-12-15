using System;
using System.Collections.Generic;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Threading;
using NextAI.DotNetWorkspace;

namespace NextAI.Desktop;

public sealed record HostOption(string Id, string Name)
{
    public override string ToString() => Name;
}

public partial class MainWindow : Window
{
    private readonly NextAIRuntimeService _runtime = new();
    private readonly DispatcherTimer _timer = new() { Interval = TimeSpan.FromSeconds(2) };
    private bool _ready;
    private NextAIDesignerControl? _assistant;
    private BIMCraftMcpService? _bimCraft;
    private bool _bimCraftStarting;

    public MainWindow()
    {
        InitializeComponent();
        HostSelector.ItemsSource = new List<HostOption>
        {
            new("autocad", "AutoCAD"), new("revit", "Revit"),
            new("freecad", "FreeCAD"), new("bimcraft", "BIMCraft")
        };
        HostSelector.SelectedIndex = 0;
        _timer.Tick += async (_, _) =>
        {
            RefreshHost();
            if (SelectedHostId() == "bimcraft" && _bimCraft is { IsConnected: true })
                await _bimCraft.PollApprovedQueueAsync();
            RefreshHost();
        };
        _timer.Start();
    }

    private async void Window_Loaded(object sender, RoutedEventArgs e)
    {
        ModelState.Text = "Verifying local model…";
        _ready = await _runtime.EnsureReadyAsync();
        ModelState.Text = _ready ? "Model ready · local only" : "Model not ready";
        ModelState.ToolTip = _runtime.Message;
        if (_ready) BuildAssistant();
        else AssistantSurface.Content = StatusCard(_runtime.Message);
        RefreshHost();
    }

    private void HostSelector_SelectionChanged(object sender, SelectionChangedEventArgs e)
    {
        if (_ready) BuildAssistant();
        _ = EnsureSelectedHostConnectedAsync();
        RefreshHost();
    }

    private void BuildAssistant()
    {
        if (HostSelector.SelectedItem is not HostOption host) return;
        var control = new NextAIDesignerControl(host.Id, "detected by native connector",
            () => "Selected host: " + host.Name + ". Its active document remains the source of truth.");
        control.PlanApproved += (_, args) =>
        {
            try
            {
                string id = HostHandoffStore.PublishApprovedFloorPlan(host.Id, args.FloorPlanJson);
                control.ReportProgress("Approved proposal queued for " + host.Name + " (request " + id[..8] +
                    "). Waiting for native creation and validation receipt.");
                HostState.Text = "Queued · awaiting host";
            }
            catch (Exception ex)
            {
                control.ReportProgress("Could not queue approved proposal: " + ex.Message);
                MessageBox.Show(this, ex.Message, "NextAI handoff failed", MessageBoxButton.OK, MessageBoxImage.Warning);
            }
        };
        _assistant = control;
        AssistantSurface.Content = control;
    }

    private static UIElement StatusCard(string message)
    {
        var panel = new StackPanel { Margin = new Thickness(18) };
        panel.Children.Add(new TextBlock { Text = "NextAI model runtime", FontSize = 18, FontWeight = FontWeights.SemiBold, Foreground = Brushes.DarkSlateGray });
        panel.Children.Add(new TextBlock { Text = message, TextWrapping = TextWrapping.Wrap, Margin = new Thickness(0, 12, 0, 0), Foreground = Brushes.DimGray });
        return panel;
    }

    private void RefreshHost()
    {
        if (HostSelector.SelectedItem is not HostOption host) return;
        using var status = HostHandoffStore.ReadConnectorStatus(host.Id, maxAgeSeconds: 20);
        HostState.Text = status is null ? host.Name + " · not connected" : host.Name + " · connected";
        HostState.ToolTip = status is null ? "Open the native host with its NextAI connector. Queue status is not native execution." :
            status.RootElement.GetProperty("product_name").GetString() + " " +
            status.RootElement.GetProperty("application_version").GetString();
    }

    private void Window_Closing(object? sender, System.ComponentModel.CancelEventArgs e)
    {
        _timer.Stop();
        _bimCraft?.Dispose();
        _bimCraft = null;
        _runtime.Dispose();
    }
}
