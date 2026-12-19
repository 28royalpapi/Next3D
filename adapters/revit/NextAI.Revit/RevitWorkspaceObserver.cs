using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using Autodesk.Revit.DB;
using Autodesk.Revit.DB.Architecture;
using Autodesk.Revit.UI;
using NextAI.DotNetWorkspace;

namespace NextAI.Revit;

/// <summary>
/// Observes Revit's active document on its supported Idling callback and
/// publishes element identities, categories, bounds, selection and view state.
/// No Revit API object is accessed after the snapshot is serialised.
/// </summary>
internal static class RevitWorkspaceObserver
{
    private static DateTime _lastPublishUtc = DateTime.MinValue;
    private static bool _publishing;

    internal static async Task PublishAsync(UIApplication uiapp, string applicationVersion, bool force = false)
    {
        if (_publishing || (!force && (DateTime.UtcNow - _lastPublishUtc).TotalMilliseconds < 1200)) return;
        UIDocument? uidoc = uiapp.ActiveUIDocument;
        Document? doc = uidoc?.Document;
        if (doc is null) return;
        _publishing = true;
        _lastPublishUtc = DateTime.UtcNow;
        try
        {
            // Revit API reads and the main HWND must be captured on the Idling thread.
            object snapshot = Capture(uiapp, uidoc, applicationVersion);
            IntPtr hostWindow = uiapp.MainWindowHandle;
            // PrintWindow is synchronous; keep that work off Revit's UI thread.
            var image = await Task.Run(() => NativeViewportCapture.CaptureWindow(
                hostWindow, "Revit main application window")).ConfigureAwait(false);
            snapshot = NativeViewportCapture.AttachViewportImage(snapshot, image);
            await BrokerRegistration.RegisterAsync(applicationVersion).ConfigureAwait(false);
            await LiveWorkspaceClient.PublishWorkspaceAsync("revit", snapshot).ConfigureAwait(false);
        }
        catch
        {
            // A failed observation must never interrupt Revit's Idling cycle.
        }
        finally { _publishing = false; }
    }

    internal static bool PublishCurrentNow(UIApplication uiapp, string applicationVersion)
    {
        UIDocument? uidoc = uiapp.ActiveUIDocument;
        if (uidoc?.Document is null) return false;
        // Synchronous refresh is used during a native Revit transaction to check
        // the model revision. Keep window capture on the regular Idling poll.
        BrokerRegistration.RegisterAsync(applicationVersion).GetAwaiter().GetResult();
        bool published = LiveWorkspaceClient.PublishWorkspaceAsync("revit", Capture(uiapp, uidoc, applicationVersion)).GetAwaiter().GetResult();
        if (published) _lastPublishUtc = DateTime.UtcNow;
        return published;
    }


    private static object[] CapturePostableCommands(UIApplication uiapp)
    {
        return Enum.GetValues(typeof(PostableCommand)).Cast<PostableCommand>()
            .Select(command =>
            {
                bool canPost = false;
                try
                {
                    RevitCommandId? commandId = RevitCommandId.LookupPostableCommandId(command);
                    canPost = commandId is not null && uiapp.CanPostCommand(commandId);
                }
                catch
                {
                    // Some API-postable commands are unavailable in the current project/UI state.
                }
                return new
                {
                    id = command.ToString(),
                    can_post_in_current_context = canPost
                };
            })
            .OrderBy(item => item.id, StringComparer.Ordinal)
            .ToArray();
    }

