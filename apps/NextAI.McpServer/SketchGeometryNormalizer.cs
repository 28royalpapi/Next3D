using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Text.Json;

namespace NextAI.McpServer;

/// <summary>
/// Deterministic calibration and snapping for vector strokes extracted from a
/// hand-drawn plan by a vision model or human reviewer. This does not perform
/// image segmentation and its output is never an executable native action.
/// </summary>
internal static class SketchGeometryNormalizer
{
    private const int MaximumStrokes = 250;
    private const int MaximumTotalPoints = 4000;

    private sealed class UnionFind
    {
        private readonly int[] _parent;
        private readonly byte[] _rank;

        public UnionFind(int count)
        {
            _parent = Enumerable.Range(0, count).ToArray();
            _rank = new byte[count];
        }

        public int Find(int item)
        {
            if (_parent[item] != item) _parent[item] = Find(_parent[item]);
            return _parent[item];
        }

        public void Union(int first, int second)
        {
            int a = Find(first);
            int b = Find(second);
            if (a == b) return;
            if (_rank[a] < _rank[b]) (a, b) = (b, a);
            _parent[b] = a;
            if (_rank[a] == _rank[b]) _rank[a]++;
        }
    }

    private sealed record Point(double X, double Y);
    private sealed record RawEdge(int FirstPoint, int SecondPoint, string StrokeId, double Confidence);
    private sealed record Edge(int First, int Second, string Id, string StrokeId, double Confidence, double Length);

    public static object Normalize(JsonElement observation, bool sourceFileBytesVerified = false)
    {
        RequireKind(observation, JsonValueKind.Object, "The sketch observation must be a JSON object.");
        if (GetString(observation, "schema_version") != "nextai.sketch-observation.v1")
            throw new InvalidDataException("Unsupported sketch-observation schema_version.");

        JsonElement source = RequiredObject(observation, "source_image");
        string sourceHash = GetString(source, "sha256").ToLowerInvariant();
        if (sourceHash.Length != 64 || sourceHash.Any(ch => !Uri.IsHexDigit(ch)))
            throw new InvalidDataException("source_image.sha256 must be a 64-character SHA-256.");
        string sourcePath = GetString(source, "path");
        if (string.IsNullOrWhiteSpace(sourcePath))
            throw new InvalidDataException("source_image.path is required.");

        JsonElement page = RequiredObject(observation, "page");
        double pageWidth = ReadBoundedNumber(page, "width_px", 1, 100000);
        double pageHeight = ReadBoundedNumber(page, "height_px", 1, 100000);
        double planeWidth;
        double planeHeight;
        double[]? homography = null;
        string transformMethod;

        if (observation.TryGetProperty("rectification", out JsonElement rectification) &&
            rectification.ValueKind == JsonValueKind.Object)
        {
            if (!Boolean(rectification, "confirmed_by_user"))
                throw new InvalidDataException("Perspective rectification must be confirmed by the user.");
            if (!Boolean(rectification, "aspect_ratio_confirmed_by_user"))
                throw new InvalidDataException("The rectified page aspect ratio must be confirmed by the user.");
            JsonElement quad = RequiredArray(rectification, "image_quad_px");
            if (quad.GetArrayLength() != 4)
                throw new InvalidDataException("rectification.image_quad_px must contain four ordered page corners.");
            var sourceQuad = quad.EnumerateArray().Select((p, i) => ReadPoint(p, $"rectification.image_quad_px[{i}]")).ToArray();
            planeWidth = ReadBoundedNumber(rectification, "target_width_units", 1, 1e7);
            planeHeight = ReadBoundedNumber(rectification, "target_height_units", 1, 1e7);
            Point[] targetQuad =
            {
                new(0, 0), new(planeWidth, 0),
                new(planeWidth, planeHeight), new(0, planeHeight)
            };
            homography = SolveHomography(sourceQuad, targetQuad);
            transformMethod = "user_confirmed_four_corner_rectification";
        }
        else
        {
            if (!Boolean(page, "perspective_corrected"))
                throw new InvalidDataException(
                    "The sketch is not marked perspective-corrected. Supply four confirmed page corners and a confirmed page aspect ratio before calibration.");
            planeWidth = pageWidth;
            planeHeight = pageHeight;
            transformMethod = "orthographic_scan_or_user_rectified_image";
        }

