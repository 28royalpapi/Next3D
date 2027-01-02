using System;
using System.Collections.Generic;
using System.Linq;
using System.Text.Json;

namespace NextAI.McpServer;

/// <summary>
/// Deterministic parametric 2D architectural geometry construction in millimetres.
/// The output matches architectural building-model v2 geometry and is intended to
/// be inserted into a semantic model and independently validated before publish.
/// This service does not position rooms, resolve building constraints or mutate a project.
/// </summary>
internal static class ArchitecturalParametricGeometry
{
    private const string RequestSchema = "nextai.architectural-shape-generation-request.v1";
    private const int MaximumShapes = 100;
    private const int MaximumVertices = 5000;
    private const double Epsilon = 1e-9;
    private const double QuarterCircleWeight = 0.70710678118654752440;

    private readonly record struct Point(double X, double Y)
    {
        public static Point operator +(Point a, Point b) => new(a.X + b.X, a.Y + b.Y);
        public static Point operator *(Point p, double scale) => new(p.X * scale, p.Y * scale);
    }

    public static object Generate(string requestJson)
    {
        if (string.IsNullOrWhiteSpace(requestJson) ||
            System.Text.Encoding.UTF8.GetByteCount(requestJson) > 2 * 1024 * 1024)
            throw new ArgumentException("Shape-generation request is empty or exceeds 2 MiB.", nameof(requestJson));

        using JsonDocument document = JsonDocument.Parse(requestJson);
        JsonElement request = document.RootElement;
        Require(request.ValueKind == JsonValueKind.Object, "Shape-generation request must be an object.");
        Require(Text(request, "schema_version") == RequestSchema, "Unsupported shape-generation request schema.");
        string units = Text(request, "units");
        Require(units == "mm", "Parametric architectural shape coordinates must use millimetres.");
        string coordinateFrameId = Text(request, "coordinate_frame_id");
        Require(!string.IsNullOrWhiteSpace(coordinateFrameId),
            "coordinate_frame_id is required so generated geometry cannot be placed in an unknown frame.");
        double tolerance = Number(request, "geometry_tolerance_mm", positive: true);
        Require(tolerance is >= 0.01 and <= 100, "geometry_tolerance_mm must be between 0.01 mm and 100 mm.");

        JsonElement shapes = Property(request, "shapes");
        Require(shapes.ValueKind == JsonValueKind.Array && shapes.GetArrayLength() is >= 1 and <= MaximumShapes,
            "shapes must contain between 1 and 100 shape specifications.");

        var ids = new HashSet<string>(StringComparer.Ordinal);
        var results = new List<object>();
        foreach (JsonElement spec in shapes.EnumerateArray())
        {
            string id = RequiredText(spec, "id");
            Require(ids.Add(id), "Duplicate shape ID: " + id);
            string type = RequiredText(spec, "shape_type").ToLowerInvariant();
            object geometry = type switch
            {
                "regular_polygon" => RegularPolygon(spec),
                "circle" => Circle(spec),
                "ellipse" => Ellipse(spec),
                "custom_polygon" => CustomPolygon(spec),
                "rounded_rectangle" => RoundedRectangle(spec),
                "arc_sector" => ArcSector(spec, annular: false),
                "annular_sector" => ArcSector(spec, annular: true),
                _ => throw new ArgumentException("Unsupported shape_type '" + type +
                    "'. Supported: regular_polygon, circle, ellipse, custom_polygon, rounded_rectangle, arc_sector, annular_sector.")
            };
            results.Add(new
            {
                id,
                shape_type = type,
                coordinate_frame_id = coordinateFrameId,
                geometry
            });
        }

