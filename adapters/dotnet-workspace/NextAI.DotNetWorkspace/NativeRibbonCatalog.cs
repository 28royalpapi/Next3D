using System;
using System.Collections;
using System.Collections.Generic;
using System.Linq;
using System.Reflection;
using System.Security.Cryptography;
using System.Text;

namespace NextAI.DotNetWorkspace;

/// <summary>
/// Read-only reflection over the actual Autodesk Windows ribbon object model.
/// This class never calls Execute, Invoke, PerformClick, RaiseEvent or any QAction.
/// A ribbon item is evidence of UI presence, not permission to execute it.
/// </summary>
public static class NativeRibbonCatalog
{
    private const int MaximumTabs = 80;
    private const int MaximumPanelsPerTab = 120;
    private const int MaximumItems = 2500;
    private const int MaximumDepth = 4;

    public static Dictionary<string, object?> Capture(string hostId, string hostVersion)
    {
        string product = hostId.Equals("revit", StringComparison.OrdinalIgnoreCase)
            ? "Autodesk Revit"
            : hostId.Equals("autocad", StringComparison.OrdinalIgnoreCase)
                ? "AutoCAD"
                : hostId;

        var result = new Dictionary<string, object?>
        {
            ["schema_version"] = "1.0.0",
            ["host_id"] = hostId,
            ["product"] = product,
            ["application_version"] = hostVersion,
            ["read_only"] = true,
            ["actions_invoked"] = false,
            ["execution_policy"] = "Ribbon items are observations only. Model edits must use typed, live-discovered host-tool schemas and the host approval path.",
            ["captured_at_utc"] = DateTime.UtcNow.ToString("O"),
            ["available"] = false,
            ["discovery_source"] = "Autodesk.Windows.ComponentManager.Ribbon via reflection",
            ["tabs"] = new List<Dictionary<string, object?>>(),
            ["tab_count"] = 0,
            ["panel_count"] = 0,
            ["item_count"] = 0
        };

        if (!hostId.Equals("autocad", StringComparison.OrdinalIgnoreCase) &&
            !hostId.Equals("revit", StringComparison.OrdinalIgnoreCase))
        {
            result["capture_status"] = "not_applicable_to_this_host";
            result["message"] = "This collector only reads Autodesk AutoCAD/Revit ribbon UI. Other hosts must use their own live UI discovery API.";
            result["catalogue_sha256"] = Fingerprint(result);
            return result;
        }

        try
        {
            Type? componentManager = FindComponentManager();
            if (componentManager == null)
            {
                result["capture_status"] = "autodesk_ribbon_api_not_loaded";
                result["message"] = "The Autodesk Windows ribbon API was not present in the active process. No toolbar list was fabricated.";
                result["catalogue_sha256"] = Fingerprint(result);
                return result;
            }

            PropertyInfo? ribbonProperty = componentManager.GetProperty(
                "Ribbon", BindingFlags.Public | BindingFlags.Static);
            object? ribbon = ribbonProperty?.GetValue(null, null);
            if (ribbon == null)
            {
                result["capture_status"] = "ribbon_not_available";
                result["message"] = "The active host did not expose a live ribbon instance.";
                result["catalogue_sha256"] = Fingerprint(result);
                return result;
            }

            object? rawTabs = Get(ribbon, "Tabs");
            List<Dictionary<string, object?>> tabs = new();
            int panelCount = 0;
            int itemCount = 0;
            int tabIndex = 0;

            foreach (object tab in Enumerate(rawTabs).Take(MaximumTabs))
            {
                var tabEntry = new Dictionary<string, object?>
                {
                    ["index"] = tabIndex++,
                    ["id"] = Text(Get(tab, "Id"), 180),
                    ["title"] = FirstText(tab, "Title", "Name", "Text"),
                    ["is_visible"] = Boolean(Get(tab, "IsVisible")),
                    ["is_enabled"] = Boolean(Get(tab, "IsEnabled")),
                    ["panels"] = new List<Dictionary<string, object?>>()
                };

                List<Dictionary<string, object?>> panels =
                    (List<Dictionary<string, object?>>)tabEntry["panels"]!;
                int panelIndex = 0;
                object? rawPanels = Get(tab, "Panels");
                foreach (object panel in Enumerate(rawPanels).Take(MaximumPanelsPerTab))
                {
                    object? source = Get(panel, "Source") ?? panel;
                    var panelEntry = new Dictionary<string, object?>
                    {
                        ["index"] = panelIndex++,
                        ["id"] = Text(Get(source, "Id") ?? Get(panel, "Id"), 180),
                        ["title"] = FirstText(source, "Title", "Name", "Text")
                            is string sourceTitle && sourceTitle.Length > 0
                                ? sourceTitle
                                : FirstText(panel, "Title", "Name", "Text"),
                        ["items"] = new List<Dictionary<string, object?>>()
                    };
                    panelCount++;
                    List<Dictionary<string, object?>> items =
                        (List<Dictionary<string, object?>>)panelEntry["items"]!;
                    object? rawItems = Get(source, "Items") ?? Get(panel, "Items");
                    foreach (object item in Enumerate(rawItems))
                    {
                        if (itemCount >= MaximumItems) break;
                        var captured = CaptureItem(item, 0);
                        if (captured != null)
                        {
                            items.Add(captured);
                            itemCount++;
                        }
                    }
                    panels.Add(panelEntry);
                }
                tabs.Add(tabEntry);
            }

            result["tabs"] = tabs;
            result["tab_count"] = tabs.Count;
            result["panel_count"] = panelCount;
            result["item_count"] = itemCount;
            result["items_truncated"] = itemCount >= MaximumItems;
            result["available"] = true;
            result["capture_status"] = "captured_from_active_autodesk_ribbon";
            result["catalogue_sha256"] = Fingerprint(result);
            return result;
        }
        catch (Exception ex)
        {
            result["capture_status"] = "capture_failed";
            result["message"] = ex.GetBaseException().Message;
            result["catalogue_sha256"] = Fingerprint(result);
            return result;
        }
    }