        JsonElement calibration = RequiredObject(observation, "calibration");
        JsonElement dimension = RequiredObject(calibration, "known_dimension");
        if (!Boolean(dimension, "confirmed_by_user"))
            throw new InvalidDataException("A written or user-confirmed reference dimension is required before coordinates can be expressed in mm.");
        Point calibrationStart = ToPlane(ReadPointProperty(dimension, "start_px", "calibration.known_dimension.start_px"), homography);
        Point calibrationEnd = ToPlane(ReadPointProperty(dimension, "end_px", "calibration.known_dimension.end_px"), homography);
        double referenceLength = ReadBoundedNumber(dimension, "length_mm", 1, 1e7);
        double referenceDistance = Distance(calibrationStart, calibrationEnd);
        if (referenceDistance < 1e-9)
            throw new InvalidDataException("The known-dimension reference endpoints must be distinct.");
        double millimetresPerUnit = referenceLength / referenceDistance;

        JsonElement options = observation.TryGetProperty("options", out JsonElement optionNode) &&
            optionNode.ValueKind == JsonValueKind.Object ? optionNode : default;
        double snapTolerance = OptionalNumber(options, "snap_tolerance_mm", 25, 1, 200);
        double angleTolerance = OptionalNumber(options, "orthogonal_snap_degrees", 7, 0.5, 20);

        JsonElement strokes = RequiredArray(observation, "strokes");
        if (strokes.GetArrayLength() is < 1 or > MaximumStrokes)
            throw new InvalidDataException($"At least one and at most {MaximumStrokes} strokes are accepted.");

        var planePoints = new List<Point>();
        var auxiliaryStrokes = new List<object>();
        var rawEdges = new List<RawEdge>();
        var warnings = new SortedSet<string>(StringComparer.Ordinal);
        int totalPoints = 0;
        int strokeIndex = 0;

        foreach (JsonElement stroke in strokes.EnumerateArray())
        {
            if (stroke.ValueKind != JsonValueKind.Object)
                throw new InvalidDataException($"strokes[{strokeIndex}] must be an object.");
            string strokeId = GetString(stroke, "id");
            if (string.IsNullOrWhiteSpace(strokeId)) strokeId = $"stroke-{strokeIndex + 1}";
            string role = GetString(stroke, "role");
            if (role is not ("wall_centerline" or "opening" or "door" or "window" or "dimension" or "annotation" or "room_label" or "other"))
                throw new InvalidDataException($"strokes[{strokeIndex}].role must identify the observed geometry or annotation type.");
            double confidence = OptionalNumber(stroke, "confidence", 0, 0, 1);
            JsonElement pointsNode = RequiredArray(stroke, "points_px");
            if (pointsNode.GetArrayLength() < 2)
            {
                warnings.Add($"{strokeId}: fewer than two points; stroke omitted.");
                strokeIndex++;
                continue;
            }

            totalPoints += pointsNode.GetArrayLength();
            if (totalPoints > MaximumTotalPoints)
                throw new InvalidDataException($"Combined stroke point count exceeds the limit of {MaximumTotalPoints}.");

            var transformedPoints = new List<Point>();
            int pointIndex = 0;
            foreach (JsonElement rawPoint in pointsNode.EnumerateArray())
            {
                Point point = ToPlane(ReadPoint(rawPoint, $"strokes[{strokeIndex}].points_px[{pointIndex}]"), homography);
                double yUp = (planeHeight - point.Y) * millimetresPerUnit;
                transformedPoints.Add(new Point(point.X * millimetresPerUnit, yUp));
                pointIndex++;
            }

            if (role == "wall_centerline")
            {
                int pointStart = planePoints.Count;
                planePoints.AddRange(transformedPoints);
                for (int offset = 0; offset < transformedPoints.Count - 1; offset++)
                    rawEdges.Add(new RawEdge(pointStart + offset, pointStart + offset + 1, strokeId, confidence));
            }
            else
            {
                auxiliaryStrokes.Add(new
                {
                    id = strokeId,
                    role,
                    visual_confidence = confidence,
                    points_mm = transformedPoints.Select(point => new
                    {
                        x_mm = Round2(point.X),
                        y_mm = Round2(point.Y)
                    }).ToArray(),
                    requires_human_host_or_dimension_assignment = true
                });
            }
            if (confidence < 0.75) warnings.Add($"{strokeId}: visual confidence is below 0.75 and requires review.");
            strokeIndex++;
        }

