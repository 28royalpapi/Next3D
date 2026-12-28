using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Text.Json;
using Autodesk.Revit.DB;
using Autodesk.Revit.UI;

namespace NextAI.Revit;

/// <summary>
/// Creates an editable 2D MEP schematic overlay from the shared NextAI MEP contract.
/// It uses native Revit DetailCurve and TextNote elements; it does not create calculated
/// Pipe/Duct systems or claim engineering coordination/compliance.
/// </summary>
internal static class RevitMEPDrawingBuilder
{
    private const double MillimetresPerFoot = 304.8;
    private const double DeviceRadiusMm = 75.0;
    private const double DeviceCrossHalfMm = 55.0;

    private sealed class PointSpec
    {
        public double XMm { get; set; }
        public double YMm { get; set; }
    }

    private sealed class RoomSpec
    {
        public string Id { get; set; } = "";
        public string Name { get; set; } = "";
        public double XMm { get; set; }
        public double YMm { get; set; }
        public double WidthMm { get; set; }
        public double DepthMm { get; set; }
    }

    private sealed class DeviceSpec
    {
        public string Id { get; set; } = "";
        public string Discipline { get; set; } = "";
        public string Kind { get; set; } = "";
        public string RoomId { get; set; } = "";
        public string Label { get; set; } = "";
        public double XMm { get; set; }
        public double YMm { get; set; }
    }

    private sealed class RouteSpec
    {
        public string Id { get; set; } = "";
        public string Discipline { get; set; } = "";
        public string Kind { get; set; } = "";
        public string Label { get; set; } = "";
        public string? FromDeviceId { get; set; }
        public string? ToDeviceId { get; set; }
        public List<PointSpec> Points { get; } = new();
    }

    private sealed class DrawingSpec
    {
        public string BuildingName { get; set; } = "";
        public string StoreyName { get; set; } = "";
        public string Jurisdiction { get; set; } = "";
        public double WidthMm { get; set; }
        public double DepthMm { get; set; }
        public List<string> Services { get; } = new();
        public List<RoomSpec> Rooms { get; } = new();
        public List<DeviceSpec> Devices { get; } = new();
        public List<RouteSpec> Routes { get; } = new();
    }

    private static readonly HashSet<string> ElectricalDevices = new(StringComparer.OrdinalIgnoreCase)
    {
        "lighting_point", "socket_outlet", "switch", "distribution_board", "special_load"
    };
    private static readonly HashSet<string> MechanicalDevices = new(StringComparer.OrdinalIgnoreCase)
    {
        "supply_grille", "return_grille", "extract_grille", "fan_coil",
        "split_unit", "outdoor_unit", "mechanical_fan", "air_terminal"
    };
    private static readonly HashSet<string> PlumbingDevices = new(StringComparer.OrdinalIgnoreCase)
    {
        "wc", "wash_basin", "shower", "bath", "kitchen_sink", "floor_drain",
        "water_heater", "cold_water_point", "hot_water_point", "soil_stack",
        "waste_stack", "vent_stack", "cleanout", "water_tank", "pump"
    };
    private static readonly HashSet<string> ElectricalRoutes = new(StringComparer.OrdinalIgnoreCase)
    {
        "lighting_circuit", "power_circuit", "containment"
    };
    private static readonly HashSet<string> MechanicalRoutes = new(StringComparer.OrdinalIgnoreCase)
    {
        "supply_duct", "return_duct", "extract_duct", "refrigerant_pair"
    };
    private static readonly HashSet<string> PlumbingRoutes = new(StringComparer.OrdinalIgnoreCase)
    {
        "cold_water", "hot_water", "soil", "waste", "vent", "rainwater"
    };

