using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;

namespace NextAI.DotNetWorkspace;

/// <summary>Standalone structural draft storage, separate from native host geometry and action queues.</summary>
public static class WorkspaceStructuralSceneStore
{
    public const string SceneSchemaVersion = "nextai.workspace-structural-scene.v1";
    public const string ReceiptSchemaVersion = "nextai.workspace-structural-scene-receipt.v1";
    private const int MaximumFileBytes = 16 * 1024 * 1024;
    private const int MaximumMembers = 5000;
    private const int MaximumBarPaths = 20000;
    private const int MaximumVerticesPerBar = 4096;
    private const int MaximumTotalVertices = 200000;
    private const int MaximumConceptGeometryVertices = 200000;
    private const int MaximumConceptGeometryEdges = 400000;
    private static readonly JsonSerializerOptions JsonOptions = new() { WriteIndented = true };

    public static string ScenePath =>
        Path.Combine(HostHandoffStore.RootDirectory, "workspace", "structural-scene.json");

    public static object Publish(string drawingIntentJson)
    {
        if (string.IsNullOrWhiteSpace(drawingIntentJson) ||
            Encoding.UTF8.GetByteCount(drawingIntentJson) > MaximumFileBytes)
            throw new InvalidDataException("Workspace structural drawing intent is empty or exceeds the local scene size limit.");

        using JsonDocument intentDocument = JsonDocument.Parse(drawingIntentJson);
        JsonElement intent = intentDocument.RootElement;
        ValidateDrawingIntent(intent);

        JsonElement members = intent.GetProperty("structural_members");
        JsonElement bars = intent.GetProperty("reinforcement_bar_paths");
        int vertexCount = CountBarVertices(bars);
        string sceneId = Guid.NewGuid().ToString("N");
        string publishedAt = DateTimeOffset.UtcNow.ToString("O", CultureInfo.InvariantCulture);

        var scene = new
        {
            schema_version = SceneSchemaVersion,
            scene_mode = "calculation_candidate_draft",
            conceptual_only = false,
            calculation_verified = false,
            scene_id = sceneId,
            published_at_utc = publishedAt,
            source_candidate_sha256 = Text(intent, "source_candidate_sha256"),
            source_project_document_sha256 = Text(intent, "source_project_document_sha256"),
            units = "mm",
            structural_members = members.Clone(),
            reinforcement_bar_paths = bars.Clone(),
            structural_member_count = members.GetArrayLength(),
            reinforcement_bar_path_count = bars.GetArrayLength(),
            reinforcement_centerline_vertex_count = vertexCount,
            workspace_review_required = true,
            native_host_execution_available = false,
            native_mutation_permitted = false,
            engineering_design_approved = false,
            issue_for_construction = false
        };

        string sceneJson = JsonSerializer.Serialize(scene, JsonOptions);
        string sceneHash = Sha256(sceneJson);
        var envelope = new
        {
            schema_version = ReceiptSchemaVersion,
            scene_id = sceneId,
            published_at_utc = publishedAt,
            scene_sha256 = sceneHash,
            scene_json = sceneJson
        };
        AtomicWrite(ScenePath, JsonSerializer.Serialize(envelope, JsonOptions));

        return new
        {
            status = "workspace_structural_scene_published",
            scene_schema_version = SceneSchemaVersion,
            scene_id = sceneId,
            scene_sha256 = sceneHash,
            structural_member_count = members.GetArrayLength(),
            reinforcement_bar_path_count = bars.GetArrayLength(),
            reinforcement_centerline_vertex_count = vertexCount,
            saved_locally = true,
            workspace_review_required = true,
            engineering_design_approved = false,
            issue_for_construction = false,
            native_mutation_permitted = false,
            native_host_execution_available = false
        };
    }

    /// <summary>
    /// Stores a source-brief-bound structural layout proposal for visual review only.
    /// It does not run structural calculations or create native host objects.
    /// </summary>
    /// <summary>
    /// Validates a user-supplied conceptual structural project brief and returns
    /// the exact hash the selected external reasoning model must bind its proposal to.
    /// </summary>
    public static object PrepareProject(string projectJson)
    {
        if (string.IsNullOrWhiteSpace(projectJson) ||
            Encoding.UTF8.GetByteCount(projectJson) > 2 * 1024 * 1024)
            throw new InvalidDataException("Workspace structural project brief is empty or exceeds 2 MiB.");

        using JsonDocument projectDocument = JsonDocument.Parse(projectJson);
        JsonElement project = projectDocument.RootElement;
        if (Text(project, "schema_version") != "nextai.workspace-structural-project.v1")
            throw new InvalidDataException("Workspace structural project schema version is invalid.");

        string requestId = Text(project, "request_id");
        string projectId = Text(project, "project_id");
        if (string.IsNullOrWhiteSpace(requestId) || string.IsNullOrWhiteSpace(projectId))
            throw new InvalidDataException("Workspace structural project request_id and project_id are required.");

        JsonElement coordinateSystem = project.GetProperty("coordinate_system");
        if (Text(coordinateSystem, "units") != "mm" ||
            string.IsNullOrWhiteSpace(Text(coordinateSystem, "coordinate_system_id")))
            throw new InvalidDataException("Workspace structural project requires an identified millimetre coordinate system.");

        JsonElement basis = project.GetProperty("design_basis");
        foreach (string key in new[] { "jurisdiction", "code_id", "edition" })
            if (string.IsNullOrWhiteSpace(Text(basis, key)))
                throw new InvalidDataException("Workspace structural project requires jurisdiction, code_id and code edition.");

        string structuralSystem = Text(project, "structural_system");
        if (structuralSystem is not ("reinforced_concrete_frame" or "reinforced_concrete_wall" or "steel_frame" or "composite_frame"))
            throw new InvalidDataException("Workspace structural project requires one supported explicit structural system.");

