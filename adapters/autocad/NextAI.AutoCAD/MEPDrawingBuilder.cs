using System;
using System.Collections.Generic;
using System.Linq;
using System.Text.Json;
using Autodesk.AutoCAD.ApplicationServices;
using Autodesk.AutoCAD.Colors;
using Color = Autodesk.AutoCAD.Colors.Color;
using Autodesk.AutoCAD.DatabaseServices;
using Autodesk.AutoCAD.Geometry;

namespace NextAI.AutoCAD;

/// <summary>
/// Creates an editable 2D MEP schematic overlay in the active DWG.
/// This is not a calculated, coordinated or code-compliant services design.
/// </summary>
public static class MEPDrawingBuilder
{
    public sealed class PointSpec
    {
        public double XMm { get; set; }
        public double YMm { get; set; }
    }

    public sealed class RoomSpec
    {
        public string Id { get; set; } = "";
        public string Name { get; set; } = "";
        public double XMm { get; set; }
        public double YMm { get; set; }
        public double WidthMm { get; set; }
        public double DepthMm { get; set; }
    }

    public sealed class DeviceSpec
    {
        public string Id { get; set; } = "";
        public string Discipline { get; set; } = "";
        public string Kind { get; set; } = "";
        public string RoomId { get; set; } = "";
        public string Label { get; set; } = "";
        public double XMm { get; set; }
        public double YMm { get; set; }
    }

    public sealed class RouteSpec
    {
        public string Id { get; set; } = "";
        public string Discipline { get; set; } = "";
        public string Kind { get; set; } = "";
        public string Label { get; set; } = "";
        public string? FromDeviceId { get; set; }
        public string? ToDeviceId { get; set; }
        public List<PointSpec> Points { get; set; } = new();
    }

    public sealed class DrawingSpec
    {
        public string BuildingName { get; set; } = "";
        public string StoreyName { get; set; } = "";
        public string Jurisdiction { get; set; } = "";
        public double WidthMm { get; set; }
        public double DepthMm { get; set; }
        public List<string> Services { get; set; } = new();
        public Dictionary<string, string> Standards { get; set; } = new(StringComparer.OrdinalIgnoreCase);
        public List<RoomSpec> Rooms { get; set; } = new();
        public List<DeviceSpec> Devices { get; set; } = new();
        public List<RouteSpec> Routes { get; set; } = new();
    }

    private sealed class LayerSpec
    {
        public string Name { get; }
        public short Aci { get; }
        public LayerSpec(string name, short aci) { Name = name; Aci = aci; }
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