    internal static IReadOnlyDictionary<string, object> Build(
        UIApplication uiapp, string contractJson, bool userApproved)
    {
        if (!userApproved)
            throw new InvalidOperationException("The MEP schematic must be explicitly approved before creating Revit detail elements.");
        if (uiapp?.ActiveUIDocument?.Document is not Document document)
            throw new InvalidOperationException("Open a Revit project before creating an MEP schematic.");
        if (document.IsModifiable)
            throw new InvalidOperationException("The Revit document is already inside another transaction.");

        DrawingSpec spec = ParseAndValidate(contractJson);
        if (document.ActiveView is not ViewPlan view || view.GenLevel is null)
            throw new InvalidOperationException("The active Revit view must be a floor plan with an associated level.");
        if (!string.IsNullOrWhiteSpace(spec.StoreyName) &&
            !string.Equals(view.GenLevel.Name, spec.StoreyName, StringComparison.OrdinalIgnoreCase))
            throw new InvalidOperationException(
                "The active Revit plan is on level '" + view.GenLevel.Name +
                "', but the approved MEP contract targets '" + spec.StoreyName +
                "'. Activate the matching floor plan; NextAI will not silently draw on another storey.");

        TextNoteType? textType = new FilteredElementCollector(document)
            .OfClass(typeof(TextNoteType)).Cast<TextNoteType>().FirstOrDefault();
        if (textType is null)
            throw new InvalidOperationException("The active Revit project has no TextNoteType; load or create a text type before drawing the MEP schematic.");

        var created = new List<ElementId>();
        var createdUniqueIds = new List<string>();
        int routeCurveCount = 0;
        int deviceCurveCount = 0;
        int roomCurveCount = 0;
        int textCount = 0;
        double z = view.GenLevel.Elevation;

        using (Transaction transaction = new Transaction(document, "NextAI: create native MEP schematic overlay"))
        {
            transaction.Start();
            try
            {
                foreach (RoomSpec room in spec.Rooms)
                {
                    double x1 = room.XMm;
                    double y1 = room.YMm;
                    double x2 = room.XMm + room.WidthMm;
                    double y2 = room.YMm + room.DepthMm;
                    AddLine(document, view, x1, y1, x2, y1, z, created, createdUniqueIds);
                    AddLine(document, view, x2, y1, x2, y2, z, created, createdUniqueIds);
                    AddLine(document, view, x2, y2, x1, y2, z, created, createdUniqueIds);
                    AddLine(document, view, x1, y2, x1, y1, z, created, createdUniqueIds);
                    roomCurveCount += 4;
                    AddText(document, view, textType.Id, room.Name, x1 + 80, y1 + 80, z, created, createdUniqueIds);
                    textCount++;
                }

                foreach (RouteSpec route in spec.Routes)
                {
                    for (int i = 1; i < route.Points.Count; i++)
                    {
                        PointSpec start = route.Points[i - 1];
                        PointSpec end = route.Points[i];
                        AddLine(document, view, start.XMm, start.YMm, end.XMm, end.YMm,
                            z, created, createdUniqueIds);
                        routeCurveCount++;
                    }
                    PointSpec labelPoint = route.Points[0];
                    string label = string.IsNullOrWhiteSpace(route.Label) ? route.Id : route.Id + "  " + route.Label;
                    AddText(document, view, textType.Id, label,
                        labelPoint.XMm + 120, labelPoint.YMm + 120, z, created, createdUniqueIds);
                    textCount++;
                }

                foreach (DeviceSpec device in spec.Devices)
                {
                    AddDevice(document, view, device, textType.Id, z, created, createdUniqueIds);
                    deviceCurveCount += 4;
                    textCount++;
                }

                string title = spec.BuildingName + " — " + spec.StoreyName + " — MEP schematic (" + spec.Jurisdiction + ")";
                AddText(document, view, textType.Id, title, 0, spec.DepthMm + 300, z, created, createdUniqueIds);
                textCount++;
                document.Regenerate();
                transaction.Commit();
            }
            catch
            {
                if (transaction.GetStatus() == TransactionStatus.Started)
                    transaction.RollBack();
                throw;
            }
        }

        foreach (ElementId id in created)
            if (document.GetElement(id) is not DetailCurve && document.GetElement(id) is not TextNote)
                throw new InvalidOperationException("Revit did not retain every created native MEP schematic element.");

        return new Dictionary<string, object>
        {
            ["native_element_ids"] = created.Select(IdText).ToArray(),
            ["native_unique_ids"] = createdUniqueIds.ToArray(),
            ["host"] = "revit",
            ["active_view"] = view.Name,
            ["active_level"] = view.GenLevel.Name,
            ["building_name"] = spec.BuildingName,
            ["storey_name"] = spec.StoreyName,
            ["services"] = spec.Services.ToArray(),
            ["room_reference_detail_curve_count"] = roomCurveCount,
            ["route_detail_curve_count"] = routeCurveCount,
            ["device_symbol_detail_curve_count"] = deviceCurveCount,
            ["text_note_count"] = textCount,
            ["native_element_count"] = created.Count,
            ["deliverable"] = "editable Revit DetailCurve and TextNote MEP schematic overlay",
            ["engineering_validation"] = "not_performed",
            ["required_before_construction"] = true,
            ["limitations"] = new[]
            {
                "This tool creates native 2D Revit detail elements only; it does not create Pipe, Duct, CableTray, Conduit or connected MEP systems.",
                "No pipe sizing, duct sizing, pressure loss, load calculation, code compliance or clash validation is performed.",
                "The active floor plan must match the approved storey name. The source contract must supply all device and route coordinates."
            }
        };
    }

