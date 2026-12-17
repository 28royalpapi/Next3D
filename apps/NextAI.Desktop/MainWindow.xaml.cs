using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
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
    private bool _userSelectedHost;
    private bool _changingHostProgrammatically;
    private static readonly string[] HostDetectionOrder = { "autocad", "revit", "freecad", "bimcraft" };
    private NextAIDesignerControl? _assistant;
    private string _assistantHostId = "";
    private string _assistantHostVersion = "";
    private BIMCraftMcpService? _bimCraft;
    private bool _bimCraftStarting;
    private string? _pendingHandoffRequestId;
    private string? _pendingHandoffHostId;
    private NextAIDesignerControl? _pendingHandoffControl;

    public MainWindow()
    {
        InitializeComponent();
        _changingHostProgrammatically = true;
        HostSelector.ItemsSource = new List<HostOption>
        {
            new("autocad", "AutoCAD"), new("revit", "Revit"),
            new("freecad", "FreeCAD"), new("bimcraft", "BIMCraft")
        };
        HostSelector.SelectedIndex = 0;
        _changingHostProgrammatically = false;
        _timer.Tick += async (_, _) =>
        {
            RefreshHost();
            if (SelectedHostId() == "bimcraft" && _bimCraft is { IsConnected: true })
                await _bimCraft.PollApprovedQueueAsync();
            RefreshPendingReceipt();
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
        _ = EnsureSelectedHostConnectedAsync();
        RefreshHost();
    }

    private void HostSelector_SelectionChanged(object sender, SelectionChangedEventArgs e)
    {
        if (!_changingHostProgrammatically) _userSelectedHost = true;
        if (_ready) BuildAssistant();
        _ = EnsureSelectedHostConnectedAsync();
        RefreshHost();
    }

    private async Task EnsureSelectedHostConnectedAsync()
    {
        if (SelectedHostId() != "bimcraft")
        {
            _bimCraft?.Dispose();
            _bimCraft = null;
            return;
        }
        if (_bimCraft is { IsConnected: true } || _bimCraftStarting) return;

        _bimCraftStarting = true;
        HostState.Text = "BIMCraft · connecting…";
        try
        {
            var service = new BIMCraftMcpService();
            await Task.Run(service.Start);
            _bimCraft = service;
            HostState.Text = "BIMCraft · connected";
            HostState.ToolTip = service.Message + Environment.NewLine +
                "Live native commands: " + string.Join(", ", service.DiscoveredCommands.Take(25));
        }
        catch (Exception ex)
        {
            _bimCraft?.Dispose();
            _bimCraft = null;
            HostState.Text = "BIMCraft · not connected";
            HostState.ToolTip = ex.Message;
            ModelState.ToolTip = "Keep the BIMCraft desktop project open and enable its local Agent bridge under File > Settings > Agents. NextAI searches standard install folders and falls back to PATH. " + ex.Message;
        }
        finally
        {
            _bimCraftStarting = false;
            RefreshHost();
        }
    }

    private string? SelectedHostId() => (HostSelector.SelectedItem as HostOption)?.Id;

    private void BuildAssistant(string? detectedVersion = null)
    {
        if (HostSelector.SelectedItem is not HostOption host) return;
        string version = detectedVersion ?? "detected by native connector";
        if (string.IsNullOrWhiteSpace(detectedVersion))
        {
            using var status = HostHandoffStore.ReadConnectorStatus(host.Id, maxAgeSeconds: 20);
            if (status is not null)
                version = status.RootElement.GetProperty("application_version").GetString() ?? version;
        }
        var control = new NextAIDesignerControl(host.Id, version,
            () => "Selected host: " + host.Name + ". Its active document remains the source of truth.");
        _assistantHostId = host.Id;
        _assistantHostVersion = version;
        control.PlanApproved += (_, args) =>
        {
            try
            {
                string id = HostHandoffStore.PublishApprovedFloorPlan(host.Id, args.FloorPlanJson);
                _pendingHandoffRequestId = id;
                _pendingHandoffHostId = host.Id;
                _pendingHandoffControl = control;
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
        control.OperatorPlanApproved += (_, args) =>
        {
            try
            {
                if (host.Id != "bimcraft" && host.Id != "freecad")
                    throw new InvalidOperationException("The standalone action queue routes native typed operations to FreeCAD and BIMCraft. AutoCAD and Revit use their embedded native panels.");
                string id = HostHandoffStore.PublishApprovedOperatorPlan(host.Id, args.PlanJson);
                _pendingHandoffRequestId = id;
                _pendingHandoffHostId = host.Id;
                _pendingHandoffControl = control;
                control.ReportProgress("Approved " + host.Name + " native actions queued (request " + id[..8] +
                    "). The native adapter will check the live revision, execute the typed operations and inspect the project.");
                HostState.Text = "Operator actions queued · " + host.Name;
            }
            catch (Exception ex)
            {
                control.CompleteNativeOperation("The approved operator plan could not be queued; no changes were made.", ex.Message);
                MessageBox.Show(this, ex.Message, "NextAI operator handoff", MessageBoxButton.OK, MessageBoxImage.Warning);
            }
        };
        _assistant = control;
        AssistantSurface.Content = control;
    }

    private void RefreshPendingReceipt()
    {
        if (string.IsNullOrWhiteSpace(_pendingHandoffRequestId) ||
            string.IsNullOrWhiteSpace(_pendingHandoffHostId))
            return;

        using var receipt = HostHandoffStore.TryReadReceipt(
            _pendingHandoffRequestId, _pendingHandoffHostId);
        if (receipt is null) return;

        var result = receipt.RootElement.GetProperty("result");
        string status = result.TryGetProperty("status", out var state)
            ? state.GetString() ?? "unknown" : "unknown";
        string message = status switch
        {
            "executed_unverified" =>
                "Native " + (_pendingHandoffHostId ?? "host") + " actions were executed and the updated model was re-inspected. Save/reopen validation is still outstanding.",
            "failed_or_unverified" or "failed" =>
                "The native " + (_pendingHandoffHostId ?? "host") + " operation failed or could not be verified. Inspect the open model before retrying.",
            "succeeded" =>
                "The native host reported success. Review the model and confirm it before relying on the result.",
            _ => "The native host returned a receipt with status: " + status + ". Review it before continuing."
        };
        _pendingHandoffControl?.CompleteNativeOperation(message, result.GetRawText());
        HostState.Text = (_pendingHandoffHostId ?? "Native host") + " · " + status;
        _pendingHandoffRequestId = null;
        _pendingHandoffHostId = null;
        _pendingHandoffControl = null;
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
        // Native add-ins heartbeat through the per-user handoff directory.
        // Prefer the currently selected live host; otherwise select an open,
        // connected host without requiring the user to choose it manually.
        if (!_userSelectedHost)
        {
            string? current = SelectedHostId();
            bool currentConnected = current is not null && IsHostConnected(current);
            if (!currentConnected)
            {
                string? detected = HostDetectionOrder.FirstOrDefault(IsHostConnected);
                // BIMCraft's standalone bridge is started by this application,
                // so it cannot publish its own heartbeat before selection.
                // Detect the real desktop process first to break that cycle.
                if (detected is null && IsBimCraftProcessRunning())
                    detected = "bimcraft";
                if (detected is not null && detected != current)
                {
                    HostOption? option = HostSelector.Items.OfType<HostOption>()
                        .FirstOrDefault(item => item.Id == detected);
                    if (option is not null)
                    {
                        _changingHostProgrammatically = true;
                        try { HostSelector.SelectedItem = option; }
                        finally { _changingHostProgrammatically = false; }
                    }
                }
            }
        }

        if (HostSelector.SelectedItem is not HostOption host) return;
        using var status = HostHandoffStore.ReadConnectorStatus(host.Id, maxAgeSeconds: 20);
        HostState.Text = status is null ? host.Name + " · waiting for native app" : host.Name + " · connected";
        HostState.ToolTip = status is null
            ? "Open the native application after installing its NextAI connector. The assistant automatically detects a live connector."
            : status.RootElement.GetProperty("product_name").GetString() + " " +
              status.RootElement.GetProperty("application_version").GetString();
        if (_ready && status is not null)
        {
            string version = status.RootElement.GetProperty("application_version").GetString() ?? "";
            if (!string.Equals(_assistantHostId, host.Id, StringComparison.Ordinal) ||
                !string.Equals(_assistantHostVersion, version, StringComparison.Ordinal))
                BuildAssistant(version);
        }
    }

    private static bool IsHostConnected(string hostId)
    {
        using var status = HostHandoffStore.ReadConnectorStatus(hostId, maxAgeSeconds: 20);
        return status is not null;
    }

    private static bool IsBimCraftProcessRunning()
    {
        return Process.GetProcessesByName("bimcraft").Length > 0
            || Process.GetProcessesByName("nextbim").Length > 0;
    }

    private async void InstallConnectors_Click(object sender, RoutedEventArgs e)
    {
        string script = Path.Combine(AppContext.BaseDirectory, "Install-NextAI-Connectors.ps1");
        if (!File.Exists(script))
        {
            MessageBox.Show(this,
                "The native connector installer is not included in this NextAI package. Download the complete NextAI-Standalone-Windows folder.",
                "NextAI connector installer missing", MessageBoxButton.OK, MessageBoxImage.Warning);
            return;
        }

        InstallConnectorsButton.IsEnabled = false;
        InstallConnectorsButton.Content = "Installing…";
        try
        {
            var start = new ProcessStartInfo
            {
                FileName = "powershell.exe",
                WorkingDirectory = AppContext.BaseDirectory,
                UseShellExecute = false,
                RedirectStandardOutput = true,
                RedirectStandardError = true,
                CreateNoWindow = true
            };
            foreach (string argument in new[]
            {
                "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", script
            }) start.ArgumentList.Add(argument);

            using var process = new Process { StartInfo = start };
            if (!process.Start()) throw new InvalidOperationException("Windows could not start the connector installer.");
            Task<string> stdout = process.StandardOutput.ReadToEndAsync();
            Task<string> stderr = process.StandardError.ReadToEndAsync();
            await process.WaitForExitAsync();
            string output = await stdout;
            string error = await stderr;
            if (process.ExitCode != 0)
                throw new InvalidOperationException(
                    "The native connector installer exited with code " + process.ExitCode + "." +
                    Environment.NewLine + error + Environment.NewLine + output);

            MessageBox.Show(this,
                "Connector installation finished. Restart any CAD/BIM application that was open during installation." +
                Environment.NewLine + Environment.NewLine + output,
                "NextAI connectors", MessageBoxButton.OK, MessageBoxImage.Information);
            RefreshHost();
        }
        catch (Exception ex)
        {
            MessageBox.Show(this,
                ex.Message + Environment.NewLine + Environment.NewLine +
                "For AutoCAD/Revit AppBundle installation, close those applications and rerun NextAI as administrator if Windows denies installation access.",
                "NextAI connector installation failed", MessageBoxButton.OK, MessageBoxImage.Warning);
        }
        finally
        {
            InstallConnectorsButton.IsEnabled = true;
            InstallConnectorsButton.Content = "Install connectors";
        }
    }

    private void Window_Closing(object? sender, System.ComponentModel.CancelEventArgs e)
    {
        _timer.Stop();
        _bimCraft?.Dispose();
        _bimCraft = null;
        _runtime.Dispose();
    }
}