    public static DrawingSpec FromContractJson(string json)
    {
        using JsonDocument document = JsonDocument.Parse(json);
        JsonElement root = document.RootElement;
        if (root.GetProperty("schema_version").GetString() != "1.0.0" ||
            root.GetProperty("drawing_type").GetString() != "coordinated_mep_floor_plan" ||
            root.GetProperty("units").GetString() != "mm")
            throw new InvalidOperationException("Unsupported NextAI MEP drawing contract or units.");
        if (!root.GetProperty("approval_required").GetBoolean())
            throw new InvalidOperationException("The MEP drawing contract must require explicit user approval.");
        JsonElement validation = root.GetProperty("engineering_validation");
        if (validation.GetProperty("status").GetString() != "not_performed" ||
            !validation.GetProperty("required_before_construction").GetBoolean())
            throw new InvalidOperationException("The MEP contract must disclose that engineering validation is outstanding.");

        JsonElement envelope = root.GetProperty("envelope");
        var spec = new DrawingSpec
        {
            BuildingName = root.GetProperty("building_name").GetString() ?? "",
            StoreyName = root.GetProperty("storey_name").GetString() ?? "",
            Jurisdiction = root.GetProperty("jurisdiction").GetString() ?? "",
            WidthMm = envelope.GetProperty("width_mm").GetDouble(),
            DepthMm = envelope.GetProperty("depth_mm").GetDouble(),
            Services = root.GetProperty("services").EnumerateArray().Select(x => x.GetString() ?? "").ToList()
        };
        foreach (JsonProperty standard in root.GetProperty("standards").EnumerateObject())
            spec.Standards[standard.Name] = standard.Value.GetString() ?? "";

        foreach (JsonElement room in root.GetProperty("room_reference").EnumerateArray())
        {
            JsonElement rect = room.GetProperty("rect");
            spec.Rooms.Add(new RoomSpec
            {
                Id = room.GetProperty("id").GetString() ?? "",
                Name = room.GetProperty("name").GetString() ?? "",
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
                Id = element.GetProperty("id").GetString() ?? "",
                Discipline = (element.GetProperty("discipline").GetString() ?? "").Trim().ToLowerInvariant(),
                Kind = (element.GetProperty("kind").GetString() ?? "").Trim().ToLowerInvariant(),
                RoomId = element.GetProperty("room_id").GetString() ?? "",
                Label = element.GetProperty("label").GetString() ?? "",
                XMm = element.GetProperty("x_mm").GetDouble(),
                YMm = element.GetProperty("y_mm").GetDouble()
            });
        }

        foreach (JsonElement route in root.GetProperty("routes").EnumerateArray())
        {
            var item = new RouteSpec
            {
                Id = route.GetProperty("id").GetString() ?? "",
                Discipline = (route.GetProperty("discipline").GetString() ?? "").Trim().ToLowerInvariant(),
                Kind = (route.GetProperty("kind").GetString() ?? "").Trim().ToLowerInvariant(),
                Label = route.GetProperty("label").GetString() ?? "",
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

    public static IReadOnlyDictionary<string, object> Build(Document document, DrawingSpec spec, bool userApproved)
    {
        if (!userApproved)
            throw new InvalidOperationException("The MEP schematic must be reviewed and explicitly approved before creating DWG entities.");
        if (document == null) throw new ArgumentNullException(nameof(document));
        Validate(spec);

        Database db = document.Database;
        var created = new List<ObjectId>();
        using (document.LockDocument())
        using (Transaction tr = db.TransactionManager.StartTransaction())
        {
            try
            {
                var layerIds = new Dictionary<string, ObjectId>(StringComparer.OrdinalIgnoreCase);
                foreach (LayerSpec layer in AllLayers())
                    if (spec.Services.Contains(DisciplineForLayer(layer.Name), StringComparer.OrdinalIgnoreCase))
                        layerIds[layer.Name] = EnsureLayer(db, tr, layer.Name, layer.Aci);
                ObjectId roomReferenceLayer = EnsureLayer(db, tr, "NEXTAI-MEP-ROOM-REFERENCE", 8);

                BlockTable blockTable = (BlockTable)tr.GetObject(db.BlockTableId, OpenMode.ForRead);
                BlockTableRecord modelSpace = (BlockTableRecord)tr.GetObject(
                    blockTable[BlockTableRecord.ModelSpace], OpenMode.ForWrite);

                foreach (RoomSpec room in spec.Rooms)
                {
                    var outline = new Polyline();
                    outline.AddVertexAt(0, new Point2d(room.XMm, room.YMm), 0, 0, 0);
                    outline.AddVertexAt(1, new Point2d(room.XMm + room.WidthMm, room.YMm), 0, 0, 0);
                    outline.AddVertexAt(2, new Point2d(room.XMm + room.WidthMm, room.YMm + room.DepthMm), 0, 0, 0);
                    outline.AddVertexAt(3, new Point2d(room.XMm, room.YMm + room.DepthMm), 0, 0, 0);
                    outline.Closed = true;
                    outline.LayerId = roomReferenceLayer;
                    Append(modelSpace, tr, outline, created);
                    AddLabel(modelSpace, tr, room.Name, room.XMm + 80, room.YMm + 80,
                        120, roomReferenceLayer, created);
                }

                foreach (RouteSpec route in spec.Routes)
                {
                    string layerName = LayerForRoute(route.Discipline, route.Kind);
                    var line = new Polyline();
                    for (int i = 0; i < route.Points.Count; i++)
                        line.AddVertexAt(i, new Point2d(route.Points[i].XMm, route.Points[i].YMm), 0, 0, 0);
                    line.Closed = false;
                    line.LayerId = layerIds[layerName];
                    Append(modelSpace, tr, line, created);
                    AddLabel(modelSpace, tr, route.Id, route.Points[0].XMm + 120, route.Points[0].YMm + 120,
                        110, layerIds[layerName], created);
                }

                foreach (DeviceSpec device in spec.Devices)
                {
                    string layerName = LayerForDevice(device.Discipline, device.Kind);
                    ObjectId layerId = layerIds[layerName];
                    AddDeviceSymbol(modelSpace, tr, device, layerId, created);
                }

                AddLabel(modelSpace, tr,
                    spec.BuildingName + " — " + spec.StoreyName + " — MEP SCHEMATIC / NOT FOR CONSTRUCTION",
                    0, -Math.Max(700, spec.DepthMm * 0.035), 180, EnsureLayer(db, tr, "NEXTAI-MEP-NOTES", 8), created);

                tr.Commit();
            }
            catch
            {
                tr.Abort();
                throw;
            }
        }

        return new Dictionary<string, object>
        {
            ["status"] = "committed",
            ["created_object_count"] = created.Count,
            ["created_object_ids"] = created.Select(id => id.Handle.ToString()).ToArray(),
            ["device_count"] = spec.Devices.Count,
            ["route_count"] = spec.Routes.Count,
            ["services"] = spec.Services,
            ["jurisdiction"] = spec.Jurisdiction,
            ["standards"] = spec.Standards,
            ["engineering_validation"] = "not_performed",
            ["construction_use"] = "not_approved"
        };
    }

    private static void Validate(DrawingSpec spec)
    {
        if (spec == null) throw new ArgumentNullException(nameof(spec));
        if (!Finite(spec.WidthMm) || !Finite(spec.DepthMm) ||
            spec.WidthMm < 1500 || spec.DepthMm < 1500 || spec.WidthMm > 100000 || spec.DepthMm > 100000)
            throw new ArgumentException("MEP envelope dimensions must be finite and between 1,500 and 100,000 mm.");
        if (string.IsNullOrWhiteSpace(spec.BuildingName) || string.IsNullOrWhiteSpace(spec.StoreyName) ||
            string.IsNullOrWhiteSpace(spec.Jurisdiction))
            throw new ArgumentException("MEP contract requires a building name, storey and jurisdiction.");
        if (spec.Services.Count == 0 || spec.Services.Count > 3 ||
            spec.Services.Distinct(StringComparer.OrdinalIgnoreCase).Count() != spec.Services.Count ||
            spec.Services.Any(s => s is not ("electrical" or "mechanical" or "plumbing")))
            throw new ArgumentException("MEP services must uniquely select electrical, mechanical and/or plumbing.");
        foreach (string service in spec.Services)
            if (!spec.Standards.TryGetValue(service, out string? standard) || string.IsNullOrWhiteSpace(standard))
                throw new ArgumentException("A declared standard/design basis is required for " + service + ".");

        if (spec.Rooms.Count == 0 || spec.Rooms.Count > 100 || spec.Devices.Count == 0 ||
            spec.Devices.Count > 2000 || spec.Routes.Count > 4000)
            throw new ArgumentException("MEP contract has invalid room/device/route counts.");
        var rooms = new Dictionary<string, RoomSpec>(StringComparer.OrdinalIgnoreCase);
        foreach (RoomSpec room in spec.Rooms)
        {
            if (string.IsNullOrWhiteSpace(room.Id) || rooms.ContainsKey(room.Id) ||
                !Finite(room.XMm) || !Finite(room.YMm) || !Finite(room.WidthMm) || !Finite(room.DepthMm) ||
                room.WidthMm <= 0 || room.DepthMm <= 0 || room.XMm < 0 || room.YMm < 0 ||
                room.XMm + room.WidthMm > spec.WidthMm || room.YMm + room.DepthMm > spec.DepthMm)
                throw new ArgumentException("MEP room references need unique IDs and valid envelope geometry.");
            rooms.Add(room.Id, room);
        }

        var ids = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        var devices = new Dictionary<string, DeviceSpec>(StringComparer.OrdinalIgnoreCase);
        foreach (DeviceSpec device in spec.Devices)
        {
            if (string.IsNullOrWhiteSpace(device.Id) || !ids.Add(device.Id) ||
                !Finite(device.XMm) || !Finite(device.YMm) ||
                device.XMm < 0 || device.YMm < 0 || device.XMm > spec.WidthMm || device.YMm > spec.DepthMm)
                throw new ArgumentException("MEP device IDs and coordinates must be unique, finite and inside the envelope.");
            if (!spec.Services.Contains(device.Discipline, StringComparer.OrdinalIgnoreCase))
                throw new ArgumentException("MEP device belongs to a discipline that was not requested.");
            if (!rooms.TryGetValue(device.RoomId, out RoomSpec? room) || room is null ||
                device.XMm < room.XMm || device.XMm > room.XMm + room.WidthMm ||
                device.YMm < room.YMm || device.YMm > room.YMm + room.DepthMm)
                throw new ArgumentException("MEP device '" + device.Id + "' is outside its assigned room.");
            if (!IsAllowedDevice(device.Discipline, device.Kind))
                throw new ArgumentException("Unsupported MEP device kind '" + device.Kind + "'.");
            double symbolHalfSize = device.Kind is "distribution_board" or "fan_coil" or "split_unit" or
                "outdoor_unit" or "mechanical_fan" or "water_tank" or "water_heater" or "pump" ? 220 : 120;
            if (device.XMm - symbolHalfSize < room.XMm ||
                device.XMm + symbolHalfSize > room.XMm + room.WidthMm ||
                device.YMm - symbolHalfSize < room.YMm ||
                device.YMm + symbolHalfSize > room.YMm + room.DepthMm)
                throw new ArgumentException("MEP device '" + device.Id + "' has no room clearance for its native plan symbol.");
            devices.Add(device.Id, device);
        }

        foreach (RouteSpec route in spec.Routes)
        {
            if (string.IsNullOrWhiteSpace(route.Id) || !ids.Add(route.Id) ||
                !spec.Services.Contains(route.Discipline, StringComparer.OrdinalIgnoreCase) ||
                !IsAllowedRoute(route.Discipline, route.Kind) || route.Points.Count < 2 ||
                route.Points.Count > 100)
                throw new ArgumentException("MEP route IDs, discipline, type or point count are invalid.");
            for (int pointIndex = 0; pointIndex < route.Points.Count; pointIndex++)
            {
                PointSpec point = route.Points[pointIndex];
                if (!Finite(point.XMm) || !Finite(point.YMm) ||
                    point.XMm < 0 || point.YMm < 0 || point.XMm > spec.WidthMm || point.YMm > spec.DepthMm)
                    throw new ArgumentException("MEP route point lies outside the building envelope.");
                if (pointIndex > 0)
                {
                    PointSpec previous = route.Points[pointIndex - 1];
                    if (Math.Abs(previous.XMm - point.XMm) < 0.1 && Math.Abs(previous.YMm - point.YMm) < 0.1)
                        throw new ArgumentException("MEP route '" + route.Id + "' contains a zero-length segment.");
                }
            }
            ValidateEndpoint(route.FromDeviceId, route.Points[0], route.Discipline, devices, route.Id);
            ValidateEndpoint(route.ToDeviceId, route.Points[route.Points.Count - 1], route.Discipline, devices, route.Id);
        }
    }

    private static void ValidateEndpoint(string? id, PointSpec point, string discipline,
        Dictionary<string, DeviceSpec> devices, string routeId)
    {
        if (string.IsNullOrWhiteSpace(id)) return;
        if (!devices.TryGetValue(id, out DeviceSpec? device) ||
            !device.Discipline.Equals(discipline, StringComparison.OrdinalIgnoreCase) ||
            Math.Abs(device.XMm - point.XMm) > 1 || Math.Abs(device.YMm - point.YMm) > 1)
            throw new ArgumentException("MEP route '" + routeId + "' has an invalid device endpoint.");
    }

    private static bool IsAllowedDevice(string discipline, string kind) =>
        discipline.ToLowerInvariant() switch
        {
            "electrical" => ElectricalDevices.Contains(kind),
            "mechanical" => MechanicalDevices.Contains(kind),
            "plumbing" => PlumbingDevices.Contains(kind),
            _ => false
        };

    private static bool IsAllowedRoute(string discipline, string kind) =>
        discipline.ToLowerInvariant() switch
        {
            "electrical" => ElectricalRoutes.Contains(kind),
            "mechanical" => MechanicalRoutes.Contains(kind),
            "plumbing" => PlumbingRoutes.Contains(kind),
            _ => false
        };

    private static string LayerForDevice(string discipline, string kind)
    {
        return discipline.ToLowerInvariant() switch
        {
            "electrical" => kind is "lighting_point" or "switch" ? "E-LIGHTING" :
                kind is "socket_outlet" or "distribution_board" or "special_load" ? "E-POWER" : "E-CONTAINMENT",
            "mechanical" => kind is "supply_grille" or "air_terminal" ? "M-SUPPLY-DUCT" :
                kind == "return_grille" ? "M-RETURN-DUCT" :
                kind == "extract_grille" ? "M-EXTRACT-DUCT" : "M-EQUIPMENT",
            "plumbing" => kind is "soil_stack" or "wc" ? "P-SOIL" :
                kind is "waste_stack" or "floor_drain" ? "P-WASTE" :
                kind == "vent_stack" ? "P-VENT" :
                kind is "hot_water_point" or "water_heater" ? "P-HOT-WATER" :
                kind is "cold_water_point" or "water_tank" or "pump" ? "P-COLD-WATER" : "P-FIXTURES",
            _ => throw new ArgumentException("Unsupported MEP discipline.")
        };
    }

    private static string LayerForRoute(string discipline, string kind)
    {
        return discipline.ToLowerInvariant() switch
        {
            "electrical" => kind == "lighting_circuit" ? "E-LIGHTING" :
                kind == "power_circuit" ? "E-POWER" : "E-CONTAINMENT",
            "mechanical" => kind == "supply_duct" ? "M-SUPPLY-DUCT" :
                kind == "return_duct" ? "M-RETURN-DUCT" :
                kind == "extract_duct" ? "M-EXTRACT-DUCT" :
                kind == "refrigerant_pair" ? "M-REFRIGERANT" : "M-EQUIPMENT",
            "plumbing" => kind == "cold_water" ? "P-COLD-WATER" :
                kind == "hot_water" ? "P-HOT-WATER" :
                kind == "soil" ? "P-SOIL" : kind == "waste" ? "P-WASTE" :
                kind == "vent" ? "P-VENT" : kind == "rainwater" ? "P-RAINWATER" : "P-FIXTURES",
            _ => throw new ArgumentException("Unsupported MEP discipline.")
        };
    }

    private static IEnumerable<LayerSpec> AllLayers()
    {
        yield return new("E-LIGHTING", 2);
        yield return new("E-POWER", 1);
        yield return new("E-CONTAINMENT", 4);
        yield return new("M-SUPPLY-DUCT", 4);
        yield return new("M-RETURN-DUCT", 3);
        yield return new("M-EXTRACT-DUCT", 6);
        yield return new("M-REFRIGERANT", 30);
        yield return new("M-EQUIPMENT", 30);
        yield return new("P-COLD-WATER", 5);
        yield return new("P-HOT-WATER", 1);
        yield return new("P-SOIL", 7);
        yield return new("P-WASTE", 3);
        yield return new("P-VENT", 4);
        yield return new("P-RAINWATER", 140);
        yield return new("P-FIXTURES", 6);
    }

    private static string DisciplineForLayer(string layer) =>
        layer.StartsWith("E-", StringComparison.Ordinal) ? "electrical" :
        layer.StartsWith("M-", StringComparison.Ordinal) ? "mechanical" : "plumbing";

    private static void AddDeviceSymbol(BlockTableRecord modelSpace, Transaction tr,
        DeviceSpec device, ObjectId layer, List<ObjectId> created)
    {
        double x = device.XMm, y = device.YMm;
        double size = device.Kind is "distribution_board" or "fan_coil" or "split_unit" or "outdoor_unit" or
            "mechanical_fan" or "water_tank" or "water_heater" or "pump" ? 220 : 120;
        if (device.Kind is "distribution_board" or "fan_coil" or "split_unit" or "outdoor_unit" or
            "mechanical_fan" or "water_tank" or "water_heater" or "pump")
        {
            var rect = new Polyline();
            rect.AddVertexAt(0, new Point2d(x - size, y - size), 0, 0, 0);
            rect.AddVertexAt(1, new Point2d(x + size, y - size), 0, 0, 0);
            rect.AddVertexAt(2, new Point2d(x + size, y + size), 0, 0, 0);
            rect.AddVertexAt(3, new Point2d(x - size, y + size), 0, 0, 0);
            rect.Closed = true;
            rect.LayerId = layer;
            Append(modelSpace, tr, rect, created);
        }
        else
        {
            var circle = new Circle(new Point3d(x, y, 0), Vector3d.ZAxis, size) { LayerId = layer };
            Append(modelSpace, tr, circle, created);
            AddLine(modelSpace, tr, x - size, y, x + size, y, layer, created);
            AddLine(modelSpace, tr, x, y - size, x, y + size, layer, created);
        }

        AddLabel(modelSpace, tr, device.Label.Length == 0 ? device.Id : device.Label,
            x + size + 60, y + size + 60, 110, layer, created);
    }

    private static void AddLabel(BlockTableRecord modelSpace, Transaction tr, string label,
        double x, double y, double height, ObjectId layer, List<ObjectId> created)
    {
        var text = new DBText
        {
            Position = new Point3d(x, y, 0),
            Height = height,
            TextString = SanitizeText(label),
            LayerId = layer
        };
        Append(modelSpace, tr, text, created);
    }

    private static void AddLine(BlockTableRecord modelSpace, Transaction tr,
        double x1, double y1, double x2, double y2, ObjectId layer, List<ObjectId> created)
    {
        var line = new Line(new Point3d(x1, y1, 0), new Point3d(x2, y2, 0)) { LayerId = layer };
        Append(modelSpace, tr, line, created);
    }

    private static ObjectId EnsureLayer(Database db, Transaction tr, string name, short color)
    {
        LayerTable layers = (LayerTable)tr.GetObject(db.LayerTableId, OpenMode.ForRead);
        if (layers.Has(name)) return layers[name];
        layers.UpgradeOpen();
        var record = new LayerTableRecord
        {
            Name = name,
            Color = Color.FromColorIndex(ColorMethod.ByAci, color)
        };
        ObjectId id = layers.Add(record);
        tr.AddNewlyCreatedDBObject(record, true);
        return id;
    }

    private static void Append(BlockTableRecord space, Transaction tr, Entity entity, List<ObjectId> created)
    {
        space.AppendEntity(entity);
        tr.AddNewlyCreatedDBObject(entity, true);
        created.Add(entity.ObjectId);
    }

    private static string SanitizeText(string value) =>
        new string((value ?? "").Where(ch => !char.IsControl(ch)).Take(80).ToArray());

    private static string? ReadOptionalString(JsonElement value, string property) =>
        value.TryGetProperty(property, out JsonElement node) && node.ValueKind == JsonValueKind.String
            ? node.GetString()
            : null;

    private static bool Finite(double value) => !double.IsNaN(value) && !double.IsInfinity(value);
}