    private static Type? FindComponentManager()
    {
        foreach (Assembly assembly in AppDomain.CurrentDomain.GetAssemblies())
        {
            Type? type = assembly.GetType("Autodesk.Windows.ComponentManager", false, false);
            if (type != null) return type;
        }

        try
        {
            Assembly assembly = Assembly.Load("AdWindows");
            return assembly.GetType("Autodesk.Windows.ComponentManager", false, false);
        }
        catch
        {
            return null;
        }
    }

    private static Dictionary<string, object?>? CaptureItem(object item, int depth)
    {
        if (item == null || depth > MaximumDepth) return null;
        string id = FirstText(item, "Id", "Name", "AutomationName");
        string text = FirstText(item, "Text", "Title", "Name");
        string tooltip = FirstText(item, "ToolTip", "Tooltip", "ToolTipText");
        string command = FirstText(item, "CommandParameter", "CommandId", "CommandName");
        string typeName = item.GetType().FullName ?? item.GetType().Name;

        // Skip layout-only wrapper items with no useful command/title metadata.
        if (id.Length == 0 && text.Length == 0 && tooltip.Length == 0 &&
            command.Length == 0 && !typeName.IndexOf("Group", StringComparison.OrdinalIgnoreCase) >= 0)
            return null;

        var entry = new Dictionary<string, object?>
        {
            ["id"] = id,
            ["text"] = text,
            ["tooltip"] = tooltip,
            ["command_parameter"] = command,
            ["runtime_type"] = typeName,
            ["is_enabled"] = Boolean(Get(item, "IsEnabled")),
            ["is_visible"] = Boolean(Get(item, "IsVisible")),
            ["is_checked"] = Boolean(Get(item, "IsChecked")),
            ["is_checkable"] = Boolean(Get(item, "IsCheckable")),
            ["size"] = FirstText(item, "Size", "SizeDefinition"),
            ["show_text"] = Boolean(Get(item, "ShowText")),
            ["show_image"] = Boolean(Get(item, "ShowImage"))
        };

        object? children = Get(item, "Items") ?? Get(item, "Children");
        List<Dictionary<string, object?>> nested = new();
        foreach (object child in Enumerate(children))
        {
            var childEntry = CaptureItem(child, depth + 1);
            if (childEntry != null) nested.Add(childEntry);
        }
        if (nested.Count > 0) entry["children"] = nested;
        return entry;
    }

    private static object? Get(object? instance, string propertyName)
    {
        if (instance == null) return null;
        try
        {
            PropertyInfo? property = instance.GetType().GetProperty(
                propertyName, BindingFlags.Public | BindingFlags.Instance);
            return property?.GetIndexParameters().Length == 0
                ? property.GetValue(instance, null)
                : null;
        }
        catch
        {
            return null;
        }
    }

    private static IEnumerable<object> Enumerate(object? value)
    {
        if (value is IEnumerable sequence && value is not string)
        {
            foreach (object? item in sequence)
                if (item != null) yield return item;
        }
    }

    private static string FirstText(object? source, params string[] names)
    {
        foreach (string name in names)
        {
            string value = Text(Get(source, name), 500);
            if (value.Length > 0) return value;
        }
        return "";
    }

    private static string Text(object? value, int maximum)
    {
        if (value == null) return "";
        string text;
        try { text = value.ToString() ?? ""; }
        catch { return ""; }
        text = text.Replace("\0", "");
        return text.Length <= maximum ? text : text.Substring(0, maximum);
    }

    private static bool? Boolean(object? value)
    {
        if (value is bool boolean) return boolean;
        return null;
    }

    private static string Fingerprint(Dictionary<string, object?> result)
    {
        // A stable digest for the captured primitive catalogue. The timestamp
        // and current digest are excluded so identical ribbon states fingerprint equally.
        var material = new StringBuilder();
        foreach (string key in result.Keys.Where(k => k != "captured_at_utc" && k != "catalogue_sha256").OrderBy(k => k, StringComparer.Ordinal))
        {
            material.Append(key).Append('=').Append(Flatten(result[key])).Append('\n');
        }
        using SHA256 sha = SHA256.Create();
        byte[] hash = sha.ComputeHash(Encoding.UTF8.GetBytes(material.ToString()));
        return BitConverter.ToString(hash).Replace("-", "").ToLowerInvariant();
    }

    private static string Flatten(object? value)
    {
        if (value == null) return "null";
        if (value is IDictionary<string, object?> dictionary)
        {
            return "{" + string.Join(",", dictionary.OrderBy(p => p.Key, StringComparer.Ordinal)
                .Select(p => p.Key + ":" + Flatten(p.Value))) + "}";
        }
        if (value is IEnumerable<Dictionary<string, object?>> dictList)
            return "[" + string.Join(",", dictList.Select(Flatten)) + "]";
        if (value is IEnumerable<string> strings)
            return "[" + string.Join(",", strings) + "]";
        return Text(value, 2000);
    }
}
