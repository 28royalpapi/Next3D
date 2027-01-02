using System;
using System.Collections.Concurrent;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using NextAI.DotNetWorkspace;

namespace NextAI.McpServer;

/// <summary>
/// Canonical local architectural project storage for the Next3D workspace.
/// It owns versioned semantic building models and a renderer-facing scene index.
/// It never sends construction commands to AutoCAD, Revit, FreeCAD or BIMCraft.
/// </summary>
internal static class ArchitecturalWorkspaceProjectStore
{
    private const string ManifestSchema = "nextai.architectural-workspace-project-manifest.v1";
    private const string RevisionSchema = "nextai.architectural-workspace-revision.v1";
    private const int MaximumProjectBytes = 16 * 1024 * 1024;
    private const int MaximumRevisions = 2000;
    private static readonly ConcurrentDictionary<string, object> ProjectLocks = new(StringComparer.Ordinal);
    private static readonly JsonSerializerOptions JsonOptions = new() { WriteIndented = true };

    private static string WorkspaceRoot =>
        Path.Combine(HostHandoffStore.RootDirectory, "workspace", "architecture");

    public static object Publish(string modelJson, int? expectedCurrentRevision = null, string? expectedCurrentModelSha256 = null)
    {
        if (string.IsNullOrWhiteSpace(modelJson) ||
            Encoding.UTF8.GetByteCount(modelJson) > MaximumProjectBytes)
            throw new InvalidDataException("Architectural workspace model is empty or exceeds 16 MiB.");

        JsonElement validation = AsJsonElement(ArchitecturalBuildingModelV2Validator.Validate(modelJson));
        if (Text(validation, "validation_status") != "PASS_GEOMETRY_AND_SEMANTIC_CONTRACT")
            throw new InvalidDataException("The architectural model failed deterministic geometry/semantic validation and cannot be published: " +
                JsonSerializer.Serialize(validation));

        using JsonDocument modelDocument = JsonDocument.Parse(modelJson);
        JsonElement model = modelDocument.RootElement;
        Require(Text(model, "schema_version") == "nextai.architectural-building-model.v2",
            "Only the validated semantic architectural building-model v2 can be published to this workspace route.");
        Require(model.TryGetProperty("mutation_permitted", out JsonElement mutation) &&
                mutation.ValueKind == JsonValueKind.False,
            "A workspace design candidate must retain mutation_permitted=false.");

        JsonElement project = model.GetProperty("project");
        string projectId = SafeProjectId(Text(project, "id"));
        string modelHash = Sha256(modelJson);
        string validationJson = JsonSerializer.Serialize(validation);
        string validationHash = Sha256(validationJson);
        string directory = ProjectDirectory(projectId);
        object gate = ProjectLocks.GetOrAdd(projectId, _ => new object());