        if (rawEdges.Count == 0)
            throw new InvalidDataException("No wall_centerline stroke with at least two points was supplied.");

        (List<Point> vertices, int[] pointVertexIds) = ClusterPoints(planePoints, snapTolerance);
        var preSnapEdges = rawEdges.Select(edge => (pointVertexIds[edge.FirstPoint], pointVertexIds[edge.SecondPoint])).ToArray();
        var snappedAxes = SnapAxes(vertices, preSnapEdges, angleTolerance);
        vertices = snappedAxes.Item1;
        int horizontalCount = snappedAxes.Item2;
        int verticalCount = snappedAxes.Item3;

        var edges = new List<Edge>();
        var edgeKeys = new HashSet<(int, int)>();
        var adjacency = new Dictionary<int, HashSet<int>>();
        int duplicateEdgeCount = 0;
        for (int edgeIndex = 0; edgeIndex < rawEdges.Count; edgeIndex++)
        {
            RawEdge raw = rawEdges[edgeIndex];
            int first = preSnapEdges[edgeIndex].Item1;
            int second = preSnapEdges[edgeIndex].Item2;
            double length = Distance(vertices[first], vertices[second]);
            if (first == second || length < 0.5)
            {
                warnings.Add($"{raw.StrokeId}: collapsed or sub-0.5 mm wall segment; inspect source trace.");
                continue;
            }
            var key = first < second ? (first, second) : (second, first);
            if (!edgeKeys.Add(key))
            {
                duplicateEdgeCount++;
                continue;
            }
            if (!adjacency.ContainsKey(first)) adjacency[first] = new HashSet<int>();
            if (!adjacency.ContainsKey(second)) adjacency[second] = new HashSet<int>();
            adjacency[first].Add(second);
            adjacency[second].Add(first);
            edges.Add(new Edge(first, second, $"wall-segment-{edges.Count + 1}", raw.StrokeId, raw.Confidence, length));
        }

        int components = CountComponents(adjacency);
        string[] dangling = adjacency.Where(pair => pair.Value.Count == 1).Select(pair => $"v{pair.Key + 1}").OrderBy(value => int.Parse(value[1..], CultureInfo.InvariantCulture)).ToArray();
        var crossings = new List<object>();
        for (int i = 0; i < edges.Count; i++)
        for (int j = i + 1; j < edges.Count; j++)
        {
            Edge first = edges[i], second = edges[j];
            if (new HashSet<int> { first.First, first.Second, second.First, second.Second }.Count < 4)
                continue;
            if (Crosses(vertices[first.First], vertices[first.Second], vertices[second.First], vertices[second.Second]))
                crossings.Add(new { first_segment_id = first.Id, second_segment_id = second.Id });
        }

        // Extract enclosed planar faces as room-boundary candidates. These are
        // geometric loops only: no room names, usage, doors or BIM semantics are
        // inferred, and the output remains review-only.
        object[] roomBoundaryCandidates = crossings.Count == 0
            ? ExtractClosedRegionCandidates(vertices, edges)
            : Array.Empty<object>();
        if (crossings.Count > 0)
            warnings.Add("Room-boundary polygonisation was withheld because unresolved crossing geometry makes face topology ambiguous.");
        else if (roomBoundaryCandidates.Length == 0)
            warnings.Add("No closed room-boundary candidate was found in the wall-centreline graph.");

        JsonElement confirmedSpec = observation.TryGetProperty("confirmed_specification", out JsonElement specNode) &&
            specNode.ValueKind == JsonValueKind.Object ? specNode : default;
        double? wallThickness = null;
        bool wallThicknessConfirmed = Boolean(confirmedSpec, "wall_thickness_confirmed_by_user");
        if (confirmedSpec.ValueKind == JsonValueKind.Object &&
            confirmedSpec.TryGetProperty("wall_thickness_mm", out JsonElement thicknessNode) &&
            thicknessNode.ValueKind != JsonValueKind.Null && wallThicknessConfirmed)
            wallThickness = ReadBoundedNumber(confirmedSpec, "wall_thickness_mm", 50, 1000);
        else
            warnings.Add("Wall thickness is not confirmed; native wall creation must wait for clarification.");

        if (duplicateEdgeCount > 0) warnings.Add($"{duplicateEdgeCount} duplicate wall segment(s) were removed.");
        if (crossings.Count > 0) warnings.Add($"{crossings.Count} unresolved geometric crossing(s) require topology review.");
        if (dangling.Length > 0) warnings.Add($"{dangling.Length} dangling wall endpoint(s) require opening/connection review.");
        if (components > 1) warnings.Add($"Wall geometry has {components} disconnected component(s).");