    private static DrawingSpec ParseAndValidate(string json)
    {
        using JsonDocument document = JsonDocument.Parse(json);
        JsonElement root = document.RootElement;
        if (ReadString(root, "schema_version") != "1.0.0" ||
            ReadString(root, "drawing_type") != "coordinated_mep_floor_plan" ||
            ReadString(root, "units") != "mm")
            throw new InvalidDataException("Unsupported NextAI coordinated MEP contract or units.");
        if (!root.GetProperty("approval_required").GetBoolean())
            throw new InvalidDataException("The MEP contract must require explicit user approval.");
        JsonElement engineering = root.GetProperty("engineering_validation");
        if (ReadString(engineering, "status") != "not_performed" ||
            !engineering.GetProperty("required_before_construction").GetBoolean())
            throw new InvalidDataException("The MEP contract must disclose outstanding engineering validation.");

        JsonElement envelope = root.GetProperty("envelope");
        var spec = new DrawingSpec
        {
            BuildingName = ReadString(root, "building_name"),
            StoreyName = ReadString(root, "storey_name"),
            Jurisdiction = ReadString(root, "jurisdiction"),
            WidthMm = envelope.GetProperty("width_mm").GetDouble(),
            DepthMm = envelope.GetProperty("depth_mm").GetDouble()
        };
        if (spec.WidthMm <= 0 || spec.DepthMm <= 0 || spec.WidthMm > 100000 || spec.DepthMm > 100000)
            throw new InvalidDataException("The MEP envelope must have positive, bounded dimensions in millimetres.");

        foreach (JsonElement service in root.GetProperty("services").EnumerateArray())
            spec.Services.Add(service.GetString() ?? "");

        foreach (JsonElement room in root.GetProperty("room_reference").EnumerateArray())
        {
            JsonElement rect = room.GetProperty("rect");
            spec.Rooms.Add(new RoomSpec
            {
                Id = ReadString(room, "id"),
                Name = ReadString(room, "name"),
                XMm = rect.GetProperty("x_mm").GetDouble(),
                YMm = rect.GetProperty("y_mm").GetDouble(),
                WidthMm = rect.GetProperty("width_mm").GetDouble(),
                DepthMm = rect.GetProperty("depth_mm").GetDouble()
            });
        }

        foreach (JsonElement element in root.GetProperty("elements").EnumerateArray())
        {
            spec.Devices.Add(new DeviceSpec
            {
                Id = ReadString(element, "id"),
                Discipline = ReadString(element, "discipline").Trim().ToLowerInvariant(),
                Kind = ReadString(element, "kind").Trim().ToLowerInvariant(),
                RoomId = ReadString(element, "room_id"),
                Label = ReadString(element, "label"),
                XMm = element.GetProperty("x_mm").GetDouble(),
                YMm = element.GetProperty("y_mm").GetDouble()
            });
        }

        foreach (JsonElement route in root.GetProperty("routes").EnumerateArray())
        {
            var item = new RouteSpec
            {
                Id = ReadString(route, "id"),
                Discipline = ReadString(route, "discipline").Trim().ToLowerInvariant(),
                Kind = ReadString(route, "kind").Trim().ToLowerInvariant(),
                Label = ReadString(route, "label"),
                FromDeviceId = ReadOptionalString(route, "from_device_id"),
                ToDeviceId = ReadOptionalString(route, "to_device_id")
            };
            foreach (JsonElement point in route.GetProperty("points").EnumerateArray())
                item.Points.Add(new PointSpec
                {
                    XMm = point.GetProperty("x_mm").GetDouble(),
                    YMm = point.GetProperty("y_mm").GetDouble()
                });
            spec.Routes.Add(item);
        }

        Validate(spec);
        return spec;
    }