        lock (gate)
        {
            Directory.CreateDirectory(directory);
            string manifestPath = Path.Combine(directory, "manifest.json");
            JsonDocument? priorDocument = ReadJsonIfPresent(manifestPath);
            int previousRevision = 0;
            string? previousHash = null;
            var history = new List<JsonElement>();

            if (priorDocument is not null)
            {
                JsonElement prior = priorDocument.RootElement;
                Require(Text(prior, "schema_version") == ManifestSchema,
                    "The stored architectural project manifest has an unsupported schema.");
                previousRevision = prior.GetProperty("current_revision").GetInt32();
                previousHash = OptionalText(prior, "current_model_sha256");
                if (prior.TryGetProperty("revision_history", out JsonElement priorHistory) &&
                    priorHistory.ValueKind == JsonValueKind.Array)
                {
                    history.AddRange(priorHistory.EnumerateArray().Select(item => item.Clone()));
                }
            }

            if (expectedCurrentRevision.HasValue || expectedCurrentModelSha256 is not null)
            {
                if (priorDocument is null)
                    throw new InvalidOperationException("The approved architectural edit is stale because the project no longer exists.");

                if (!expectedCurrentRevision.HasValue || expectedCurrentModelSha256 is null ||
                    previousRevision != expectedCurrentRevision.Value ||
                    !string.Equals(previousHash, expectedCurrentModelSha256, StringComparison.Ordinal))
                {
                    priorDocument?.Dispose();
                    throw new InvalidOperationException(
                        "The approved architectural edit is stale: the current workspace revision or model hash changed after preview. Create a new preview before applying.");
                }
            }

            if (string.Equals(previousHash, modelHash, StringComparison.Ordinal))
            {
                priorDocument?.Dispose();
                return new
                {
                    status = "workspace_model_unchanged",
                    workspace = "Next3D_internal_architectural_workspace",
                    project_id = projectId,
                    revision = previousRevision,
                    model_sha256 = modelHash,
                    validation_sha256 = validationHash,
                    geometry_validation = validation,
                    native_application_commands_used = false,
                    native_host_execution_status = "NOT_EXECUTED",
                    export_status = "NOT_REQUESTED",
                    requires_architectural_review = true
                };
            }
            priorDocument?.Dispose();

            if (previousRevision >= MaximumRevisions)
                throw new InvalidOperationException("This workspace project reached the configured 2,000-revision limit.");
            int revision = previousRevision + 1;
            string publishedAt = DateTimeOffset.UtcNow.ToString("O", CultureInfo.InvariantCulture);
            string revisionId = revision.ToString("D6", CultureInfo.InvariantCulture) + "-" + modelHash[..12];
            string revisionsDirectory = Path.Combine(directory, "revisions");
            Directory.CreateDirectory(revisionsDirectory);

            var revisionEnvelope = new
            {
                schema_version = RevisionSchema,
                project_id = projectId,
                revision,
                revision_id = revisionId,
                created_at_utc = publishedAt,
                model_sha256 = modelHash,
                previous_model_sha256 = previousHash,
                validation_sha256 = validationHash,
                publish_reason = "validated_architectural_candidate",
                workspace_only = true,
                model_json = modelJson,
                validation_json = validationJson
            };
            AtomicWrite(Path.Combine(revisionsDirectory, revisionId + ".json"),
                JsonSerializer.Serialize(revisionEnvelope, JsonOptions));

            history.Add(JsonSerializer.SerializeToElement(new
            {
                revision,
                revision_id = revisionId,
                model_sha256 = modelHash,
                validation_sha256 = validationHash,
                created_at_utc = publishedAt
            }));
            var manifest = new
            {
                schema_version = ManifestSchema,
                project_id = projectId,
                project_name = Text(project, "name"),
                current_revision = revision,
                current_revision_id = revisionId,
                current_model_sha256 = modelHash,
                previous_model_sha256 = previousHash,
                validation_sha256 = validationHash,
                updated_at_utc = publishedAt,
                model_schema_version = "nextai.architectural-building-model.v2",
                project_mode = "workspace_architectural_review_candidate",
                workspace_only = true,
                native_application_commands_used = false,
                native_host_execution_status = "NOT_EXECUTED",
                export_status = "NOT_REQUESTED",
                revision_history = history
            };
            AtomicWrite(manifestPath, JsonSerializer.Serialize(manifest, JsonOptions));
            AtomicWrite(Path.Combine(directory, "model.v2.json"), modelJson);

            object scene = BuildSceneIndex(model, projectId, revision, modelHash);
            return new
            {
                status = "workspace_architectural_model_published",
                workspace = "Next3D_internal_architectural_workspace",
                project_id = projectId,
                project_name = Text(project, "name"),
                revision,
                revision_id = revisionId,
                model_sha256 = modelHash,
                validation_sha256 = validationHash,
                geometry_validation = validation,
                scene_index = scene,
                saved_locally = true,
                workspace_review_required = true,
                native_application_commands_used = false,
                native_host_execution_status = "NOT_EXECUTED",
                export_status = "NOT_REQUESTED",
                code_compliance_status = "NOT_ASSESSED",
                professional_approval = "NOT_PROVIDED",
                mutation_permitted = false
            };
        }
    }

    public static object GetProject(string projectId, int revision = 0)
    {
        string safeId = SafeProjectId(projectId);
        string directory = ProjectDirectory(safeId);
        string manifestPath = Path.Combine(directory, "manifest.json");
        using JsonDocument manifest = JsonDocument.Parse(File.ReadAllText(manifestPath, Encoding.UTF8));
        JsonElement root = manifest.RootElement;
        Require(Text(root, "schema_version") == ManifestSchema, "Stored architectural workspace manifest is invalid.");
        int selectedRevision = revision <= 0 ? root.GetProperty("current_revision").GetInt32() : revision;
        Require(selectedRevision >= 1 && selectedRevision <= root.GetProperty("current_revision").GetInt32(),
            "Requested architectural workspace revision does not exist.");