        JsonElement external = project.GetProperty("external_reasoning");
        if (!Bool(external, "data_sharing_consent"))
            throw new InvalidDataException("Explicit user data-sharing consent is required before an external model can receive this project brief.");
        string providerId = Text(external, "provider_id");
        string modelId = Text(external, "model_id");
        if (string.IsNullOrWhiteSpace(providerId) || string.IsNullOrWhiteSpace(modelId))
            throw new InvalidDataException("Workspace structural project must identify the user-selected external provider and model.");

        JsonElement envelope = project.GetProperty("project_envelope");
        var footprint = ReadPolygon2(envelope.GetProperty("footprint_vertices_mm"), "project_envelope.footprint_vertices_mm");
        ValidateSimplePolygon(footprint, "project_envelope.footprint_vertices_mm");
        if (Math.Abs(PolygonArea(footprint)) < 10000)
            throw new InvalidDataException("The source project footprint must define a non-degenerate area of at least 0.01 m².");

        JsonElement levelsNode = envelope.GetProperty("levels");
        if (levelsNode.ValueKind != JsonValueKind.Array || levelsNode.GetArrayLength() is < 1 or > 100)
            throw new InvalidDataException("Workspace structural project requires 1–100 explicit floor/roof level elevations.");
        var levels = new List<object>();
        var levelIds = new HashSet<string>(StringComparer.Ordinal);
        double? previousElevation = null;
        foreach (JsonElement level in levelsNode.EnumerateArray())
        {
            string levelId = Text(level, "level_id");
            if (string.IsNullOrWhiteSpace(levelId) || !levelIds.Add(levelId) ||
                !Number(level, "elevation_mm", out double elevation))
                throw new InvalidDataException("Building level IDs must be unique and each elevation_mm must be finite.");
            if (previousElevation.HasValue && elevation <= previousElevation.Value)
                throw new InvalidDataException("Building levels must be ordered by strictly increasing elevation.");
            levels.Add(new { level_id = levelId, elevation_mm = elevation, label = Text(level, "label") });
            previousElevation = elevation;
        }

        return new
        {
            status = "workspace_structural_project_prepared",
            schema_version = "nextai.workspace-structural-project.v1",
            request_id = requestId,
            project_id = projectId,
            project_json_sha256 = Sha256(projectJson),
            coordinate_system_id = Text(coordinateSystem, "coordinate_system_id"),
            units = "mm",
            footprint_vertices_mm = footprint,
            levels,
            design_basis = new
            {
                jurisdiction = Text(basis, "jurisdiction"),
                code_id = Text(basis, "code_id"),
                edition = Text(basis, "edition"),
                national_annex = Text(basis, "national_annex")
            },
            structural_system = structuralSystem,
            external_provider_id = providerId,
            external_provider_model_id = modelId,
            data_sharing_consent_verified = true,
            workspace_only = true,
            calculation_verified = false,
            engineering_design_approved = false,
            native_mutation_permitted = false
        };
    }

    public static object PublishConcept(string projectJson, string conceptJson)
    {
        if (string.IsNullOrWhiteSpace(projectJson) || string.IsNullOrWhiteSpace(conceptJson) ||
            Encoding.UTF8.GetByteCount(projectJson) > 2 * 1024 * 1024 ||
            Encoding.UTF8.GetByteCount(conceptJson) > MaximumFileBytes)
            throw new InvalidDataException("Workspace structural project brief or concept exceeds its local size limit.");

        using JsonDocument projectDocument = JsonDocument.Parse(projectJson);
        using JsonDocument conceptDocument = JsonDocument.Parse(conceptJson);
        JsonElement project = projectDocument.RootElement;
        JsonElement concept = conceptDocument.RootElement;
        ValidateConceptBrief(project, concept, projectJson);
        JsonElement members = concept.GetProperty("members");
        JsonElement envelope = project.GetProperty("project_envelope");
        var sceneFootprint = ReadPolygon2(envelope.GetProperty("footprint_vertices_mm"), "project_envelope.footprint_vertices_mm");
        var sceneMembers = new List<object>();
        int geometricMemberCount = 0;
        int totalGeometryVertices = 0;
        int totalGeometryEdges = 0;

        foreach (JsonElement member in members.EnumerateArray())
        {
            string memberId = Text(member, "member_id");
            string memberType = Text(member, "member_type");
            string levelId = Text(member, "level_id");
            JsonElement geometry = member.GetProperty("geometry");
            WorkspaceStructuralWireframe mesh;
            if (Text(geometry, "representation") == "linear_prismatic_member_mm")
            {
                double[] start = ReadVector3(geometry.GetProperty("start_mm"), memberId + ".start_mm");
                double[] end = ReadVector3(geometry.GetProperty("end_mm"), memberId + ".end_mm");
                double width = ReadPositive(geometry, "width_mm", 25, 3000);
                double depth = ReadPositive(geometry, "depth_mm", 25, 3000);
                double rotation = OptionalNumber(geometry, "section_rotation_deg", 0);
                mesh = BuildLinearMemberMesh(start, end, width, depth, rotation);
            }
            else if (Text(geometry, "representation") == "horizontal_slab_polygon_mm")
            {
                var boundary = ReadPolygon3(geometry.GetProperty("boundary_mm"), memberId + ".boundary_mm");
                double thickness = ReadPositive(geometry, "thickness_mm", 50, 1000);
                mesh = BuildSlabMesh(boundary, thickness);
            }
            else
            {
                throw new InvalidDataException(memberId + ": unsupported conceptual structural geometry representation.");
            }

            if (mesh.vertices.Any(point => !PointInsidePolygon(point[0], point[1], sceneFootprint)))
                throw new InvalidDataException(memberId + ": the proposed member section/solid extends outside the source project footprint.");
            totalGeometryVertices = checked(totalGeometryVertices + mesh.vertices.Count);
            totalGeometryEdges = checked(totalGeometryEdges + mesh.edges.Count);
            if (totalGeometryVertices > MaximumConceptGeometryVertices || totalGeometryEdges > MaximumConceptGeometryEdges)
                throw new InvalidDataException("The proposed structural concept exceeds the aggregate local wireframe geometry limits.");

            sceneMembers.Add(new
            {
                member_id = memberId,
                member_type = memberType,
                level_id = levelId,
                geometry_3d = mesh
            });
            geometricMemberCount++;
        }

