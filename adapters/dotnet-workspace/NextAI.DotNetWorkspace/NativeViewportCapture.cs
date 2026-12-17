using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Runtime.InteropServices;
using System.Windows;
using System.Windows.Interop;
using System.Windows.Media;
using System.Windows.Media.Imaging;

namespace NextAI.DotNetWorkspace;

/// <summary>
/// Captures only a native host window explicitly supplied by its adapter.
/// Uses PrintWindow (not a desktop-wide screenshot) and emits a small JPEG
/// suitable for the local multimodal operator request.
/// </summary>
public static class NativeViewportCapture
{
    private const uint PrintFullContent = 0x00000002;
    private const int MaximumRawImageBytes = 225_000;
    private static readonly object CacheGate = new();
    private static readonly Dictionary<IntPtr, (DateTime CapturedAt, Dictionary<string, object?> Image)> Cache = new();

    [StructLayout(LayoutKind.Sequential)]
    private struct NativeRect
    {
        public int Left;
        public int Top;
        public int Right;
        public int Bottom;
    }

    [DllImport("user32.dll", SetLastError = true)]
    private static extern bool IsWindow(IntPtr hwnd);

    [DllImport("user32.dll", SetLastError = true)]
    private static extern bool IsIconic(IntPtr hwnd);

    [DllImport("user32.dll", SetLastError = true)]
    private static extern bool GetWindowRect(IntPtr hwnd, out NativeRect rect);

    [DllImport("user32.dll", SetLastError = true)]
    private static extern bool PrintWindow(IntPtr hwnd, IntPtr hdcBlt, uint flags);

    [DllImport("user32.dll")]
    private static extern IntPtr GetDC(IntPtr hwnd);

    [DllImport("user32.dll")]
    private static extern int ReleaseDC(IntPtr hwnd, IntPtr hdc);

    [DllImport("gdi32.dll", SetLastError = true)]
    private static extern IntPtr CreateCompatibleDC(IntPtr hdc);

    [DllImport("gdi32.dll", SetLastError = true)]
    private static extern IntPtr CreateCompatibleBitmap(IntPtr hdc, int width, int height);

    [DllImport("gdi32.dll", SetLastError = true)]
    private static extern IntPtr SelectObject(IntPtr hdc, IntPtr obj);

    [DllImport("gdi32.dll", SetLastError = true)]
    private static extern bool DeleteObject(IntPtr obj);

    [DllImport("gdi32.dll", SetLastError = true)]
    private static extern bool DeleteDC(IntPtr hdc);

    /// <summary>Finds the main window for a named native host process; never captures the NextAI window.</summary>
    public static IntPtr FindProcessWindow(params string[] processNames)
    {
        foreach (string processName in processNames ?? Array.Empty<string>())
        {
            if (string.IsNullOrWhiteSpace(processName)) continue;
            Process[] processes;
            try { processes = Process.GetProcessesByName(processName); }
            catch { continue; }

            foreach (Process process in processes)
            {
                using (process)
                {
                    try
                    {
                        IntPtr handle = process.MainWindowHandle;
                        if (handle != IntPtr.Zero && IsWindow(handle) && !IsIconic(handle))
                            return handle;
                    }
                    catch { }
                }
            }
        }
        return IntPtr.Zero;
    }