        string revisionDirectory = Path.Combine(directory, "revisions");
        string revisionPath;
        if (selectedRevision == root.GetProperty("current_revision").GetInt32())
        {
            string currentRevisionId = Text(root, "current_revision_id");
            revisionPath = Path.Combine(revisionDirectory, currentRevisionId + ".json");
        }
        else
        {
            string? found = Directory.EnumerateFiles(revisionDirectory, selectedRevision.ToString("D6", CultureInfo.InvariantCulture) + "-*.json")
                .SingleOrDefault();
            revisionPath = found ?? throw new FileNotFoundException("Architectural workspace revision was not found.");
        }

        using JsonDocument revisionDocument = JsonDocument.Parse(File.ReadAllText(revisionPath, Encoding.UTF8));
        JsonElement revisionRoot = revisionDocument.RootElement;
        Require(Text(revisionRoot, "schema_version") == RevisionSchema, "Stored architectural workspace revision is invalid.");
        string modelJson = Text(revisionRoot, "model_json");
        using JsonDocument model = JsonDocument.Parse(modelJson);
        using JsonDocument validationDocument = JsonDocument.Parse(Text(revisionRoot, "validation_json"));
        JsonElement validation = validationDocument.RootElement.Clone();
        return new
        {
            status = "workspace_architectural_project_loaded",
            workspace = "Next3D_internal_architectural_workspace",
            manifest = root.Clone(),
            revision = revisionRoot.GetProperty("revision").GetInt32(),
            model_sha256 = Text(revisionRoot, "model_sha256"),
            model = model.RootElement.Clone(),
            geometry_validation = validation,
            scene_index = BuildSceneIndex(model.RootElement, safeId,
                revisionRoot.GetProperty("revision").GetInt32(), Text(revisionRoot, "model_sha256")),
            native_application_commands_used = false,
            native_host_execution_status = "NOT_EXECUTED",
            export_status = "NOT_REQUESTED"
        };
    }

    public static object GetPlanView(string projectId, string buildingId, string levelId, int revision = 0)
    {
        // Reuse the canonical, hash-pinned revision loader. Rendering never edits
        // the project model and cannot bypass the publication geometry validator.
        using JsonDocument loaded = JsonDocument.Parse(JsonSerializer.Serialize(GetProject(projectId, revision)));
        JsonElement model = loaded.RootElement.GetProperty("model");
        return ArchitecturalWorkspaceSvgRenderer.RenderPlanView(model, buildingId, levelId);
    }

    public static object ListProjects()
    {
        Directory.CreateDirectory(WorkspaceRoot);
        var projects = new List<object>();
        foreach (string directory in Directory.EnumerateDirectories(WorkspaceRoot))
        {
            string path = Path.Combine(directory, "manifest.json");
            if (!File.Exists(path)) continue;
            try
            {
                using JsonDocument manifest = JsonDocument.Parse(File.ReadAllText(path, Encoding.UTF8));
                JsonElement item = manifest.RootElement;
                if (Text(item, "schema_version") != ManifestSchema) continue;
                projects.Add(new
                {
                    project_id = Text(item, "project_id"),
                    project_name = Text(item, "project_name"),
                    current_revision = item.GetProperty("current_revision").GetInt32(),
                    current_model_sha256 = Text(item, "current_model_sha256"),
                    updated_at_utc = Text(item, "updated_at_utc"),
                    project_mode = Text(item, "project_mode")
                });
            }
            catch (Exception ex) when (ex is IOException or JsonException or InvalidOperationException)
            {
                // A corrupt project manifest is omitted from discovery, not silently repaired.
            }
        }
        return new
        {
            workspace = "Next3D_internal_architectural_workspace",
            project_count = projects.Count,
            projects = projects.OrderByDescending(item => JsonSerializer.Serialize(item)).ToArray(),
            native_application_commands_used = false
        };
    }