    private static void Validate(DrawingSpec spec)
    {
        if (string.IsNullOrWhiteSpace(spec.BuildingName) || string.IsNullOrWhiteSpace(spec.StoreyName))
            throw new InvalidDataException("The MEP contract must identify its building and storey.");
        if (spec.Services.Count == 0 || spec.Rooms.Count == 0 || spec.Devices.Count == 0 || spec.Routes.Count == 0)
            throw new InvalidDataException("The MEP contract must include services, room references, devices and routes.");
        if (spec.Services.Distinct(StringComparer.OrdinalIgnoreCase).Count() != spec.Services.Count ||
            spec.Services.Any(service => service is not ("electrical" or "mechanical" or "plumbing")))
            throw new InvalidDataException("The MEP services array contains a duplicate or unsupported discipline.");

        var roomIds = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        foreach (RoomSpec room in spec.Rooms)
        {
            if (string.IsNullOrWhiteSpace(room.Id) || !roomIds.Add(room.Id) ||
                room.WidthMm <= 0 || room.DepthMm <= 0 ||
                !Inside(room.XMm, room.YMm, spec) ||
                !Inside(room.XMm + room.WidthMm, room.YMm + room.DepthMm, spec))
                throw new InvalidDataException("The MEP room reference contains a duplicate ID or invalid/out-of-envelope rectangle.");
        }

        var deviceIds = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        foreach (DeviceSpec device in spec.Devices)
        {
            RoomSpec? room = spec.Rooms.FirstOrDefault(item =>
                string.Equals(item.Id, device.RoomId, StringComparison.OrdinalIgnoreCase));
            if (string.IsNullOrWhiteSpace(device.Id) || !deviceIds.Add(device.Id) ||
                !Inside(device.XMm, device.YMm, spec) || room is null ||
                device.XMm < room.XMm || device.YMm < room.YMm ||
                device.XMm > room.XMm + room.WidthMm || device.YMm > room.YMm + room.DepthMm)
                throw new InvalidDataException("The MEP device contains a duplicate ID, invalid room reference or point outside its assigned room.");
            if (!spec.Services.Contains(device.Discipline, StringComparer.OrdinalIgnoreCase))
                throw new InvalidDataException("The MEP device discipline is not listed in the approved services array.");
            HashSet<string> allowed = device.Discipline switch
            {
                "electrical" => ElectricalDevices,
                "mechanical" => MechanicalDevices,
                "plumbing" => PlumbingDevices,
                _ => throw new InvalidDataException("Unsupported MEP device discipline: " + device.Discipline)
            };
            if (!allowed.Contains(device.Kind))
                throw new InvalidDataException("Unsupported " + device.Discipline + " device kind: " + device.Kind);
        }

        var routeIds = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        foreach (RouteSpec route in spec.Routes)
        {
            if (string.IsNullOrWhiteSpace(route.Id) || !routeIds.Add(route.Id) || route.Points.Count < 2 || route.Points.Count > 512)
                throw new InvalidDataException("The MEP route has a duplicate ID or invalid point count.");
            HashSet<string> allowed = route.Discipline switch
            {
                "electrical" => ElectricalRoutes,
                "mechanical" => MechanicalRoutes,
                "plumbing" => PlumbingRoutes,
                _ => throw new InvalidDataException("Unsupported MEP route discipline: " + route.Discipline)
            };
            if (!allowed.Contains(route.Kind))
                throw new InvalidDataException("Unsupported " + route.Discipline + " route kind: " + route.Kind);
            if (!spec.Services.Contains(route.Discipline, StringComparer.OrdinalIgnoreCase))
                throw new InvalidDataException("The MEP route discipline is not listed in the approved services array.");
            if (route.Points.Any(point => !Inside(point.XMm, point.YMm, spec)))
                throw new InvalidDataException("MEP route " + route.Id + " leaves the approved building envelope.");
            for (int pointIndex = 1; pointIndex < route.Points.Count; pointIndex++)
            {
                if (DistanceMm(route.Points[pointIndex - 1], route.Points[pointIndex]) <= 0.01)
                    throw new InvalidDataException("MEP route " + route.Id + " contains a zero-length segment.");
            }
            if (!string.IsNullOrWhiteSpace(route.FromDeviceId))
            {
                if (!deviceIds.Contains(route.FromDeviceId))
                    throw new InvalidDataException("MEP route " + route.Id + " references an unknown from_device_id.");
                DeviceSpec from = spec.Devices.First(item =>
                    string.Equals(item.Id, route.FromDeviceId, StringComparison.OrdinalIgnoreCase));
                if (DistanceMm(route.Points[0], from) > 100)
                    throw new InvalidDataException("MEP route " + route.Id + " does not start within 100 mm of its from_device_id.");
            }
            if (!string.IsNullOrWhiteSpace(route.ToDeviceId))
            {
                if (!deviceIds.Contains(route.ToDeviceId))
                    throw new InvalidDataException("MEP route " + route.Id + " references an unknown to_device_id.");
                DeviceSpec to = spec.Devices.First(item =>
                    string.Equals(item.Id, route.ToDeviceId, StringComparison.OrdinalIgnoreCase));
                if (DistanceMm(route.Points[route.Points.Count - 1], to) > 100)
                    throw new InvalidDataException("MEP route " + route.Id + " does not end within 100 mm of its to_device_id.");
            }
        }
    }