        string sceneId = Guid.NewGuid().ToString("N");
        string publishedAt = DateTimeOffset.UtcNow.ToString("O", CultureInfo.InvariantCulture);
        string projectHash = Sha256(projectJson);
        string conceptHash = Sha256(conceptJson);
        var scene = new
        {
            schema_version = SceneSchemaVersion,
            scene_mode = "conceptual_layout_draft",
            scene_id = sceneId,
            published_at_utc = publishedAt,
            source_candidate_sha256 = conceptHash,
            source_project_document_sha256 = projectHash,
            project_json_sha256 = projectHash,
            concept_candidate_id = Text(concept, "candidate_id"),
            external_provider_id = Text(concept, "provider_id"),
            external_provider_model_id = Text(concept, "provider_model_id"),
            design_basis = project.GetProperty("design_basis").Clone(),
            project_envelope = envelope.Clone(),
            coordinate_system_id = Text(project.GetProperty("coordinate_system"), "coordinate_system_id"),
            units = "mm",
            structural_members = sceneMembers,
            reinforcement_bar_paths = Array.Empty<object>(),
            structural_member_count = sceneMembers.Count,
            reinforcement_bar_path_count = 0,
            reinforcement_centerline_vertex_count = 0,
            workspace_review_required = true,
            conceptual_only = true,
            calculation_verified = false,
            engineering_design_approved = false,
            issue_for_construction = false,
            native_host_execution_available = false,
            native_mutation_permitted = false
        };

        string sceneJson = JsonSerializer.Serialize(scene, JsonOptions);
        string sceneHash = Sha256(sceneJson);
        var receipt = new
        {
            schema_version = ReceiptSchemaVersion,
            scene_id = sceneId,
            published_at_utc = publishedAt,
            scene_sha256 = sceneHash,
            scene_json = sceneJson
        };
        AtomicWrite(ScenePath, JsonSerializer.Serialize(receipt, JsonOptions));

        return new
        {
            status = "workspace_structural_concept_published",
            scene_mode = "conceptual_layout_draft",
            scene_id = sceneId,
            scene_sha256 = sceneHash,
            project_json_sha256 = projectHash,
            concept_candidate_sha256 = conceptHash,
            structural_member_count = sceneMembers.Count,
            geometric_member_count = geometricMemberCount,
            workspace_review_required = true,
            conceptual_only = true,
            calculation_verified = false,
            engineering_design_approved = false,
            issue_for_construction = false,
            native_mutation_permitted = false,
            native_host_execution_available = false
        };
    }