    private static object Capture(UIApplication uiapp, UIDocument uidoc, string version)
    {
        Document doc = uidoc.Document;
        View view = doc.ActiveView;
        var objects = new List<object>();
        int reportedCount = 0;
        foreach (Element element in new FilteredElementCollector(doc).WhereElementIsNotElementType())
        {
            reportedCount++;
            if (objects.Count >= 1500) continue;
            var item = new Dictionary<string, object?>
            {
                ["id"] = element.UniqueId,
                ["label"] = element.Name,
                ["type"] = element.GetType().Name,
                ["category"] = element.Category?.Name ?? "uncategorized",
                ["element_id"] = RevitElementIdCompat.ToInt64(element.Id)
            };
            try
            {
                BoundingBoxXYZ? bounds = element.get_BoundingBox(view) ?? element.get_BoundingBox(null);
                if (bounds is not null)
                {
                    item["bounds_internal_feet"] = new
                    {
                        min = new[] { bounds.Min.X, bounds.Min.Y, bounds.Min.Z },
                        max = new[] { bounds.Max.X, bounds.Max.Y, bounds.Max.Z }
                    };
                }
            }
            catch { item["bounds_unavailable"] = true; }

            if (element is FamilyInstance family)
            {
                item["family"] = family.Symbol?.FamilyName ?? "";
                item["type_name"] = family.Symbol?.Name ?? "";
                item["level"] = family.LevelId == ElementId.InvalidElementId
                    ? ""
                    : doc.GetElement(family.LevelId)?.Name ?? "";
                if (family.Host != null)
                    item["host_wall_unique_id"] = family.Host.UniqueId;
            }
            if (element.Location is LocationPoint point)
                item["location_internal_feet"] = new[] { point.Point.X, point.Point.Y, point.Point.Z };
            else if (element.Location is LocationCurve curve)
                item["curve_endpoints_internal_feet"] = new[]
                {
                    new[] { curve.Curve.GetEndPoint(0).X, curve.Curve.GetEndPoint(0).Y, curve.Curve.GetEndPoint(0).Z },
                    new[] { curve.Curve.GetEndPoint(1).X, curve.Curve.GetEndPoint(1).Y, curve.Curve.GetEndPoint(1).Z }
                };
            objects.Add(item);
        }