        return new
        {
            schema_version = "nextai.sketch-geometry.v1",
            source_image = new
            {
                path = sourcePath,
                sha256 = sourceHash,
                sha256_format_validated = true,
                source_file_bytes_verified = sourceFileBytesVerified
            },
            calibration = new
            {
                status = "user_confirmed",
                method = transformMethod,
                reference_length_mm = Round3(referenceLength),
                reference_dimension_text = GetString(dimension, "dimension_text"),
                millimetres_per_plane_unit = Math.Round(millimetresPerUnit, 9),
                drawing_units = "mm",
                origin = "lower_left"
            },
            snap = new
            {
                endpoint_tolerance_mm = snapTolerance,
                orthogonal_angle_tolerance_degrees = angleTolerance,
                endpoints_clustered = planePoints.Count - vertices.Count,
                horizontal_segments_aligned = horizontalCount,
                vertical_segments_aligned = verticalCount,
                duplicate_segments_removed = duplicateEdgeCount
            },
            vertices = vertices.Select((point, index) => new { id = $"v{index + 1}", x_mm = Round2(point.X), y_mm = Round2(point.Y) }).ToArray(),
            wall_centerline_segments = edges.Select(edge => new
            {
                id = edge.Id,
                start_vertex_id = $"v{edge.First + 1}",
                end_vertex_id = $"v{edge.Second + 1}",
                source_stroke_id = edge.StrokeId,
                visual_confidence = edge.Confidence,
                length_mm = Round2(edge.Length)
            }).ToArray(),
            auxiliary_strokes = auxiliaryStrokes,
            topology = new
            {
                connected_components = components,
                dangling_endpoint_vertex_ids = dangling,
                unresolved_crossings = crossings,
                closed_region_candidate_count = roomBoundaryCandidates.Length
            },
            room_boundary_candidates = roomBoundaryCandidates,
            confirmed_specification = new
            {
                wall_thickness_mm = wallThickness,
                wall_thickness_confirmed_by_user = wallThicknessConfirmed
            },
            warnings = warnings.ToArray(),
            requires_human_review = true,
            mutation_permitted = false,
            native_action_plan_ready = false,
            next_required_steps = new[]
            {
                "Review the overlay of snapped wall centrelines against the original sketch.",
                "Confirm the external footprint, rooms, room names and room adjacency.",
                "Confirm wall thickness, storey/level and wall heights.",
                "Locate doors and windows and confirm each opening's host wall and dimensions.",
                "Resolve every dangling endpoint, crossing and low-confidence stroke.",
                "Only then build the host-neutral floor_plan_contract and map it to the chosen host's live typed tools."
            }
        };
    }

    private static (List<Point>, int[]) ClusterPoints(IReadOnlyList<Point> points, double tolerance)
    {
        var union = new UnionFind(points.Count);
        var buckets = new Dictionary<(long X, long Y), List<int>>();
        for (int index = 0; index < points.Count; index++)
        {
            Point point = points[index];
            long cellX = (long)Math.Floor(point.X / tolerance);
            long cellY = (long)Math.Floor(point.Y / tolerance);
            for (long dx = -1; dx <= 1; dx++)
            for (long dy = -1; dy <= 1; dy++)
                if (buckets.TryGetValue((cellX + dx, cellY + dy), out List<int>? neighbours))
                    foreach (int other in neighbours)
                        if (Distance(point, points[other]) <= tolerance) union.Union(index, other);
            if (!buckets.TryGetValue((cellX, cellY), out List<int>? bucket))
                buckets[(cellX, cellY)] = bucket = new List<int>();
            bucket.Add(index);
        }

        var members = new Dictionary<int, List<int>>();
        for (int index = 0; index < points.Count; index++)
        {
            int root = union.Find(index);
            if (!members.TryGetValue(root, out List<int>? group))
                members[root] = group = new List<int>();
            group.Add(index);
        }
        var orderedRoots = members.Keys.OrderBy(root => members[root].Min()).ToArray();
        var rootToVertex = orderedRoots.Select((root, vertex) => (root, vertex))
            .ToDictionary(item => item.root, item => item.vertex);
        int[] pointIds = Enumerable.Range(0, points.Count).Select(index => rootToVertex[union.Find(index)]).ToArray();
        var vertices = orderedRoots.Select(root =>
        {
            List<int> group = members[root];
            return new Point(group.Average(index => points[index].X), group.Average(index => points[index].Y));
        }).ToList();
        return (vertices, pointIds);
    }

