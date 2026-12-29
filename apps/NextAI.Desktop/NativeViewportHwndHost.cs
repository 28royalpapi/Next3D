using System;
using System.ComponentModel;
using System.Runtime.InteropServices;
using System.Windows;
using System.Windows.Interop;

namespace NextAI.Desktop;

/// <summary>
/// Hosts a verified child HWND owned by one of the active native CAD/BIM processes.
/// The host adapter, not NextAI, identifies the actual viewport child. This class
/// never embeds the application's top-level frame or guesses a child window.
/// </summary>
internal sealed class NativeViewportHwndHost : HwndHost, IDisposable
{
    private const int GwlStyle = -16;
    private const int GwlExStyle = -20;
    private const long WsChild = 0x40000000L;
    private const long WsPopup = unchecked((long)0x80000000L);
    private const long WsVisible = 0x10000000L;
    private const long WsClipSiblings = 0x04000000L;
    private const long WsClipChildren = 0x02000000L;
    private const uint WsExNoParentNotify = 0x00000004;
    private const uint SwShow = 5;
    private const uint SwHide = 0;
    private const uint SwpNoZOrder = 0x0004;
    private const uint SwpNoActivate = 0x0010;
    private const uint SwpFrameChanged = 0x0020;
    private const uint SwpShowWindow = 0x0040;

    private readonly IntPtr _viewportWindow;
    private readonly uint _expectedProcessId;
    private IntPtr _containerWindow;
    private IntPtr _originalParent;
    private IntPtr _originalStyle;
    private IntPtr _originalExtendedStyle;
    private RECT _originalRect;
    private bool _originallyVisible;
    private bool _attached;
    private bool _disposed;

    public NativeViewportHwndHost(IntPtr viewportWindow, uint expectedProcessId)
    {
        if (viewportWindow == IntPtr.Zero)
            throw new ArgumentException("A native viewport HWND is required.", nameof(viewportWindow));
        if (expectedProcessId == 0)
            throw new ArgumentOutOfRangeException(nameof(expectedProcessId));

        _viewportWindow = viewportWindow;
        _expectedProcessId = expectedProcessId;
        Focusable = true;
        ClipToBounds = true;
        Background = System.Windows.Media.Brushes.Black;
    }

    protected override HandleRef BuildWindowCore(HandleRef hwndParent)
    {
        if (_disposed) throw new ObjectDisposedException(nameof(NativeViewportHwndHost));
        if (!IsWindow(_viewportWindow))
            throw new InvalidOperationException("The native viewport window no longer exists.");

        _ = GetWindowThreadProcessId(_viewportWindow, out uint ownerProcessId);
        if (ownerProcessId != _expectedProcessId)
            throw new InvalidOperationException(
                $"Viewport HWND owner mismatch: expected process {_expectedProcessId}, found {ownerProcessId}.");

        _originalParent = GetParent(_viewportWindow);
        _originalStyle = GetWindowLongPtr(_viewportWindow, GwlStyle);
        _originalExtendedStyle = GetWindowLongPtr(_viewportWindow, GwlExStyle);
        if (!GetWindowRect(_viewportWindow, out _originalRect))
            throw new Win32Exception(Marshal.GetLastWin32Error(), "Could not read the original viewport bounds.");
        POINT topLeft = new() { X = _originalRect.Left, Y = _originalRect.Top };
        POINT bottomRight = new() { X = _originalRect.Right, Y = _originalRect.Bottom };
        if (_originalParent != IntPtr.Zero)
        {
            MapWindowPoints(IntPtr.Zero, _originalParent, ref topLeft, 1);
            MapWindowPoints(IntPtr.Zero, _originalParent, ref bottomRight, 1);
        }
        _originalRect = new RECT
        {
            Left = topLeft.X, Top = topLeft.Y, Right = bottomRight.X, Bottom = bottomRight.Y
        };
        _originallyVisible = (GetWindowLongPtr(_viewportWindow, GwlStyle).ToInt64() & WsVisible) != 0;

        _containerWindow = CreateWindowEx(
            WsExNoParentNotify,
            "STATIC",
            "",
            WsChild | WsVisible | WsClipSiblings | WsClipChildren,
            0, 0, Math.Max(1, (int)ActualWidth), Math.Max(1, (int)ActualHeight),
            hwndParent.Handle,
            IntPtr.Zero,
            GetModuleHandle(null),
            IntPtr.Zero);
        if (_containerWindow == IntPtr.Zero)
            throw new Win32Exception(Marshal.GetLastWin32Error(), "Could not create the native viewport container.");

        long childStyle = _originalStyle.ToInt64();
        childStyle &= ~WsPopup;
        childStyle |= WsChild | WsVisible | WsClipSiblings | WsClipChildren;
        SetWindowLongPtr(_viewportWindow, GwlStyle, new IntPtr(childStyle));

        Marshal.SetLastPInvokeError(0);
        IntPtr previousParent = SetParent(_viewportWindow, _containerWindow);
        int parentError = Marshal.GetLastPInvokeError();
        if (previousParent == IntPtr.Zero && parentError != 0)
        {
            RestoreViewportWindow();
            DestroyWindow(_containerWindow);
            _containerWindow = IntPtr.Zero;
            throw new Win32Exception(parentError, "Windows refused to attach the native viewport child.");
        }

        _attached = true;
        ShowWindow(_viewportWindow, SwShow);
        ResizeViewport();
        return new HandleRef(this, _containerWindow);
    }

