using System;
using System.Diagnostics;
using System.Runtime.InteropServices;
using Autodesk.AutoCAD.ApplicationServices;

namespace NextAI.AutoCAD;

internal static class NativeViewportWindowLocator
{
    [UnmanagedFunctionPointer(CallingConvention.Cdecl)]
    private delegate IntPtr AdsGetDocumentViewWindow();

    public static object? Capture(Document? activeDocument, string sessionId)
    {
        if (activeDocument is null || string.IsNullOrWhiteSpace(sessionId))
            return null;

        try
        {
            IntPtr mainWindow = Autodesk.AutoCAD.ApplicationServices.Core.Application.MainWindow.Handle;
            IntPtr documentWindow = activeDocument.Window.Handle;
            if (mainWindow == IntPtr.Zero || documentWindow == IntPtr.Zero)
                return null;

            // Autodesk documents adsw_acadDocWnd() as the Windows handle for the
            // AutoCAD "Document View". Do not substitute MainWindow or HWND of the
            // entire AutoCAD frame when the export is not available.
            IntPtr coreModule = GetModuleHandle("accore.dll");
            if (coreModule == IntPtr.Zero)
                return null;
            IntPtr export = GetProcAddress(coreModule, "adsw_acadDocWnd");
            if (export == IntPtr.Zero)
                return null;

            var getDocumentView = Marshal.GetDelegateForFunctionPointer<AdsGetDocumentViewWindow>(export);
            IntPtr viewWindow = getDocumentView();
            if (viewWindow == IntPtr.Zero || viewWindow == mainWindow ||
                !IsWindow(viewWindow) || !IsWindowVisible(viewWindow))
                return null;

            if (!IsChild(mainWindow, viewWindow) ||
                (viewWindow != documentWindow && !IsChild(documentWindow, viewWindow)))
                return null;

            _ = GetWindowThreadProcessId(viewWindow, out uint ownerProcessId);
            if (ownerProcessId != (uint)Process.GetCurrentProcess().Id)
                return null;
            if (!GetWindowRect(viewWindow, out RECT bounds) ||
                bounds.Right - bounds.Left < 100 ||
                bounds.Bottom - bounds.Top < 100)
                return null;

            return new
            {
                host_id = "autocad",
                document_id = AutoCADNativeToolDispatcher.ActiveDocumentId(activeDocument),
                session_id = sessionId,
                window_handle = "0x" + viewWindow.ToInt64().ToString("X"),
                process_id = ownerProcessId,
                window_kind = "viewport_child",
                is_verified_viewport = true,
                visible = true,
                verification_source = "autodesk_adsw_acadDocWnd_active_document_view"
            };
        }
        catch
        {
            // Older versions or restricted host configurations remain unattached.
            return null;
        }
    }

    [StructLayout(LayoutKind.Sequential)]
    private struct RECT
    {
        public int Left;
        public int Top;
        public int Right;
        public int Bottom;
    }

    [DllImport("kernel32.dll", CharSet = CharSet.Unicode)]
    private static extern IntPtr GetModuleHandle(string moduleName);

    [DllImport("kernel32.dll", CharSet = CharSet.Ansi, SetLastError = true)]
    private static extern IntPtr GetProcAddress(IntPtr module, string procedureName);

    [DllImport("user32.dll", SetLastError = true)]
    private static extern bool IsWindow(IntPtr window);

    [DllImport("user32.dll", SetLastError = true)]
    private static extern bool IsWindowVisible(IntPtr window);

    [DllImport("user32.dll", SetLastError = true)]
    private static extern bool IsChild(IntPtr parent, IntPtr child);

    [DllImport("user32.dll", SetLastError = true)]
    private static extern uint GetWindowThreadProcessId(IntPtr window, out uint processId);

    [DllImport("user32.dll", SetLastError = true)]
    private static extern bool GetWindowRect(IntPtr window, out RECT rect);
}