    private static (List<Point>, int, int) SnapAxes(List<Point> vertices, IReadOnlyList<(int, int)> edges, double toleranceDegrees)
    {
        var xUnion = new UnionFind(vertices.Count);
        var yUnion = new UnionFind(vertices.Count);
        double tangent = Math.Tan(toleranceDegrees * Math.PI / 180.0);
        int horizontal = 0, vertical = 0;
        foreach ((int first, int second) in edges)
        {
            Point a = vertices[first], b = vertices[second];
            double dx = Math.Abs(b.X - a.X), dy = Math.Abs(b.Y - a.Y);
            if (dx < 1e-9 && dy < 1e-9) continue;
            if (dy <= tangent * Math.Max(dx, 1e-9))
            {
                yUnion.Union(first, second);
                horizontal++;
            }
            else if (dx <= tangent * Math.Max(dy, 1e-9))
            {
                xUnion.Union(first, second);
                vertical++;
            }
        }

        var xGroups = Enumerable.Range(0, vertices.Count).GroupBy(xUnion.Find).ToDictionary(group => group.Key, group => group.ToArray());
        var yGroups = Enumerable.Range(0, vertices.Count).GroupBy(yUnion.Find).ToDictionary(group => group.Key, group => group.ToArray());
        var snapped = new List<Point>(vertices.Count);
        for (int index = 0; index < vertices.Count; index++)
        {
            int[] xs = xGroups[xUnion.Find(index)];
            int[] ys = yGroups[yUnion.Find(index)];
            snapped.Add(new Point(xs.Average(item => vertices[item].X), ys.Average(item => vertices[item].Y)));
        }
        return (snapped, horizontal, vertical);
    }

    private static int CountComponents(Dictionary<int, HashSet<int>> adjacency)
    {
        var visited = new HashSet<int>();
        int components = 0;
        foreach (int vertex in adjacency.Keys)
        {
            if (!visited.Add(vertex)) continue;
            components++;
            var stack = new Stack<int>();
            stack.Push(vertex);
            while (stack.Count > 0)
            {
                int current = stack.Pop();
                foreach (int neighbour in adjacency[current])
                    if (visited.Add(neighbour)) stack.Push(neighbour);
            }
        }
        return components;
    }