        var selection = uidoc.Selection.GetElementIds()
            .Take(200)
            .Select(id => new { id = doc.GetElement(id)?.UniqueId ?? id.ToString() })
            .ToArray();
        var nativeCatalogue = new
        {
            levels = new FilteredElementCollector(doc).OfClass(typeof(Level)).Cast<Level>()
                .OrderBy(level => level.Elevation).Take(200)
                .Select(level => new
                {
                    unique_id = level.UniqueId,
                    name = level.Name,
                    elevation_internal_feet = level.Elevation
                }).ToArray(),
            wall_types = new FilteredElementCollector(doc).OfClass(typeof(WallType)).Cast<WallType>()
                .Where(type => type.Kind == WallKind.Basic).Take(200)
                .Select(type => new
                {
                    unique_id = type.UniqueId,
                    name = type.Name,
                    width_internal_feet = type.Width,
                    kind = type.Kind.ToString()
                }).ToArray(),
            floor_types = new FilteredElementCollector(doc).OfClass(typeof(FloorType)).Cast<FloorType>()
                .Take(200)
                .Select(type => new
                {
                    unique_id = type.UniqueId,
                    name = type.Name,
                    is_foundation_slab = type.IsFoundationSlab
                }).ToArray(),
            ceiling_types = new FilteredElementCollector(doc).OfClass(typeof(CeilingType)).Cast<CeilingType>()
                .Take(200)
                .Select(type => new
                {
                    unique_id = type.UniqueId,
                    name = type.Name
                }).ToArray(),
            roof_types = new FilteredElementCollector(doc).OfClass(typeof(RoofType)).Cast<RoofType>()
                .Take(200)
                .Select(type => new
                {
                    unique_id = type.UniqueId,
                    name = type.Name
                }).ToArray(),
            stair_types = new FilteredElementCollector(doc).OfClass(typeof(StairsType)).Cast<StairsType>()
                .Take(200)
                .Select(type => new
                {
                    unique_id = type.UniqueId,
                    name = type.Name,
                    minimum_run_width_mm = UnitUtils.ConvertFromInternalUnits(type.MinRunWidth, UnitTypeId.Millimeters),
                    minimum_tread_depth_mm = UnitUtils.ConvertFromInternalUnits(type.MinTreadDepth, UnitTypeId.Millimeters),
                    maximum_riser_height_mm = UnitUtils.ConvertFromInternalUnits(type.MaxRiserHeight, UnitTypeId.Millimeters)
                }).ToArray(),
            structural_symbols = new FilteredElementCollector(doc).OfClass(typeof(FamilySymbol)).Cast<FamilySymbol>()
                .Where(symbol => symbol.Category != null &&
                    (RevitElementIdCompat.ToInt64(symbol.Category.Id) == (int)BuiltInCategory.OST_StructuralFraming ||
                     RevitElementIdCompat.ToInt64(symbol.Category.Id) == (int)BuiltInCategory.OST_StructuralColumns))
                .Take(400)
                .Select(symbol => new
                {
                    unique_id = symbol.UniqueId,
                    name = symbol.Name,
                    family_name = symbol.FamilyName,
                    category = symbol.Category!.Name,
                    category_kind = RevitElementIdCompat.ToInt64(symbol.Category!.Id) == (int)BuiltInCategory.OST_StructuralFraming
                        ? "beam" : "column",
                    category_id = RevitElementIdCompat.ToInt64(symbol.Category!.Id),
                    placement_type = symbol.Family?.FamilyPlacementType.ToString() ?? "unknown",
                    is_active = symbol.IsActive
                }).ToArray(),
            family_symbols = new FilteredElementCollector(doc).OfClass(typeof(FamilySymbol)).Cast<FamilySymbol>()
                .Where(symbol => symbol.Category != null &&
                    (RevitElementIdCompat.ToInt64(symbol.Category.Id) == (int)BuiltInCategory.OST_Doors ||
                     RevitElementIdCompat.ToInt64(symbol.Category.Id) == (int)BuiltInCategory.OST_Windows))
                .Take(400)
                .Select(symbol => new
                {
                    unique_id = symbol.UniqueId,
                    name = symbol.Name,
                    family_name = symbol.FamilyName,
                    category = symbol.Category!.Name,
                    category_kind = RevitElementIdCompat.ToInt64(symbol.Category!.Id) == (int)BuiltInCategory.OST_Doors ? "door" : "window",
                    category_id = RevitElementIdCompat.ToInt64(symbol.Category!.Id),
                    placement_type = symbol.Family?.FamilyPlacementType.ToString() ?? "unknown",
                    is_active = symbol.IsActive
                }).ToArray()
        };
        return new
        {
            application_name = "Autodesk Revit",
            application_version = version,
            document = new
            {
                id = string.IsNullOrWhiteSpace(doc.PathName) ? doc.Title : doc.PathName,
                name = doc.Title,
                path = doc.PathName,
                persistent_id = doc.ProjectInformation?.UniqueId ?? doc.Title,
                is_workshared = doc.IsWorkshared
            },
            units = new { length = "internal feet", area = "internal square feet" },
            coordinate_system = new { name = "Revit internal project coordinates" },
            active_view = new
            {
                id = view.UniqueId,
                name = view.Name,
                type = view.ViewType.ToString(),
                scale = view.Scale,
                detail_level = view.DetailLevel.ToString()
            },
            selection,
            active_command = "",
            objects,
            native_command_catalogue = new
            {
                source = "Autodesk.Revit.UI.PostableCommand",
                commands = CapturePostableCommands(uiapp),
                command_count = Enum.GetValues(typeof(PostableCommand)).Length,
                context_note = "can_post_in_current_context is an availability check, not permission to execute; commands requiring a selection, view, transaction or dialog may be unavailable until their context exists."
            },
            native_catalogue = nativeCatalogue,
            object_count = reportedCount,
            objects_truncated = reportedCount > objects.Count,
            viewport_image = NativeViewportCapture.CaptureWindow(
                uiapp.MainWindowHandle, "Revit main application window"),
            workspace_summary = new { source = "Revit native DB/API observer + native viewport capture" }
        };
    }
}