    private static object BuildSceneIndex(JsonElement model, string projectId, int revision, string hash)
    {
        var buildings = new List<object>();
        int levelCount = 0, spaceCount = 0, furnitureFixtureCount = 0, removedFurnitureFixtureCount = 0, wallCount = 0, openingCount = 0, voidCount = 0, routeCount = 0;
        int componentCount = 0, roofFormCount = 0, facadeComponentCount = 0, floorBuildUpCount = 0, ceilingSystemCount = 0;
        foreach (JsonElement building in model.GetProperty("buildings").EnumerateArray())
        {
            var levels = new List<object>();
            foreach (JsonElement level in building.GetProperty("levels").EnumerateArray())
            {
                levelCount++;
                JsonElement spaces = level.GetProperty("spaces");
                JsonElement walls = level.GetProperty("walls");
                JsonElement openings = level.GetProperty("openings");
                JsonElement voids = level.GetProperty("voids");
                JsonElement routes = level.GetProperty("vertical_routes");
                JsonElement floorBuildUps = OptionalArray(level, "floor_build_ups");
                JsonElement ceilingSystems = OptionalArray(level, "ceiling_systems");
                JsonElement facadeComponents = OptionalArray(level, "facade_components");
                JsonElement componentInstances = OptionalArray(level, "component_instances");
                floorBuildUpCount += floorBuildUps.GetArrayLength();
                ceilingSystemCount += ceilingSystems.GetArrayLength();
                facadeComponentCount += facadeComponents.GetArrayLength();
                componentCount += floorBuildUps.GetArrayLength() + ceilingSystems.GetArrayLength() +
                    facadeComponents.GetArrayLength() + componentInstances.GetArrayLength();
                spaceCount += spaces.GetArrayLength();
                foreach (JsonElement space in spaces.EnumerateArray())
                {
                    if (space.TryGetProperty("furniture_and_fixtures", out JsonElement furniture) &&
                        furniture.ValueKind == JsonValueKind.Array)
                    {
                        foreach (JsonElement component in furniture.EnumerateArray())
                        {
                            if (Text(component, "status") == "removed") removedFurnitureFixtureCount++;
                            else furnitureFixtureCount++;
                        }
                    }
                }
                wallCount += walls.GetArrayLength();
                openingCount += openings.GetArrayLength();
                voidCount += voids.GetArrayLength();
                routeCount += routes.GetArrayLength();

                levels.Add(new
                {
                    level_id = Text(level, "id"),
                    name = Text(level, "name"),
                    elevation_mm = level.GetProperty("elevation_mm").GetDouble(),
                    floor_plate = level.GetProperty("floor_plate").Clone(),
                    spaces = spaces.Clone(),
                    walls = walls.Clone(),
                    openings = openings.Clone(),
                    voids = voids.Clone(),
                    vertical_routes = routes.Clone(),
                    floor_build_ups = floorBuildUps.Clone(),
                    ceiling_systems = ceilingSystems.Clone(),
                    facade_components = facadeComponents.Clone(),
                    component_instances = componentInstances.Clone()
                });
            }
            JsonElement roofForms = OptionalArray(building, "roof_forms");
            JsonElement buildingFacades = OptionalArray(building, "facade_components");
            roofFormCount += roofForms.GetArrayLength();
            facadeComponentCount += buildingFacades.GetArrayLength();
            componentCount += roofForms.GetArrayLength() + buildingFacades.GetArrayLength();
            buildings.Add(new
            {
                building_id = Text(building, "id"),
                name = Text(building, "name"),
                footprint = building.GetProperty("footprint").Clone(),
                grids = building.GetProperty("grids").Clone(),
                roof_forms = roofForms.Clone(),
                facade_components = buildingFacades.Clone(),
                levels
            });
        }