    private static object[] ExtractClosedRegionCandidates(
        IReadOnlyList<Point> vertices,
        IReadOnlyList<Edge> edges)
    {
        var graph = new Dictionary<int, HashSet<int>>();
        foreach (Edge edge in edges)
        {
            if (!graph.TryGetValue(edge.First, out HashSet<int>? firstNeighbours))
                graph[edge.First] = firstNeighbours = new HashSet<int>();
            if (!graph.TryGetValue(edge.Second, out HashSet<int>? secondNeighbours))
                graph[edge.Second] = secondNeighbours = new HashSet<int>();
            firstNeighbours.Add(edge.Second);
            secondNeighbours.Add(edge.First);
        }

        var orderedNeighbours = graph.ToDictionary(
            pair => pair.Key,
            pair => pair.Value
                .OrderBy(neighbour => Math.Atan2(
                    vertices[neighbour].Y - vertices[pair.Key].Y,
                    vertices[neighbour].X - vertices[pair.Key].X))
                .ToArray());
        var visitedDirectedEdges = new HashSet<(int From, int To)>();
        var regions = new List<(double Area, int[] VertexIds, string[] StrokeIds)>();

        foreach (var pair in orderedNeighbours)
        foreach (int neighbour in pair.Value)
        {
            int startFrom = pair.Key;
            int startTo = neighbour;
            int currentFrom = startFrom;
            int currentTo = startTo;
            var boundary = new List<int>();
            bool closed = false;

            for (int step = 0; step <= edges.Count * 2 + 1; step++)
            {
                if (!visitedDirectedEdges.Add((currentFrom, currentTo)))
                {
                    closed = currentFrom == startFrom && currentTo == startTo;
                    break;
                }

                boundary.Add(currentFrom);
                int[] around = orderedNeighbours[currentTo];
                int reverseIndex = Array.IndexOf(around, currentFrom);
                if (reverseIndex < 0 || around.Length < 2) break;

                // With neighbours sorted counter-clockwise, taking the
                // previous edge keeps the traversed face on the left.
                int next = around[(reverseIndex - 1 + around.Length) % around.Length];
                currentFrom = currentTo;
                currentTo = next;
                if (currentFrom == startFrom && currentTo == startTo)
                {
                    closed = true;
                    break;
                }
            }

            if (!closed || boundary.Count < 3) continue;
            // A bounded face with a repeated vertex is a non-simple walk
            // (commonly a wall spur/bridge). Do not label it a room polygon.
            if (boundary.Distinct().Count() != boundary.Count) continue;

            double twiceArea = 0;
            for (int index = 0; index < boundary.Count; index++)
            {
                Point a = vertices[boundary[index]];
                Point b = vertices[boundary[(index + 1) % boundary.Count]];
                twiceArea += a.X * b.Y - b.X * a.Y;
            }

            // The reverse traversal represents the unbounded exterior face.
            // Keep only positively oriented, non-degenerate bounded faces.
            double area = twiceArea / 2.0;
            if (area <= 1.0) continue;

            var boundaryEdgeKeys = new HashSet<(int First, int Second)>();
            for (int index = 0; index < boundary.Count; index++)
            {
                int first = boundary[index];
                int second = boundary[(index + 1) % boundary.Count];
                boundaryEdgeKeys.Add(first < second ? (first, second) : (second, first));
            }
            string[] strokeIds = edges
                .Where(edge => boundaryEdgeKeys.Contains(
                    edge.First < edge.Second ? (edge.First, edge.Second) : (edge.Second, edge.First)))
                .Select(edge => edge.StrokeId)
                .Distinct(StringComparer.Ordinal)
                .OrderBy(value => value, StringComparer.Ordinal)
                .ToArray();
            regions.Add((area, boundary.ToArray(), strokeIds));
        }

        return regions
            .OrderBy(region => region.Area)
            .ThenBy(region => string.Join(",", region.VertexIds), StringComparer.Ordinal)
            .Select((region, index) => (object)new
            {
                id = $"room-boundary-candidate-{index + 1}",
                vertex_ids = region.VertexIds.Select(vertex => $"v{vertex + 1}").ToArray(),
                points_mm = region.VertexIds.Select(vertex => new
                {
                    x_mm = Round2(vertices[vertex].X),
                    y_mm = Round2(vertices[vertex].Y)
                }).ToArray(),
                area_mm2 = Round2(region.Area),
                source_stroke_ids = region.StrokeIds,
                boundary_closed = true,
                room_identity = (string?)null,
                requires_human_room_assignment = true
            })
            .ToArray();
    }

    private static bool Crosses(Point a, Point b, Point c, Point d)
    {
        static double Orient(Point x, Point y, Point z) =>
            (y.X - x.X) * (z.Y - x.Y) - (y.Y - x.Y) * (z.X - x.X);
        const double epsilon = 1e-7;
        return Orient(a, b, c) * Orient(a, b, d) < -epsilon &&
               Orient(c, d, a) * Orient(c, d, b) < -epsilon;
    }

    private static double[] SolveHomography(IReadOnlyList<Point> source, IReadOnlyList<Point> target)
    {
        var matrix = new List<double[]>(8);
        var values = new List<double>(8);
        for (int i = 0; i < 4; i++)
        {
            Point p = source[i], q = target[i];
            matrix.Add(new[] { p.X, p.Y, 1d, 0d, 0d, 0d, -q.X * p.X, -q.X * p.Y });
            values.Add(q.X);
            matrix.Add(new[] { 0d, 0d, 0d, p.X, p.Y, 1d, -q.Y * p.X, -q.Y * p.Y });
            values.Add(q.Y);
        }
        double[] solution = SolveLinear(matrix.ToArray(), values.ToArray());
        return solution.Append(1d).ToArray();
    }

