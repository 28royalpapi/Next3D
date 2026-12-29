using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.Runtime.InteropServices;

namespace NextAI.Revit;

internal static class NativeViewportWindowLocator
{
    private const int MatchTolerancePixels = 3;

    public static object? Capture(string documentId, string sessionId, IntPtr mainWindowHandle, Rectangle activeViewBounds)
    {
        if (string.IsNullOrWhiteSpace(documentId) ||
            string.IsNullOrWhiteSpace(sessionId) ||
            mainWindowHandle == IntPtr.Zero ||
            activeViewBounds.Width < 100 ||
            activeViewBounds.Height < 100 ||
            !IsWindow(mainWindowHandle))
            return null;

        var matches = new List<IntPtr>();
        EnumChildWindows(mainWindowHandle, (window, _) =>
        {
            if (window == IntPtr.Zero || !IsWindow(window) || !IsWindowVisible(window))
                return true;
            if (!GetWindowRect(window, out RECT bounds))
                return true;

            if (Math.Abs(bounds.Left - activeViewBounds.Left) > MatchTolerancePixels ||
                Math.Abs(bounds.Top - activeViewBounds.Top) > MatchTolerancePixels ||
                Math.Abs(bounds.Right - activeViewBounds.Right) > MatchTolerancePixels ||
                Math.Abs(bounds.Bottom - activeViewBounds.Bottom) > MatchTolerancePixels)
                return true;

            _ = GetWindowThreadProcessId(window, out uint ownerProcessId);
            if (ownerProcessId == (uint)Process.GetCurrentProcess().Id)
                matches.Add(window);
            return true;
        }, IntPtr.Zero);

        // If multiple nested windows occupy the exact drawing-area rectangle, the
        // adapter cannot prove which one owns the actual viewport surface.
        if (matches.Count != 1)
            return null;

        IntPtr viewport = matches[0];
        return new
        {
            host_id = "revit",
            document_id = documentId,
            session_id = sessionId,
            window_handle = "0x" + viewport.ToInt64().ToString("X"),
            process_id = (uint)Process.GetCurrentProcess().Id,
            window_kind = "viewport_child",
            is_verified_viewport = true,
            visible = true,
            verification_source = "revit_uiview_drawing_rectangle_match"
        };
    }

    private delegate bool EnumWindowsCallback(IntPtr window, IntPtr parameter);

    [StructLayout(LayoutKind.Sequential)]
    private struct RECT
    {
        public int Left;
        public int Top;
        public int Right;
        public int Bottom;
    }

    [DllImport("user32.dll", SetLastError = true)]
    private static extern bool EnumChildWindows(IntPtr parent, EnumWindowsCallback callback, IntPtr parameter);

    [DllImport("user32.dll", SetLastError = true)]
    private static extern bool GetWindowRect(IntPtr window, out RECT rect);

    [DllImport("user32.dll", SetLastError = true)]
    private static extern bool IsWindow(IntPtr window);

    [DllImport("user32.dll", SetLastError = true)]
    private static extern bool IsWindowVisible(IntPtr window);

    [DllImport("user32.dll", SetLastError = true)]
    private static extern uint GetWindowThreadProcessId(IntPtr window, out uint processId);
}