    protected override void DestroyWindowCore(HandleRef hwnd)
    {
        RestoreViewportWindow();
        if (_containerWindow != IntPtr.Zero)
        {
            DestroyWindow(_containerWindow);
            _containerWindow = IntPtr.Zero;
        }
    }

    protected override void OnWindowPositionChanged(Rect boundingBox)
    {
        base.OnWindowPositionChanged(boundingBox);
        ResizeViewport();
    }

    protected override bool TabIntoCore(TraversalRequest request)
    {
        if (_viewportWindow == IntPtr.Zero || !IsWindow(_viewportWindow)) return false;
        SetFocus(_viewportWindow);
        return true;
    }

    public void Dispose()
    {
        if (_disposed) return;
        _disposed = true;
        ((IDisposable)this).Dispose();
    }

    private void ResizeViewport()
    {
        if (!_attached || _containerWindow == IntPtr.Zero || !IsWindow(_viewportWindow)) return;
        if (!GetClientRect(_containerWindow, out RECT client)) return;
        int width = Math.Max(1, client.Right - client.Left);
        int height = Math.Max(1, client.Bottom - client.Top);
        SetWindowPos(_viewportWindow, IntPtr.Zero, 0, 0, width, height,
            SwpNoZOrder | SwpNoActivate | SwpFrameChanged | SwpShowWindow);
    }

    private void RestoreViewportWindow()
    {
        if (!_attached || !IsWindow(_viewportWindow)) return;
        _attached = false;
        SetParent(_viewportWindow, _originalParent);
        SetWindowLongPtr(_viewportWindow, GwlStyle, _originalStyle);
        SetWindowLongPtr(_viewportWindow, GwlExStyle, _originalExtendedStyle);
        SetWindowPos(_viewportWindow, IntPtr.Zero,
            _originalRect.Left, _originalRect.Top,
            Math.Max(1, _originalRect.Right - _originalRect.Left),
            Math.Max(1, _originalRect.Bottom - _originalRect.Top),
            SwpNoZOrder | SwpNoActivate | SwpFrameChanged);
        ShowWindow(_viewportWindow, _originallyVisible ? SwShow : SwHide);
    }

    [StructLayout(LayoutKind.Sequential)]
    private struct RECT { public int Left, Top, Right, Bottom; }

    [StructLayout(LayoutKind.Sequential)]
    private struct POINT { public int X, Y; }

    [DllImport("user32.dll", SetLastError = true)]
    private static extern bool IsWindow(IntPtr hWnd);

    [DllImport("user32.dll", SetLastError = true)]
    private static extern uint GetWindowThreadProcessId(IntPtr hWnd, out uint processId);

    [DllImport("user32.dll", SetLastError = true)]
    private static extern IntPtr GetParent(IntPtr hWnd);

    [DllImport("user32.dll", SetLastError = true)]
    private static extern IntPtr SetParent(IntPtr child, IntPtr newParent);

    [DllImport("user32.dll", SetLastError = true, CharSet = CharSet.Unicode)]
    private static extern IntPtr CreateWindowEx(
        uint exStyle, string className, string windowName, long style,
        int x, int y, int width, int height,
        IntPtr parent, IntPtr menu, IntPtr instance, IntPtr parameter);

    [DllImport("user32.dll", SetLastError = true)]
    private static extern bool DestroyWindow(IntPtr hWnd);

    [DllImport("user32.dll", SetLastError = true)]
    private static extern bool GetWindowRect(IntPtr hWnd, out RECT rect);

    [DllImport("user32.dll", SetLastError = true)]
    private static extern bool GetClientRect(IntPtr hWnd, out RECT rect);

    [DllImport("user32.dll", SetLastError = true)]
    private static extern int MapWindowPoints(IntPtr from, IntPtr to, ref POINT point, uint count);

    [DllImport("user32.dll", SetLastError = true)]
    private static extern bool SetWindowPos(
        IntPtr hWnd, IntPtr insertAfter, int x, int y, int width, int height, uint flags);

    [DllImport("user32.dll")]
    private static extern bool ShowWindow(IntPtr hWnd, uint command);

    [DllImport("user32.dll")]
    private static extern IntPtr SetFocus(IntPtr hWnd);

    [DllImport("kernel32.dll", CharSet = CharSet.Unicode)]
    private static extern IntPtr GetModuleHandle(string? moduleName);

    [DllImport("user32.dll", EntryPoint = "GetWindowLongPtrW", SetLastError = true)]
    private static extern IntPtr GetWindowLongPtr64(IntPtr hWnd, int index);

    [DllImport("user32.dll", EntryPoint = "GetWindowLongW", SetLastError = true)]
    private static extern IntPtr GetWindowLongPtr32(IntPtr hWnd, int index);

    [DllImport("user32.dll", EntryPoint = "SetWindowLongPtrW", SetLastError = true)]
    private static extern IntPtr SetWindowLongPtr64(IntPtr hWnd, int index, IntPtr value);

    [DllImport("user32.dll", EntryPoint = "SetWindowLongW", SetLastError = true)]
    private static extern IntPtr SetWindowLongPtr32(IntPtr hWnd, int index, IntPtr value);

    private static IntPtr GetWindowLongPtr(IntPtr hWnd, int index) =>
        IntPtr.Size == 8 ? GetWindowLongPtr64(hWnd, index) : GetWindowLongPtr32(hWnd, index);

    private static IntPtr SetWindowLongPtr(IntPtr hWnd, int index, IntPtr value) =>
        IntPtr.Size == 8 ? SetWindowLongPtr64(hWnd, index, value) : SetWindowLongPtr32(hWnd, index, value);
}