    private static double[] SolveLinear(double[][] matrix, double[] values)
    {
        int n = values.Length;
        var augmented = matrix.Select((row, index) => row.Concat(new[] { values[index] }).ToArray()).ToArray();
        for (int column = 0; column < n; column++)
        {
            int pivot = Enumerable.Range(column, n - column)
                .OrderByDescending(row => Math.Abs(augmented[row][column])).First();
            if (Math.Abs(augmented[pivot][column]) < 1e-12)
                throw new InvalidDataException("Perspective calibration points are degenerate.");
            (augmented[column], augmented[pivot]) = (augmented[pivot], augmented[column]);
            double divisor = augmented[column][column];
            for (int item = 0; item <= n; item++) augmented[column][item] /= divisor;
            for (int row = 0; row < n; row++)
            {
                if (row == column) continue;
                double factor = augmented[row][column];
                if (factor == 0) continue;
                for (int item = 0; item <= n; item++)
                    augmented[row][item] -= factor * augmented[column][item];
            }
        }
        return Enumerable.Range(0, n).Select(index => augmented[index][n]).ToArray();
    }

    private static Point ToPlane(Point point, double[]? homography)
    {
        if (homography is null) return point;
        double denominator = homography[6] * point.X + homography[7] * point.Y + homography[8];
        if (Math.Abs(denominator) < 1e-12)
            throw new InvalidDataException("Perspective transform maps a point to infinity.");
        return new Point(
            (homography[0] * point.X + homography[1] * point.Y + homography[2]) / denominator,
            (homography[3] * point.X + homography[4] * point.Y + homography[5]) / denominator);
    }

    private static Point ReadPointProperty(JsonElement value, string property, string field) =>
        ReadPoint(value.TryGetProperty(property, out JsonElement node) ? node : default, field);

    private static Point ReadPoint(JsonElement value, string field)
    {
        if (value.ValueKind != JsonValueKind.Array || value.GetArrayLength() != 2)
            throw new InvalidDataException($"{field} must be [x, y].");
        double x = NumberValue(value[0], field + "[0]", -1e7, 1e7);
        double y = NumberValue(value[1], field + "[1]", -1e7, 1e7);
        return new Point(x, y);
    }

    private static JsonElement RequiredObject(JsonElement value, string property)
    {
        if (value.ValueKind != JsonValueKind.Object ||
            !value.TryGetProperty(property, out JsonElement result) ||
            result.ValueKind != JsonValueKind.Object)
            throw new InvalidDataException($"{property} must be an object.");
        return result;
    }

    private static JsonElement RequiredArray(JsonElement value, string property)
    {
        if (value.ValueKind != JsonValueKind.Object ||
            !value.TryGetProperty(property, out JsonElement result) ||
            result.ValueKind != JsonValueKind.Array)
            throw new InvalidDataException($"{property} must be an array.");
        return result;
    }

    private static void RequireKind(JsonElement value, JsonValueKind kind, string message)
    {
        if (value.ValueKind != kind) throw new InvalidDataException(message);
    }

    private static string GetString(JsonElement value, string property)
    {
        if (value.ValueKind != JsonValueKind.Object ||
            !value.TryGetProperty(property, out JsonElement item) ||
            item.ValueKind != JsonValueKind.String)
            return "";
        return item.GetString() ?? "";
    }

    private static bool Boolean(JsonElement value, string property) =>
        value.ValueKind == JsonValueKind.Object &&
        value.TryGetProperty(property, out JsonElement item) &&
        item.ValueKind == JsonValueKind.True;

    private static double ReadBoundedNumber(JsonElement value, string property, double minimum, double maximum)
    {
        if (value.ValueKind != JsonValueKind.Object ||
            !value.TryGetProperty(property, out JsonElement item))
            throw new InvalidDataException($"{property} is required.");
        return NumberValue(item, property, minimum, maximum);
    }

    private static double NumberValue(JsonElement item, string field, double minimum, double maximum)
    {
        if (item.ValueKind != JsonValueKind.Number || !item.TryGetDouble(out double result) ||
            !double.IsFinite(result) || result < minimum || result > maximum)
            throw new InvalidDataException($"{field} must be finite and between {minimum:g} and {maximum:g}.");
        return result;
    }

    private static double OptionalNumber(JsonElement value, string property, double fallback, double minimum, double maximum) =>
        value.ValueKind == JsonValueKind.Object &&
        value.TryGetProperty(property, out JsonElement item) && item.ValueKind != JsonValueKind.Null
            ? NumberValue(item, property, minimum, maximum)
            : fallback;

    private static double Distance(Point a, Point b) =>
        Math.Sqrt((a.X - b.X) * (a.X - b.X) + (a.Y - b.Y) * (a.Y - b.Y));

    private static double Round2(double value) => Math.Round(value, 2, MidpointRounding.AwayFromZero);
    private static double Round3(double value) => Math.Round(value, 3, MidpointRounding.AwayFromZero);
}