        return new
        {
            schema_version = "nextai.architectural-shape-generation-result.v1",
            status = "PARAMETRIC_GEOMETRY_GENERATED",
            units = "mm",
            coordinate_frame_id = coordinateFrameId,
            geometry_tolerance_mm = tolerance,
            shape_count = results.Count,
            shapes = results,
            supported_geometry = new[]
            {
                "Linear polygons with arbitrary side counts and concave custom boundaries.",
                "Exact circular boundaries represented as connected circular-arc segments.",
                "Exact elliptic boundaries represented as rational quadratic NURBS segments.",
                "Rounded rectangles, circular sectors and annular sectors.",
                "Custom polygon holes supplied as explicit inner rings."
            },
            next_step = "Insert each returned geometry into the corresponding semantic object in nextai.architectural_building_model_v2_contract, then call nextai.validate_architectural_building_model_v2. For room shapes, also prove floor-plate containment, non-overlap, access, opening locations and required clearances.",
            positioning_status = "NOT_PERFORMED",
            spatial_planning_status = "NOT_PERFORMED",
            geometry_validation_status = "NOT_RUN",
            code_compliance_status = "NOT_ASSESSED",
            project_mutated = false,
            mutation_permitted = false
        };
    }

    private static object RegularPolygon(JsonElement spec)
    {
        Point center = ReadPoint(Property(spec, "center_mm"), "center_mm");
        double radius = Number(spec, "circumradius_mm", positive: true);
        int sides = Integer(spec, "side_count", 3, 128);
        double rotation = OptionalNumber(spec, "rotation_degrees", 0);
        Point[] points = Enumerable.Range(0, sides).Select(index =>
        {
            double angle = Degrees(rotation + index * 360.0 / sides);
            return new Point(center.X + radius * Math.Cos(angle), center.Y + radius * Math.Sin(angle));
        }).ToArray();
        return PolygonGeometry(points, Array.Empty<Point[]>());
    }

    private static object Circle(JsonElement spec)
    {
        Point center = ReadPoint(Property(spec, "center_mm"), "center_mm");
        double radius = Number(spec, "radius_mm", positive: true);
        double rotation = OptionalNumber(spec, "rotation_degrees", 0);
        var segments = Enumerable.Range(0, 4).Select(i => (object)new
        {
            kind = "arc",
            center_mm = Pair(center),
            radius_mm = radius,
            start_angle_degrees = rotation + i * 90.0,
            sweep_angle_degrees = 90.0
        }).ToArray();
        return CurveGeometry(segments);
    }

    private static object Ellipse(JsonElement spec)
    {
        Point center = ReadPoint(Property(spec, "center_mm"), "center_mm");
        double major = Number(spec, "major_radius_mm", positive: true);
        double minor = Number(spec, "minor_radius_mm", positive: true);
        Require(major >= minor, "major_radius_mm must be greater than or equal to minor_radius_mm.");
        double rotation = Degrees(OptionalNumber(spec, "rotation_degrees", 0));

        Point Transform(double x, double y)
        {
            return new Point(
                center.X + x * Math.Cos(rotation) - y * Math.Sin(rotation),
                center.Y + x * Math.Sin(rotation) + y * Math.Cos(rotation));
        }

        var local = new[]
        {
            new[] { (major, 0.0), (major, minor), (0.0, minor) },
            new[] { (0.0, minor), (-major, minor), (-major, 0.0) },
            new[] { (-major, 0.0), (-major, -minor), (0.0, -minor) },
            new[] { (0.0, -minor), (major, -minor), (major, 0.0) }
        };
        var segments = local.Select(control =>
        {
            Point[] points = control.Select(p => Transform(p.Item1, p.Item2)).ToArray();
            return (object)new
            {
                kind = "nurbs",
                degree = 2,
                control_points_mm = points.Select(Pair).ToArray(),
                knots = new[] { 0.0, 0.0, 0.0, 1.0, 1.0, 1.0 },
                weights = new[] { 1.0, QuarterCircleWeight, 1.0 }
            };
        }).ToArray();
        return CurveGeometry(segments);
    }

