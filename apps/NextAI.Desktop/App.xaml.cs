using System;
using System.Windows;

namespace NextAI.Desktop;

public partial class App : Application
{
    protected override void OnStartup(StartupEventArgs e)
    {
        base.OnStartup(e);
        bool runtimeOnly = Array.Exists(e.Args,
            value => StringComparer.OrdinalIgnoreCase.Equals(value, "--runtime-only"));
        var window = new MainWindow(runtimeOnly);
        MainWindow = window;
        window.Show();
    }
}