        return new
        {
            schema_version = "nextai.architectural-workspace-scene-index.v1",
            project_id = projectId,
            revision,
            model_sha256 = hash,
            units = "mm",
            coordinate_frames = model.GetProperty("coordinate_frames").Clone(),
            site = model.GetProperty("site").Clone(),
            buildings,
            object_counts = new
            {
                building_count = buildings.Count,
                level_count = levelCount,
                space_count = spaceCount,
                furniture_fixture_count = furnitureFixtureCount,
                removed_furniture_fixture_count = removedFurnitureFixtureCount,
                wall_count = wallCount,
                opening_count = openingCount,
                void_count = voidCount,
                vertical_route_count = routeCount,
                component_instance_count = componentCount,
                roof_form_count = roofFormCount,
                facade_component_count = facadeComponentCount,
                floor_build_up_count = floorBuildUpCount,
                ceiling_system_count = ceilingSystemCount
            },
            views = new[]
            {
                "site_plan",
                "floor_plan_per_level",
                "reflected_ceiling_plan_per_level",
                "roof_plan",
                "front_elevation",
                "rear_elevation",
                "left_elevation",
                "right_elevation",
                "building_sections",
                "3d_model"
            },
            renderer_contract = "The Next3D internal SVG floor-plan renderer consumes the canonical semantic scene model directly. Retrieve a per-level vector review drawing with nextai.get_architectural_workspace_plan_view and read-only schedules for rooms, walls, openings, furniture, levels, circulation, components, grids and usage zones with nextai.get_architectural_workspace_schedules; no external CAD/BIM application is required.",
            rendering_status = "INTERNAL_WPF_PLAN_AND_AXONOMETRIC_PROJECTION_AVAILABLE_SEMANTIC_SCHEDULES_AVAILABLE_ADVANCED_DRAWING_VIEWS_PENDING",
            available_view_types = new[]
            {
                "multi_level_floor_plan_wpf",
                "axonometric_model_projection_wpf",
                "floor_plan_per_level_svg_v1"
            },
            available_schedule_types = new[]
            {
                "level_schedule",
                "room_schedule",
                "wall_schedule",
                "door_window_schedule",
                "furniture_fixture_schedule",
                "vertical_circulation_schedule",
                "floor_ceiling_component_schedule",
                "roof_schedule",
                "facade_schedule",
                "grid_schedule",
                "usage_zone_schedule"
            },
            not_yet_rendered_view_types = new[]
            {
                "orthographic_front_elevation", "orthographic_rear_elevation",
                "orthographic_left_elevation", "orthographic_right_elevation",
                "building_sections", "reflected_ceiling_plan", "roof_plan",
                "dimensioned_construction_sheets",
                "true_solid_model_editing"
            },
            native_application_commands_used = false
        };
    }

    private static JsonElement OptionalArray(JsonElement owner, string property)
    {
        if (owner.ValueKind == JsonValueKind.Object &&
            owner.TryGetProperty(property, out JsonElement value) &&
            value.ValueKind == JsonValueKind.Array)
            return value.Clone();
        return JsonDocument.Parse("[]").RootElement.Clone();
    }

    private static string ProjectDirectory(string projectId) => Path.Combine(WorkspaceRoot, projectId);

    private static string SafeProjectId(string projectId)
    {
        string value = (projectId ?? string.Empty).Trim();
        Require(value.Length is > 0 and <= 80, "project_id must contain 1–80 characters.");
        Require(value.All(character => char.IsLetterOrDigit(character) || character is '_' or '-'),
            "project_id may contain only letters, digits, underscore and hyphen.");
        return value;
    }

    private static JsonDocument? ReadJsonIfPresent(string path) =>
        File.Exists(path) ? JsonDocument.Parse(File.ReadAllText(path, Encoding.UTF8)) : null;

    private static JsonElement AsJsonElement(object value)
    {
        using JsonDocument document = JsonDocument.Parse(JsonSerializer.Serialize(value));
        return document.RootElement.Clone();
    }

    private static void AtomicWrite(string path, string content)
    {
        string directory = Path.GetDirectoryName(path)!;
        Directory.CreateDirectory(directory);
        string temporary = path + "." + Guid.NewGuid().ToString("N") + ".tmp";
        byte[] bytes = new UTF8Encoding(false).GetBytes(content);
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

    private static string Sha256(string content)
    {
        using SHA256 sha = SHA256.Create();
        return Convert.ToHexString(sha.ComputeHash(Encoding.UTF8.GetBytes(content))).ToLowerInvariant();
    }

    private static string Text(JsonElement value, string property) =>
        value.ValueKind == JsonValueKind.Object &&
        value.TryGetProperty(property, out JsonElement item) &&
        item.ValueKind == JsonValueKind.String ? item.GetString() ?? string.Empty : string.Empty;

    private static string? OptionalText(JsonElement value, string property)
    {
        string text = Text(value, property);
        return text.Length == 0 ? null : text;
    }

    private static void Require(bool condition, string message)
    {
        if (!condition) throw new InvalidDataException(message);
    }
}