    private static object CustomPolygon(JsonElement spec)
    {
        Point[] outer = ReadRing(Property(spec, "points_mm"), "points_mm");
        JsonElement holesElement = Property(spec, "holes_mm");
        var holes = new List<Point[]>();
        if (holesElement.ValueKind != JsonValueKind.Undefined && holesElement.ValueKind != JsonValueKind.Null)
        {
            Require(holesElement.ValueKind == JsonValueKind.Array && holesElement.GetArrayLength() <= 1000,
                "holes_mm must be an array of no more than 1000 explicit rings.");
            int index = 0;
            foreach (JsonElement ring in holesElement.EnumerateArray())
                holes.Add(ReadRing(ring, "holes_mm[" + index++ + "]"));
        }
        return PolygonGeometry(outer, holes);
    }

    private static object RoundedRectangle(JsonElement spec)
    {
        double x = Number(spec, "x_mm");
        double y = Number(spec, "y_mm");
        double width = Number(spec, "width_mm", positive: true);
        double height = Number(spec, "height_mm", positive: true);
        double radius = OptionalNumber(spec, "corner_radius_mm", 0);
        Require(radius >= 0 && radius <= Math.Min(width, height) / 2.0,
            "corner_radius_mm must be between zero and half the shorter rectangle dimension.");
        if (radius <= Epsilon)
        {
            return PolygonGeometry(new[]
            {
                new Point(x, y), new Point(x + width, y),
                new Point(x + width, y + height), new Point(x, y + height)
            }, Array.Empty<Point[]>());
        }

        var segments = new object[]
        {
            Line(new Point(x + radius, y), new Point(x + width - radius, y)),
            Arc(new Point(x + width - radius, y + radius), radius, -90, 90),
            Line(new Point(x + width, y + radius), new Point(x + width, y + height - radius)),
            Arc(new Point(x + width - radius, y + height - radius), radius, 0, 90),
            Line(new Point(x + width - radius, y + height), new Point(x + radius, y + height)),
            Arc(new Point(x + radius, y + height - radius), radius, 90, 90),
            Line(new Point(x, y + height - radius), new Point(x, y + radius)),
            Arc(new Point(x + radius, y + radius), radius, 180, 90)
        };
        return CurveGeometry(segments);
    }

    private static object ArcSector(JsonElement spec, bool annular)
    {
        Point center = ReadPoint(Property(spec, "center_mm"), "center_mm");
        double outer = Number(spec, "outer_radius_mm", positive: true);
        double inner = annular ? Number(spec, "inner_radius_mm", positive: true) : 0;
        if (annular) Require(inner < outer, "inner_radius_mm must be smaller than outer_radius_mm.");
        double start = OptionalNumber(spec, "start_angle_degrees", 0);
        double sweep = Number(spec, "sweep_angle_degrees");
        Require(Math.Abs(sweep) > Epsilon && Math.Abs(sweep) < 360.0,
            "Sector sweep_angle_degrees must be non-zero and less than 360 degrees in magnitude.");
        double end = start + sweep;
        Point At(double radius, double degrees)
        {
            double angle = Degrees(degrees);
            return new Point(center.X + radius * Math.Cos(angle), center.Y + radius * Math.Sin(angle));
        }

        var segments = new List<object>
        {
            Arc(center, outer, start, sweep)
        };
        if (annular)
        {
            segments.Add(Line(At(outer, end), At(inner, end)));
            segments.Add(Arc(center, inner, end, -sweep));
            segments.Add(Line(At(inner, start), At(outer, start)));
        }
        else
        {
            segments.Add(Line(At(outer, end), center));
            segments.Add(Line(center, At(outer, start)));
        }
        return CurveGeometry(segments.ToArray());
    }

    private static object PolygonGeometry(Point[] outer, IReadOnlyList<Point[]> holes)
    {
        return new
        {
            kind = "polygon",
            components = new[]
            {
                new
                {
                    outer_ring = new { kind = "linear", points = outer.Select(Pair).ToArray() },
                    holes = holes.Select(ring => new { kind = "linear", points = ring.Select(Pair).ToArray() }).ToArray()
                }
            }
        };
    }