    private static void ValidateConceptBrief(
        JsonElement project, JsonElement concept, string projectJson)
    {
        if (Text(project, "schema_version") != "nextai.workspace-structural-project.v1" ||
            Text(concept, "schema_version") != "nextai.workspace-structural-concept.v1" ||
            Text(concept, "candidate_status") != "conceptual_draft")
            throw new InvalidDataException("Workspace structural concept/project schema or candidate status is invalid.");

        string requestId = Text(project, "request_id");
        string projectId = Text(project, "project_id");
        if (string.IsNullOrWhiteSpace(requestId) || string.IsNullOrWhiteSpace(projectId) ||
            Text(concept, "request_id") != requestId ||
            Text(concept, "project_id") != projectId)
            throw new InvalidDataException("Structural concept request/project identity does not match the exact workspace project brief.");

        JsonElement coordinateSystem = project.GetProperty("coordinate_system");
        if (Text(coordinateSystem, "units") != "mm" ||
            string.IsNullOrWhiteSpace(Text(coordinateSystem, "coordinate_system_id")))
            throw new InvalidDataException("The workspace structural concept requires an identified millimetre coordinate system.");

        JsonElement consent = project.GetProperty("external_reasoning");
        if (!Bool(consent, "data_sharing_consent"))
            throw new InvalidDataException("User consent for the selected external reasoning provider is required.");
        string providerId = Text(consent, "provider_id");
        string modelId = Text(consent, "model_id");
        if (string.IsNullOrWhiteSpace(providerId) || string.IsNullOrWhiteSpace(modelId) ||
            Text(concept, "provider_id") != providerId ||
            Text(concept, "provider_model_id") != modelId)
            throw new InvalidDataException("Structural concept provider/model does not match the user-selected external reasoning provider.");

        JsonElement basis = project.GetProperty("design_basis");
        foreach (string key in new[] { "jurisdiction", "code_id", "edition" })
            if (string.IsNullOrWhiteSpace(Text(basis, key)))
                throw new InvalidDataException("The workspace concept must identify the selected jurisdiction, design code and edition.");
        if (string.IsNullOrWhiteSpace(Text(project, "structural_system")))
            throw new InvalidDataException("The proposed structural system must be explicit in the project brief.");

        string projectHash = Sha256(projectJson);
        if (Text(concept, "project_json_sha256") != projectHash)
            throw new InvalidDataException("Structural concept is not bound to the exact workspace project brief SHA-256.");

        JsonElement projectEnvelope = project.GetProperty("project_envelope");
        JsonElement footprintNode = projectEnvelope.GetProperty("footprint_vertices_mm");
        var footprint = ReadPolygon2(footprintNode, "project_envelope.footprint_vertices_mm");
        ValidateSimplePolygon(footprint, "project_envelope.footprint_vertices_mm");
        if (footprint.Count < 3 || Math.Abs(PolygonArea(footprint)) < 10000)
            throw new InvalidDataException("The source project footprint must define a non-degenerate area of at least 0.01 m².");

        JsonElement levelsNode = projectEnvelope.GetProperty("levels");
        if (levelsNode.ValueKind != JsonValueKind.Array || levelsNode.GetArrayLength() is < 1 or > 100)
            throw new InvalidDataException("The source project requires 1–100 explicit building level elevations.");
        var levels = new Dictionary<string, double>(StringComparer.Ordinal);
        double? previousElevation = null;
        foreach (JsonElement level in levelsNode.EnumerateArray())
        {
            string levelId = Text(level, "level_id");
            if (string.IsNullOrWhiteSpace(levelId) || levels.ContainsKey(levelId) ||
                !Number(level, "elevation_mm", out double elevation))
                throw new InvalidDataException("Building level IDs must be unique and each level must have a finite elevation_mm.");
            if (previousElevation.HasValue && elevation <= previousElevation.Value)
                throw new InvalidDataException("Building levels must be ordered by strictly increasing elevation.");
            levels.Add(levelId, elevation);
            previousElevation = elevation;
        }

        JsonElement members = concept.GetProperty("members");
        if (members.ValueKind != JsonValueKind.Array || members.GetArrayLength() is < 1 or > MaximumMembers)
            throw new InvalidDataException("A conceptual structural layout requires 1–5,000 proposed members.");

        var ids = new HashSet<string>(StringComparer.Ordinal);
        double minElevation = levels.Values.Min();
        double maxElevation = levels.Values.Max();
        foreach (JsonElement member in members.EnumerateArray())
        {
            string id = Text(member, "member_id");
            string type = Text(member, "member_type");
            string levelId = Text(member, "level_id");
            if (string.IsNullOrWhiteSpace(id) || !ids.Add(id) ||
                type is not ("beam" or "column" or "slab") ||
                !levels.TryGetValue(levelId, out double levelElevation))
                throw new InvalidDataException("Every proposed member needs a unique ID, supported member type and project level.");

            JsonElement geometry = member.GetProperty("geometry");
            if (Text(geometry, "representation") == "linear_prismatic_member_mm")
            {
                if (type == "slab")
                    throw new InvalidDataException(id + ": slabs must use polygonal slab geometry.");
                double[] start = ReadVector3(geometry.GetProperty("start_mm"), id + ".start_mm");
                double[] end = ReadVector3(geometry.GetProperty("end_mm"), id + ".end_mm");
                double length = Distance(start, end);
                if (length < 100 || length > 100000)
                    throw new InvalidDataException(id + ": member centreline length must be 100–100,000 mm.");
                foreach (double[] point in new[] { start, end })
                {
                    if (!PointInsidePolygon(point[0], point[1], footprint))
                        throw new InvalidDataException(id + ": member endpoint lies outside the source project footprint.");
                    if (point[2] < minElevation - 1 || point[2] > maxElevation + 1)
                        throw new InvalidDataException(id + ": member endpoint elevation lies outside the source project level range.");
                }
                if (!SegmentInsidePolygon(start, end, footprint))
                    throw new InvalidDataException(id + ": member centreline leaves the source project footprint between its endpoints.");
                ReadPositive(geometry, "width_mm", 25, 3000);
                ReadPositive(geometry, "depth_mm", 25, 3000);
                OptionalNumber(geometry, "section_rotation_deg", 0);
                if (type == "column")
                {
                    if (Math.Abs(start[0] - end[0]) > 5 || Math.Abs(start[1] - end[1]) > 5 ||
                        Math.Abs(start[2] - end[2]) < 100 ||
                        !levels.Values.Any(level => Math.Abs(start[2] - level) <= 5) ||
                        !levels.Values.Any(level => Math.Abs(end[2] - level) <= 5))
                        throw new InvalidDataException(id + ": a conceptual column must be vertical and connect two explicitly defined project levels within 5 mm tolerance.");
                }
                else if (Math.Abs(start[2] - levelElevation) > 500 || Math.Abs(end[2] - levelElevation) > 500)
                    throw new InvalidDataException(id + ": beam centreline must be within 500 mm of its assigned project level.");
            }
            else if (Text(geometry, "representation") == "horizontal_slab_polygon_mm" && type == "slab")
            {
                var boundary = ReadPolygon3(geometry.GetProperty("boundary_mm"), id + ".boundary_mm");
                var slabFootprint = boundary.Select(point => new[] { point[0], point[1] }).ToList();
                ValidateSimplePolygon(slabFootprint, id + ".boundary_mm");
                if (boundary.Count < 3 || Math.Abs(PolygonArea(slabFootprint)) < 10000)
                    throw new InvalidDataException(id + ": slab boundary must define a non-degenerate area of at least 0.01 m².");
                double thickness = ReadPositive(geometry, "thickness_mm", 50, 1000);
                for (int vertexIndex = 0; vertexIndex < boundary.Count; vertexIndex++)
                {
                    double[] point = boundary[vertexIndex];
                    double[] nextPoint = boundary[(vertexIndex + 1) % boundary.Count];
                    if (!PointInsidePolygon(point[0], point[1], footprint) ||
                        !SegmentInsidePolygon(point, nextPoint, footprint) ||
                        Math.Abs(point[2] - levelElevation) > 5 ||
                        Math.Abs(point[2] - boundary[0][2]) > 0.5)
                        throw new InvalidDataException(id + ": slab boundary must be a simple horizontal polygon inside the project footprint at the assigned level elevation.");
                }
                if (thickness >= maxElevation - minElevation && levels.Count > 1)
                    throw new InvalidDataException(id + ": slab thickness exceeds the building's vertical extent.");
            }
            else
                throw new InvalidDataException(id + ": geometry representation does not match the proposed member type.");
        }
    }

    private static WorkspaceStructuralWireframe BuildLinearMemberMesh(double[] start, double[] end, double width, double depth, double rotationDegrees)
    {
        double[] axis = Normalize(Subtract(end, start));
        double[] reference = Math.Abs(axis[2]) < 0.9 ? new[] { 0.0, 0.0, 1.0 } : new[] { 1.0, 0.0, 0.0 };
        double[] u = Normalize(Cross(axis, reference));
        double[] v = Normalize(Cross(axis, u));
        double radians = rotationDegrees * Math.PI / 180.0;
        double[] rotatedU = Add(Scale(u, Math.Cos(radians)), Scale(v, Math.Sin(radians)));
        double[] rotatedV = Add(Scale(v, Math.Cos(radians)), Scale(u, -Math.Sin(radians)));
        var vertices = new List<double[]>(8);
        foreach (double[] centre in new[] { start, end })
        {
            vertices.Add(Add(Add(centre, Scale(rotatedU, -width / 2)), Scale(rotatedV, -depth / 2)));
            vertices.Add(Add(Add(centre, Scale(rotatedU, width / 2)), Scale(rotatedV, -depth / 2)));
            vertices.Add(Add(Add(centre, Scale(rotatedU, -width / 2)), Scale(rotatedV, depth / 2)));
            vertices.Add(Add(Add(centre, Scale(rotatedU, width / 2)), Scale(rotatedV, depth / 2)));
        }
        int[][] edges =
        {
            new[] {0,1}, new[] {1,3}, new[] {3,2}, new[] {2,0},
            new[] {4,5}, new[] {5,7}, new[] {7,6}, new[] {6,4},
            new[] {0,4}, new[] {1,5}, new[] {2,6}, new[] {3,7}
        };
        return new WorkspaceStructuralWireframe("oriented_box_wireframe_mm", vertices, edges.ToList());
    }