    /// <summary>
    /// Returns a bounded JPEG image from the supplied host HWND, or null when
    /// the native host cannot render its window (minimized, inaccessible, etc.).
    /// </summary>
    public static Dictionary<string, object?>? CaptureWindow(IntPtr hwnd, string source)
    {
        if (hwnd == IntPtr.Zero || !IsWindow(hwnd) || IsIconic(hwnd))
            return null;

        lock (CacheGate)
        {
            if (Cache.TryGetValue(hwnd, out var cached) &&
                DateTime.UtcNow - cached.CapturedAt < TimeSpan.FromMilliseconds(1400))
                return new Dictionary<string, object?>(cached.Image);
        }

        if (!GetWindowRect(hwnd, out NativeRect rect))
            return null;
        int width = rect.Right - rect.Left;
        int height = rect.Bottom - rect.Top;
        if (width < 480 || height < 300 || width > 6000 || height > 4000 ||
            (long)width * height > 20_000_000)
            return null;

        IntPtr screenDc = IntPtr.Zero;
        IntPtr memoryDc = IntPtr.Zero;
        IntPtr bitmap = IntPtr.Zero;
        IntPtr previousBitmap = IntPtr.Zero;
        try
        {
            screenDc = GetDC(IntPtr.Zero);
            if (screenDc == IntPtr.Zero) return null;
            memoryDc = CreateCompatibleDC(screenDc);
            if (memoryDc == IntPtr.Zero) return null;
            bitmap = CreateCompatibleBitmap(screenDc, width, height);
            if (bitmap == IntPtr.Zero) return null;
            previousBitmap = SelectObject(memoryDc, bitmap);
            if (previousBitmap == IntPtr.Zero) return null;
            if (!PrintWindow(hwnd, memoryDc, PrintFullContent))
                return null;

            BitmapSource captured = Imaging.CreateBitmapSourceFromHBitmap(
                bitmap,
                IntPtr.Zero,
                Int32Rect.Empty,
                BitmapSizeOptions.FromWidthAndHeight(width, height));
            captured.Freeze();

            int maxWidth = 1024;
            int maxHeight = 768;
            int quality = 55;
            byte[]? jpeg = Encode(captured, maxWidth, maxHeight, quality);
            if (jpeg is null || jpeg.Length > MaximumRawImageBytes)
            {
                maxWidth = 800;
                maxHeight = 600;
                quality = 38;
                jpeg = Encode(captured, maxWidth, maxHeight, quality);
                if (jpeg is null || jpeg.Length > MaximumRawImageBytes)
                    return null;
            }
            double outputScale = Math.Min(1.0, Math.Min((double)maxWidth / captured.PixelWidth, (double)maxHeight / captured.PixelHeight));
            int outputWidth = Math.Max(1, (int)Math.Round(captured.PixelWidth * outputScale));
            int outputHeight = Math.Max(1, (int)Math.Round(captured.PixelHeight * outputScale));

            var result = new Dictionary<string, object?>(StringComparer.Ordinal)
            {
                ["mime_type"] = "image/jpeg",
                ["data_base64"] = Convert.ToBase64String(jpeg),
                ["width"] = outputWidth,
                ["height"] = outputHeight,
                ["source"] = (source ?? "native host window").Substring(0, Math.Min(100, (source ?? "native host window").Length)),
                ["captured_at"] = DateTimeOffset.UtcNow.ToString("O")
            };
            lock (CacheGate) Cache[hwnd] = (DateTime.UtcNow, result);
            return new Dictionary<string, object?>(result);
        }
        catch
        {
            return null;
        }
        finally
        {
            if (previousBitmap != IntPtr.Zero && memoryDc != IntPtr.Zero)
                SelectObject(memoryDc, previousBitmap);
            if (bitmap != IntPtr.Zero) DeleteObject(bitmap);
            if (memoryDc != IntPtr.Zero) DeleteDC(memoryDc);
            if (screenDc != IntPtr.Zero) ReleaseDC(IntPtr.Zero, screenDc);
        }
    }

    public static object AttachViewportImage(object snapshot, Dictionary<string, object?>? image)
    {
        var fields = System.Text.Json.JsonSerializer.Deserialize<Dictionary<string, object?>>(
            System.Text.Json.JsonSerializer.Serialize(snapshot));
        if (fields is null)
            throw new InvalidOperationException("Could not serialize the native workspace snapshot.");
        if (image is not null)
            fields["viewport_image"] = image;
        return fields;
    }

    private static byte[]? Encode(BitmapSource source, int maxWidth, int maxHeight, int quality)
    {
        try
        {
            double scale = Math.Min(1.0, Math.Min((double)maxWidth / source.PixelWidth, (double)maxHeight / source.PixelHeight));
            BitmapSource image = source;
            if (scale < 0.999)
            {
                var transformed = new TransformedBitmap(source, new ScaleTransform(scale, scale));
                transformed.Freeze();
                image = transformed;
            }
            var encoder = new JpegBitmapEncoder { QualityLevel = Math.Max(20, Math.Min(90, quality)) };
            encoder.Frames.Add(BitmapFrame.Create(image));
            using var stream = new MemoryStream();
            encoder.Save(stream);
            return stream.ToArray();
        }
        catch
        {
            return null;
        }
    }
}