    private static object CurveGeometry(object[] segments) => new
    {
        kind = "polygon",
        components = new[]
        {
            new
            {
                outer_ring = new { kind = "curve_chain", segments },
                holes = Array.Empty<object>()
            }
        }
    };

    private static object Line(Point start, Point end) => new
    {
        kind = "line",
        start_mm = Pair(start),
        end_mm = Pair(end)
    };

    private static object Arc(Point center, double radius, double start, double sweep) => new
    {
        kind = "arc",
        center_mm = Pair(center),
        radius_mm = radius,
        start_angle_degrees = start,
        sweep_angle_degrees = sweep
    };

    private static double[] Pair(Point point) => new[] { point.X, point.Y };
    private static double Degrees(double value) => value * Math.PI / 180.0;

    private static Point[] ReadRing(JsonElement value, string label)
    {
        Require(value.ValueKind == JsonValueKind.Array &&
                value.GetArrayLength() is >= 3 and <= MaximumVertices,
            label + " must contain between 3 and " + MaximumVertices + " points.");
        Point[] points = value.EnumerateArray().Select((item, index) =>
            ReadPoint(item, label + "[" + index + "]")).ToArray();
        Require(points.Select((point, index) => Distance(point, points[(index + 1) % points.Length]))
            .All(length => length > Epsilon), label + " contains a zero-length boundary edge.");
        return points;
    }

    private static Point ReadPoint(JsonElement value, string label)
    {
        Require(value.ValueKind == JsonValueKind.Array && value.GetArrayLength() == 2,
            label + " must be [x_mm, y_mm].");
        return new Point(Finite(value[0], label + "[0]"), Finite(value[1], label + "[1]"));
    }

    private static double Distance(Point a, Point b) =>
        Math.Sqrt((a.X - b.X) * (a.X - b.X) + (a.Y - b.Y) * (a.Y - b.Y));

    private static string RequiredText(JsonElement value, string name)
    {
        string text = Text(value, name);
        Require(!string.IsNullOrWhiteSpace(text), name + " is required.");
        return text;
    }

    private static string Text(JsonElement value, string name)
    {
        JsonElement node = Property(value, name);
        return node.ValueKind == JsonValueKind.String ? node.GetString() ?? string.Empty : string.Empty;
    }

    private static JsonElement Property(JsonElement value, string name) =>
        value.ValueKind == JsonValueKind.Object && value.TryGetProperty(name, out JsonElement node)
            ? node : default;

    private static double Number(JsonElement value, string name, bool positive = false)
    {
        JsonElement node = Property(value, name);
        double number = Finite(node, name);
        if (positive) Require(number > 0, name + " must be greater than zero.");
        return number;
    }

    private static double OptionalNumber(JsonElement value, string name, double fallback)
    {
        JsonElement node = Property(value, name);
        return node.ValueKind == JsonValueKind.Undefined || node.ValueKind == JsonValueKind.Null
            ? fallback : Finite(node, name);
    }

    private static double Finite(JsonElement value, string label)
    {
        Require(value.ValueKind == JsonValueKind.Number && value.TryGetDouble(out double result) &&
                double.IsFinite(result), label + " must be a finite JSON number.");
        return value.GetDouble();
    }

    private static int Integer(JsonElement value, string name, int minimum, int maximum)
    {
        JsonElement node = Property(value, name);
        Require(node.ValueKind == JsonValueKind.Number && node.TryGetInt32(out int result) &&
                result >= minimum && result <= maximum,
            name + " must be an integer between " + minimum + " and " + maximum + ".");
        return node.GetInt32();
    }

    private static void Require(bool condition, string message)
    {
        if (!condition) throw new ArgumentException(message);
    }
}