    private static WorkspaceStructuralWireframe BuildSlabMesh(List<double[]> boundary, double thickness)
    {
        int count = boundary.Count;
        var vertices = new List<double[]>(count * 2);
        vertices.AddRange(boundary.Select(point => (double[])point.Clone()));
        vertices.AddRange(boundary.Select(point => new[] { point[0], point[1], point[2] - thickness }));
        var edges = new List<int[]>();
        for (int i = 0; i < count; i++)
        {
            int next = (i + 1) % count;
            edges.Add(new[] { i, next });
            edges.Add(new[] { count + i, count + next });
            edges.Add(new[] { i, count + i });
        }
        return new WorkspaceStructuralWireframe("polygonal_slab_wireframe_mm", vertices, edges);
    }

    private static List<double[]> ReadPolygon2(JsonElement value, string label)
    {
        if (value.ValueKind != JsonValueKind.Array || value.GetArrayLength() is < 3 or > 256)
            throw new InvalidDataException(label + " must contain 3–256 vertices.");
        var points = new List<double[]>();
        foreach (JsonElement vertex in value.EnumerateArray())
        {
            if (vertex.ValueKind != JsonValueKind.Array || vertex.GetArrayLength() != 2)
                throw new InvalidDataException(label + " vertices must contain exactly [x,y] millimetre coordinates.");
            points.Add(new[] { ReadFinite(vertex[0], label), ReadFinite(vertex[1], label) });
        }
        return points;
    }

    private static List<double[]> ReadPolygon3(JsonElement value, string label)
    {
        if (value.ValueKind != JsonValueKind.Array || value.GetArrayLength() is < 3 or > 256)
            throw new InvalidDataException(label + " must contain 3–256 vertices.");
        return value.EnumerateArray().Select(vertex => ReadVector3(vertex, label)).ToList();
    }

    private static double[] ReadVector3(JsonElement value, string label)
    {
        if (value.ValueKind != JsonValueKind.Array || value.GetArrayLength() != 3)
            throw new InvalidDataException(label + " must contain exactly [x,y,z] millimetre coordinates.");
        return value.EnumerateArray().Select(item => ReadFinite(item, label)).ToArray();
    }

    private static double ReadFinite(JsonElement value, string label)
    {
        if (value.ValueKind != JsonValueKind.Number || !value.TryGetDouble(out double number) ||
            double.IsNaN(number) || double.IsInfinity(number) || Math.Abs(number) > 10000000)
            throw new InvalidDataException(label + " coordinates/dimensions must be finite and within ±10,000,000 mm.");
        return number;
    }

    private static double ReadPositive(JsonElement value, string name, double minimum, double maximum)
    {
        if (!Number(value, name, out double number) || number < minimum || number > maximum)
            throw new InvalidDataException(name + " must be within " + minimum.ToString(CultureInfo.InvariantCulture) +
                "–" + maximum.ToString(CultureInfo.InvariantCulture) + " mm.");
        return number;
    }

    private static double OptionalNumber(JsonElement value, string name, double fallback)
    {
        if (!value.TryGetProperty(name, out JsonElement node)) return fallback;
        if (node.ValueKind != JsonValueKind.Number || !node.TryGetDouble(out double number) ||
            double.IsNaN(number) || double.IsInfinity(number) || Math.Abs(number) > 3600)
            throw new InvalidDataException(name + " must be a finite angle in degrees.");
        return number;
    }

    private sealed class WorkspaceStructuralWireframe
    {
        public string representation { get; }
        public List<double[]> vertices { get; }
        public List<int[]> edges { get; }

        public WorkspaceStructuralWireframe(string representation, List<double[]> vertices, List<int[]> edges)
        {
            this.representation = representation;
            this.vertices = vertices;
            this.edges = edges;
        }
    }

    private static void ValidateSimplePolygon(List<double[]> polygon, string label)
    {
        if (polygon.Count < 3)
            throw new InvalidDataException(label + " must have at least three vertices.");
        for (int i = 0; i < polygon.Count; i++)
        {
            double[] a = polygon[i];
            double[] b = polygon[(i + 1) % polygon.Count];
            if (Math.Abs(a[0] - b[0]) < 1e-7 && Math.Abs(a[1] - b[1]) < 1e-7)
                throw new InvalidDataException(label + " contains a repeated consecutive vertex or zero-length edge.");
        }

        for (int i = 0; i < polygon.Count; i++)
        {
            double[] a = polygon[i], b = polygon[(i + 1) % polygon.Count];
            for (int j = i + 1; j < polygon.Count; j++)
            {
                if (j == i || j == (i + 1) % polygon.Count || (j + 1) % polygon.Count == i)
                    continue;
                double[] c = polygon[j], d = polygon[(j + 1) % polygon.Count];
                if (SegmentsIntersect(a, b, c, d))
                    throw new InvalidDataException(label + " self-intersects or touches a non-adjacent edge.");
            }
        }
    }