    private static double DistanceMm(PointSpec point, DeviceSpec device)
    {
        double dx = point.XMm - device.XMm;
        double dy = point.YMm - device.YMm;
        return Math.Sqrt(dx * dx + dy * dy);
    }

    private static double DistanceMm(PointSpec left, PointSpec right)
    {
        double dx = left.XMm - right.XMm;
        double dy = left.YMm - right.YMm;
        return Math.Sqrt(dx * dx + dy * dy);
    }

    private static bool Inside(double x, double y, DrawingSpec spec) =>
        x >= 0 && y >= 0 && x <= spec.WidthMm && y <= spec.DepthMm;

    private static XYZ Point(double xMm, double yMm, double z) =>
        new(xMm / MillimetresPerFoot, yMm / MillimetresPerFoot, z);

    private static void AddLine(Document document, ViewPlan view,
        double x1, double y1, double x2, double y2, double z,
        List<ElementId> ids, List<string> uniqueIds)
    {
        XYZ start = Point(x1, y1, z);
        XYZ end = Point(x2, y2, z);
        if (start.DistanceTo(end) <= 1e-8)
            throw new InvalidDataException("A MEP schematic segment has zero length.");
        DetailCurve curve = document.Create.NewDetailCurve(view, Line.CreateBound(start, end));
        ids.Add(curve.Id);
        uniqueIds.Add(curve.UniqueId);
    }

    private static void AddDevice(Document document, ViewPlan view, DeviceSpec device,
        ElementId textTypeId, double z, List<ElementId> ids, List<string> uniqueIds)
    {
        XYZ center = Point(device.XMm, device.YMm, z);
        double radius = DeviceRadiusMm / MillimetresPerFoot;
        Arc first = Arc.Create(center, radius, 0, Math.PI, XYZ.BasisX, XYZ.BasisY);
        Arc second = Arc.Create(center, radius, Math.PI, 2 * Math.PI, XYZ.BasisX, XYZ.BasisY);
        foreach (Arc arc in new[] { first, second })
        {
            DetailCurve detail = document.Create.NewDetailCurve(view, arc);
            ids.Add(detail.Id);
            uniqueIds.Add(detail.UniqueId);
        }
        AddLine(document, view, device.XMm - DeviceCrossHalfMm, device.YMm,
            device.XMm + DeviceCrossHalfMm, device.YMm, z, ids, uniqueIds);
        AddLine(document, view, device.XMm, device.YMm - DeviceCrossHalfMm,
            device.XMm, device.YMm + DeviceCrossHalfMm, z, ids, uniqueIds);
        string label = string.IsNullOrWhiteSpace(device.Label) ? device.Id : device.Id + "  " + device.Label;
        AddText(document, view, textTypeId, label,
            device.XMm + DeviceRadiusMm + 40, device.YMm + DeviceRadiusMm + 40,
            z, ids, uniqueIds);
    }

    private static void AddText(Document document, ViewPlan view, ElementId textTypeId,
        string text, double xMm, double yMm, double z,
        List<ElementId> ids, List<string> uniqueIds)
    {
        TextNote note = TextNote.Create(document, view.Id,
            Point(xMm, yMm, z), 1600 / MillimetresPerFoot,
            text, textTypeId);
        ids.Add(note.Id);
        uniqueIds.Add(note.UniqueId);
    }

    private static string IdText(ElementId id)
    {
#if NET8_0_OR_GREATER
        return id.Value.ToString(CultureInfo.InvariantCulture);
#else
        return id.IntegerValue.ToString(CultureInfo.InvariantCulture);
#endif
    }

    private static string ReadString(JsonElement value, string property) =>
        value.ValueKind == JsonValueKind.Object &&
        value.TryGetProperty(property, out JsonElement node) &&
        node.ValueKind == JsonValueKind.String
            ? node.GetString() ?? "" : "";

    private static string? ReadOptionalString(JsonElement value, string property) =>
        value.ValueKind == JsonValueKind.Object &&
        value.TryGetProperty(property, out JsonElement node) &&
        node.ValueKind == JsonValueKind.String
            ? node.GetString() : null;
}