    private static bool SegmentsIntersect(double[] a, double[] b, double[] c, double[] d)
    {
        static double Orientation(double[] p, double[] q, double[] r) =>
            (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0]);
        static bool OnSegment(double[] p, double[] q, double[] r) =>
            q[0] >= Math.Min(p[0], r[0]) - 1e-7 && q[0] <= Math.Max(p[0], r[0]) + 1e-7 &&
            q[1] >= Math.Min(p[1], r[1]) - 1e-7 && q[1] <= Math.Max(p[1], r[1]) + 1e-7;

        double o1 = Orientation(a, b, c), o2 = Orientation(a, b, d);
        double o3 = Orientation(c, d, a), o4 = Orientation(c, d, b);
        if (((o1 > 1e-7 && o2 < -1e-7) || (o1 < -1e-7 && o2 > 1e-7)) &&
            ((o3 > 1e-7 && o4 < -1e-7) || (o3 < -1e-7 && o4 > 1e-7)))
            return true;
        return Math.Abs(o1) <= 1e-7 && OnSegment(a, c, b) ||
            Math.Abs(o2) <= 1e-7 && OnSegment(a, d, b) ||
            Math.Abs(o3) <= 1e-7 && OnSegment(c, a, d) ||
            Math.Abs(o4) <= 1e-7 && OnSegment(c, b, d);
    }

    private static bool SegmentInsidePolygon(double[] start, double[] end, List<double[]> polygon)
    {
        const int samples = 32;
        for (int i = 0; i <= samples; i++)
        {
            double t = (double)i / samples;
            double x = start[0] + (end[0] - start[0]) * t;
            double y = start[1] + (end[1] - start[1]) * t;
            if (!PointInsidePolygon(x, y, polygon)) return false;
        }
        return true;
    }

    private static double PolygonArea(List<double[]> points)
    {
        double area = 0;
        for (int i = 0; i < points.Count; i++)
        {
            double[] current = points[i];
            double[] next = points[(i + 1) % points.Count];
            area += current[0] * next[1] - next[0] * current[1];
        }
        return area / 2.0;
    }

    private static bool PointInsidePolygon(double x, double y, List<double[]> polygon)
    {
        bool inside = false;
        for (int i = 0, j = polygon.Count - 1; i < polygon.Count; j = i++)
        {
            double xi = polygon[i][0], yi = polygon[i][1];
            double xj = polygon[j][0], yj = polygon[j][1];
            double cross = (x - xi) * (yj - yi) - (y - yi) * (xj - xi);
            if (Math.Abs(cross) < 1e-6 &&
                x >= Math.Min(xi, xj) - 1e-6 && x <= Math.Max(xi, xj) + 1e-6 &&
                y >= Math.Min(yi, yj) - 1e-6 && y <= Math.Max(yi, yj) + 1e-6)
                return true;
            bool crosses = (yi > y) != (yj > y) &&
                x < (xj - xi) * (y - yi) / (yj - yi) + xi;
            if (crosses) inside = !inside;
        }
        return inside;
    }

    private static double Distance(double[] a, double[] b) => Math.Sqrt(Dot(Subtract(a, b), Subtract(a, b)));
    private static double[] Add(double[] a, double[] b) => new[] { a[0] + b[0], a[1] + b[1], a[2] + b[2] };
    private static double[] Subtract(double[] a, double[] b) => new[] { a[0] - b[0], a[1] - b[1], a[2] - b[2] };
    private static double[] Scale(double[] a, double factor) => new[] { a[0] * factor, a[1] * factor, a[2] * factor };
    private static double Dot(double[] a, double[] b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
    private static double[] Cross(double[] a, double[] b) => new[]
    {
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0]
    };
    private static double[] Normalize(double[] value)
    {
        double length = Math.Sqrt(Dot(value, value));
        if (length < 1e-9 || double.IsNaN(length) || double.IsInfinity(length))
            throw new InvalidDataException("Cannot build a structural member mesh from a zero or invalid centreline.");
        return Scale(value, 1.0 / length);
    }

    public static JsonDocument? Read()
    {
        try
        {
            string path = ScenePath;
            if (!File.Exists(path)) return null;
            var info = new FileInfo(path);
            if (info.Length <= 0 || info.Length > MaximumFileBytes) return null;

            using JsonDocument envelopeDocument = JsonDocument.Parse(File.ReadAllText(path, Encoding.UTF8));
            JsonElement envelope = envelopeDocument.RootElement;
            string envelopeSceneId = Text(envelope, "scene_id");
            string envelopePublishedAt = Text(envelope, "published_at_utc");
            string envelopeHash = Text(envelope, "scene_sha256");
            if (Text(envelope, "schema_version") != ReceiptSchemaVersion ||
                string.IsNullOrWhiteSpace(envelopeSceneId) ||
                string.IsNullOrWhiteSpace(envelopePublishedAt) ||
                !IsSha256(envelopeHash)) return null;

            string sceneJson = Text(envelope, "scene_json");
            if (string.IsNullOrWhiteSpace(sceneJson) ||
                Encoding.UTF8.GetByteCount(sceneJson) > MaximumFileBytes ||
                !string.Equals(Sha256(sceneJson), envelopeHash, StringComparison.Ordinal))
                return null;

            using JsonDocument sceneDocument = JsonDocument.Parse(sceneJson);
            JsonElement sceneRoot = sceneDocument.RootElement;
            if (!string.Equals(Text(sceneRoot, "scene_id"), envelopeSceneId, StringComparison.Ordinal) ||
                !string.Equals(Text(sceneRoot, "published_at_utc"), envelopePublishedAt, StringComparison.Ordinal))
                return null;
            ValidatePersistedScene(sceneRoot);
            return JsonDocument.Parse(sceneRoot.GetRawText());
        }
        catch (Exception ex) when (
            ex is IOException || ex is UnauthorizedAccessException || ex is JsonException ||
            ex is InvalidDataException || ex is ArgumentException || ex is FormatException ||
            ex is InvalidOperationException || ex is KeyNotFoundException || ex is OverflowException)
        {
            return null;
        }
    }

    public static object Status()
    {
        using JsonDocument? scene = Read();
        if (scene is null)
            return new { status = "no_workspace_structural_scene", scene_available = false, native_mutation_permitted = false };
        JsonElement root = scene.RootElement;
        return new
        {
            status = "workspace_structural_scene_available",
            scene_available = true,
            scene_id = Text(root, "scene_id"),
            scene_mode = Text(root, "scene_mode"),
            conceptual_only = Bool(root, "conceptual_only"),
            calculation_verified = Bool(root, "calculation_verified"),
            scene_sha256 = Sha256(root.GetRawText()),
            published_at_utc = Text(root, "published_at_utc"),
            structural_member_count = Int(root, "structural_member_count"),
            reinforcement_bar_path_count = Int(root, "reinforcement_bar_path_count"),
            reinforcement_centerline_vertex_count = Int(root, "reinforcement_centerline_vertex_count"),
            workspace_review_required = true,
            engineering_design_approved = false,
            issue_for_construction = false,
            native_mutation_permitted = false
        };
    }

    public static bool Clear()
    {
        string path = ScenePath;
        if (!File.Exists(path)) return false;
        File.Delete(path);
        return true;
    }

    private static void ValidateDrawingIntent(JsonElement intent)
    {
        if (intent.ValueKind != JsonValueKind.Object ||
            Text(intent, "status") != "workspace_structural_drawing_intent_prepared" ||
            Text(intent, "schema_version") != "nextai.workspace-structural-drawing-intent.v1" ||
            Text(intent, "target_surface") != "nextai_standalone_workspace")
            throw new InvalidDataException("Only a Next3D-prepared workspace structural drawing intent can be published.");
        if (!Bool(intent, "workspace_output_permitted") ||
            Bool(intent, "native_mutation_permitted") || Bool(intent, "native_host_execution_available") ||
            Bool(intent, "engineering_design_approved") || Bool(intent, "issue_for_construction") ||
            !Bool(intent, "workspace_review_required"))
            throw new InvalidDataException("The structural intent does not satisfy the workspace-only draft and review boundary.");
        if (!IsSha256(Text(intent, "source_candidate_sha256")) ||
            !IsSha256(Text(intent, "source_project_document_sha256")))
            throw new InvalidDataException("The workspace scene must retain exact candidate and source-document SHA-256 bindings.");
        JsonElement members = intent.TryGetProperty("structural_members", out JsonElement m) ? m : default;
        JsonElement bars = intent.TryGetProperty("reinforcement_bar_paths", out JsonElement b) ? b : default;
        ValidateGeometry(members, bars);
    }

    private static void ValidatePersistedScene(JsonElement scene)
    {
        if (Text(scene, "schema_version") != SceneSchemaVersion || Text(scene, "units") != "mm" ||
            Bool(scene, "native_host_execution_available") || Bool(scene, "native_mutation_permitted") ||
            Bool(scene, "engineering_design_approved") || Bool(scene, "issue_for_construction") ||
            !Bool(scene, "workspace_review_required") ||
            !IsSha256(Text(scene, "source_candidate_sha256")) ||
            !IsSha256(Text(scene, "source_project_document_sha256")))
            throw new InvalidDataException("The persisted workspace scene does not satisfy its source-bound draft-only schema.");
        string sceneMode = Text(scene, "scene_mode");
        if (sceneMode is not ("conceptual_layout_draft" or "calculation_candidate_draft"))
            throw new InvalidDataException("Persisted workspace scene mode is unknown.");
        if (sceneMode == "conceptual_layout_draft" &&
            (!Bool(scene, "conceptual_only") || Bool(scene, "calculation_verified") ||
             !string.Equals(Text(scene, "project_json_sha256"), Text(scene, "source_project_document_sha256"), StringComparison.Ordinal)))
            throw new InvalidDataException("Conceptual workspace geometry must remain tied to its project brief and explicitly unverified.");
        if (sceneMode == "calculation_candidate_draft" &&
            (Bool(scene, "conceptual_only") || Bool(scene, "calculation_verified")))
            throw new InvalidDataException("A calculation candidate draft cannot be marked conceptual or independently calculation-verified.");
        JsonElement members = scene.TryGetProperty("structural_members", out JsonElement m) ? m : default;
        JsonElement bars = scene.TryGetProperty("reinforcement_bar_paths", out JsonElement b) ? b : default;
        ValidateGeometry(members, bars);
        if (Int(scene, "structural_member_count") != members.GetArrayLength() ||
            Int(scene, "reinforcement_bar_path_count") != bars.GetArrayLength() ||
            Int(scene, "reinforcement_centerline_vertex_count") != CountBarVertices(bars))
            throw new InvalidDataException("Persisted scene counts do not match its structural records and centre-lines.");
    }

    private static void ValidateGeometry(JsonElement members, JsonElement bars)
    {
        if (members.ValueKind != JsonValueKind.Array || members.GetArrayLength() is < 1 or > MaximumMembers)
            throw new InvalidDataException("A workspace structural scene requires between 1 and 5,000 validated structural members.");
        if (bars.ValueKind != JsonValueKind.Array || bars.GetArrayLength() > MaximumBarPaths)
            throw new InvalidDataException("The reinforcement bar path collection is missing or exceeds the local scene limit.");

        var memberIds = new HashSet<string>(StringComparer.Ordinal);
        foreach (JsonElement member in members.EnumerateArray())
        {
            string id = Text(member, "member_id");
            if (string.IsNullOrWhiteSpace(id) || !memberIds.Add(id) ||
                string.IsNullOrWhiteSpace(Text(member, "member_type")) ||
                string.IsNullOrWhiteSpace(Text(member, "level_id")))
                throw new InvalidDataException("Structural member IDs, member types and source level IDs must be unique and non-empty.");
        }

        int totalGeometryVertices = 0;
        int totalGeometryEdges = 0;
        foreach (JsonElement member in members.EnumerateArray())
        {
            if (!member.TryGetProperty("geometry_3d", out JsonElement geometry)) continue;
            if (geometry.ValueKind != JsonValueKind.Object ||
                Text(geometry, "representation") is not ("oriented_box_wireframe_mm" or "polygonal_slab_wireframe_mm") ||
                !geometry.TryGetProperty("vertices", out JsonElement vertices) ||
                vertices.ValueKind != JsonValueKind.Array ||
                vertices.GetArrayLength() < 6 || vertices.GetArrayLength() > 512 ||
                !geometry.TryGetProperty("edges", out JsonElement edges) ||
                edges.ValueKind != JsonValueKind.Array || edges.GetArrayLength() < 6 || edges.GetArrayLength() > 1024)
                throw new InvalidDataException("Workspace member wireframe geometry is malformed or outside its bounded mesh limits.");
            totalGeometryVertices = checked(totalGeometryVertices + vertices.GetArrayLength());
            totalGeometryEdges = checked(totalGeometryEdges + edges.GetArrayLength());
            if (totalGeometryVertices > MaximumConceptGeometryVertices || totalGeometryEdges > MaximumConceptGeometryEdges)
                throw new InvalidDataException("Persisted workspace concept exceeds the aggregate local wireframe geometry limits.");
            foreach (JsonElement vertex in vertices.EnumerateArray())
                _ = ReadVector3(vertex, "member.geometry_3d.vertices");
            foreach (JsonElement edge in edges.EnumerateArray())
                if (edge.ValueKind != JsonValueKind.Array || edge.GetArrayLength() != 2 ||
                    !edge[0].TryGetInt32(out int from) || !edge[1].TryGetInt32(out int to) ||
                    from < 0 || to < 0 || from >= vertices.GetArrayLength() || to >= vertices.GetArrayLength() || from == to)
                    throw new InvalidDataException("Workspace wireframe edges must contain two distinct in-range vertex indices.");
        }

        var barIds = new HashSet<string>(StringComparer.Ordinal);
        foreach (JsonElement bar in bars.EnumerateArray())
        {
            string barId = Text(bar, "bar_id");
            string memberId = Text(bar, "member_id");
            if (string.IsNullOrWhiteSpace(barId) || !barIds.Add(barId) || !memberIds.Contains(memberId))
                throw new InvalidDataException("Every reinforcement path must have a unique bar ID and refer to a member in the same scene.");
            JsonElement shape = bar.TryGetProperty("shape", out JsonElement sh) ? sh : default;
            if (Text(shape, "representation") != "3d_centerline_mm" ||
                !shape.TryGetProperty("vertices", out JsonElement vertices) ||
                vertices.ValueKind != JsonValueKind.Array ||
                vertices.GetArrayLength() is < 2 or > MaximumVerticesPerBar)
                throw new InvalidDataException("Each reinforcement bar must provide a bounded 3D millimetre centreline.");
            foreach (JsonElement vertex in vertices.EnumerateArray())
            {
                if (vertex.ValueKind != JsonValueKind.Array || vertex.GetArrayLength() != 3 ||
                    vertex.EnumerateArray().Any(v => v.ValueKind != JsonValueKind.Number ||
                        !v.TryGetDouble(out double n) || double.IsNaN(n) || double.IsInfinity(n)))
                    throw new InvalidDataException("Every reinforcement centreline vertex must contain exactly three finite millimetre coordinates.");
            }
        }
        if (CountBarVertices(bars) > MaximumTotalVertices)
            throw new InvalidDataException("The workspace scene exceeds the total reinforcement centreline vertex limit.");
    }

    private static int CountBarVertices(JsonElement bars)
    {
        int total = 0;
        foreach (JsonElement bar in bars.EnumerateArray())
        {
            if (!bar.TryGetProperty("shape", out JsonElement shape) ||
                !shape.TryGetProperty("vertices", out JsonElement vertices) ||
                vertices.ValueKind != JsonValueKind.Array) continue;
            total = checked(total + vertices.GetArrayLength());
        }
        return total;
    }

    private static void AtomicWrite(string path, string json)
    {
        byte[] bytes = Encoding.UTF8.GetBytes(json);
        if (bytes.Length <= 0 || bytes.Length > MaximumFileBytes)
            throw new InvalidDataException("The workspace scene envelope exceeds the local storage size limit.");
        string directory = Path.GetDirectoryName(path)!;
        Directory.CreateDirectory(directory);
        string temporary = path + "." + Guid.NewGuid().ToString("N") + ".tmp";
        try
        {
            using (var stream = new FileStream(temporary, FileMode.CreateNew, FileAccess.Write, FileShare.None))
            {
                stream.Write(bytes, 0, bytes.Length);
                stream.Flush(true);
            }
            if (File.Exists(path)) File.Replace(temporary, path, null, true);
            else File.Move(temporary, path);
        }
        finally
        {
            try { if (File.Exists(temporary)) File.Delete(temporary); } catch { }
        }
    }

    private static string Text(JsonElement value, string name) =>
        value.ValueKind == JsonValueKind.Object && value.TryGetProperty(name, out JsonElement node) &&
        node.ValueKind == JsonValueKind.String ? node.GetString() ?? string.Empty : string.Empty;

    private static bool Bool(JsonElement value, string name) =>
        value.ValueKind == JsonValueKind.Object && value.TryGetProperty(name, out JsonElement node) &&
        node.ValueKind == JsonValueKind.True;

    private static bool Number(JsonElement value, string name, out double result)
    {
        result = 0;
        return value.ValueKind == JsonValueKind.Object &&
            value.TryGetProperty(name, out JsonElement node) &&
            node.ValueKind == JsonValueKind.Number &&
            node.TryGetDouble(out result) &&
            !double.IsNaN(result) && !double.IsInfinity(result);
    }

    private static int Int(JsonElement value, string name) =>
        value.ValueKind == JsonValueKind.Object && value.TryGetProperty(name, out JsonElement node) &&
        node.TryGetInt32(out int result) ? result : -1;

    private static bool IsSha256(string value) =>
        value.Length == 64 && value.All(c => c >= '0' && c <= '9' || c >= 'a' && c <= 'f');

    private static string Sha256(string value)
    {
        using SHA256 algorithm = SHA256.Create();
        return BitConverter.ToString(algorithm.ComputeHash(Encoding.UTF8.GetBytes(value)))
            .Replace("-", string.Empty).ToLowerInvariant();
    }
}
