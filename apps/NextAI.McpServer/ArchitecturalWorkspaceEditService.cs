using System;
using System.Collections.Concurrent;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using System.Text.Json.Nodes;

namespace NextAI.McpServer;

/// <summary>
/// Revision-bound, preview-first editing for the internal Next3D architectural model.
/// Only explicit, typed operations are accepted. A preview never mutates the saved
/// project; Apply requires the exact preview phrase and the unchanged base revision.
/// </summary>
internal static class ArchitecturalWorkspaceEditService
{
    private sealed record PendingPreview(
        string PreviewId,
        string ProjectId,
        int ExpectedRevision,
        string BaseModelSha256,
        string ProposedModelSha256,
        string ProposedModelJson,
        JsonElement[] ChangeSummary,
        DateTimeOffset ExpiresAtUtc);

    private static readonly ConcurrentDictionary<string, PendingPreview> Pending = new(StringComparer.Ordinal);
    private static readonly TimeSpan PreviewLifetime = TimeSpan.FromMinutes(15);
    private const int MaximumOperations = 50;
    private const int MaximumRequestBytes = 2 * 1024 * 1024;

    public static object Preview(string requestJson)
    {
        if (string.IsNullOrWhiteSpace(requestJson) ||
            Encoding.UTF8.GetByteCount(requestJson) > MaximumRequestBytes)
            throw new InvalidDataException("Architectural edit request is empty or exceeds 2 MiB.");

        using JsonDocument requestDocument = JsonDocument.Parse(requestJson);
        JsonElement request = requestDocument.RootElement;
        Require(Text(request, "schema_version") == "nextai.architectural-workspace-edit-request.v1",
            "Unsupported architectural workspace edit request schema.");
        string projectId = RequiredText(request, "project_id");
        int expectedRevision = RequiredInt(request, "expected_revision");
        string expectedHash = RequiredText(request, "expected_model_sha256");
        JsonElement operations = request.GetProperty("operations");
        Require(operations.ValueKind == JsonValueKind.Array && operations.GetArrayLength() is >= 1 and <= MaximumOperations,
            "An edit preview must contain between 1 and 50 typed operations.");

        object loaded = ArchitecturalWorkspaceProjectStore.GetProject(projectId);
        using JsonDocument loadedDocument = JsonDocument.Parse(JsonSerializer.Serialize(loaded));
        JsonElement loadedRoot = loadedDocument.RootElement;
        int currentRevision = loadedRoot.GetProperty("revision").GetInt32();
        string currentHash = RequiredText(loadedRoot, "model_sha256");
        Require(currentRevision == expectedRevision &&
                string.Equals(currentHash, expectedHash, StringComparison.Ordinal),
            "The requested base revision/hash is not the current Next3D project. Reload the project before proposing edits.");

        JsonObject model = JsonNode.Parse(loadedRoot.GetProperty("model").GetRawText())!.AsObject();
        var changes = new List<JsonElement>();
        var seenOperations = new HashSet<string>(StringComparer.Ordinal);
        int index = 0;
        foreach (JsonElement operation in operations.EnumerateArray())
        {
            ApplyOperation(model, operation, index, changes, seenOperations);
            index++;
        }

        string proposedModelJson = model.ToJsonString(new JsonSerializerOptions { WriteIndented = false });
        object validationObject = ArchitecturalBuildingModelV2Validator.Validate(proposedModelJson);
        using JsonDocument validationDocument = JsonDocument.Parse(JsonSerializer.Serialize(validationObject));
        // The preview response outlives validationDocument. Clone the element
        // before disposing the document so MCP serialization cannot dereference
        // a disposed JsonDocument.
        JsonElement validation = validationDocument.RootElement.Clone();
        Require(Text(validation, "validation_status") == "PASS_GEOMETRY_AND_SEMANTIC_CONTRACT",
            "The proposed edit does not pass Next3D geometry/semantic validation. No edit was saved. Validation: " +
            validation.GetRawText());

        string proposedHash = Sha256(proposedModelJson);
        string previewId = Guid.NewGuid().ToString("N");
        DateTimeOffset expires = DateTimeOffset.UtcNow.Add(PreviewLifetime);
        var pending = new PendingPreview(
            previewId, projectId, expectedRevision, expectedHash, proposedHash,
            proposedModelJson, changes.ToArray(), expires);
        Pending[previewId] = pending;
        PruneExpired();

        return new
        {
            status = "architectural_edit_preview_ready",
            workspace = "Next3D_internal_architectural_workspace",
            project_id = projectId,
            preview_id = previewId,
            expected_revision = expectedRevision,
            base_model_sha256 = expectedHash,
            proposed_model_sha256 = proposedHash,
            expires_at_utc = expires.ToString("O", CultureInfo.InvariantCulture),
            preview_scope = "current_mcp_server_process_only",
            changes = changes,
            proposed_geometry_validation = validation,
            approval_required = true,
            approval_phrase = "APPLY " + previewId,
            apply_tool = "nextai.apply_architectural_workspace_edit",
            canonical_project_mutated = false,
            saved_revision_created = false,
            code_compliance_status = "NOT_ASSESSED",
            accessibility_status = "NOT_ASSESSED",
            fire_life_safety_status = "NOT_ASSESSED",
            professional_approval = "NOT_PROVIDED",
            warnings = new[]
            {
                "This preview validates the model geometry and semantic contract only.",
                "The edit has not been applied or saved.",
                "An edit preview is invalid after its 15-minute lifetime, MCP server restart, or any intervening project revision."
            }
        };
    }

    public static object Apply(string projectId, string previewId, string approvalPhrase)
    {
        Require(!string.IsNullOrWhiteSpace(projectId) && !string.IsNullOrWhiteSpace(previewId),
            "project_id and preview_id are required.");
        if (!Pending.TryGetValue(previewId, out PendingPreview? preview) || preview is null)
            throw new InvalidDataException(
                "This architectural edit preview is unavailable or has expired. Create a new preview.");
        Require(string.Equals(preview.ProjectId, projectId, StringComparison.Ordinal),
            "The preview does not belong to the requested Next3D project.");
        Require(DateTimeOffset.UtcNow <= preview.ExpiresAtUtc,
            "This architectural edit preview has expired. Create a new preview.");
        Require(string.Equals(approvalPhrase, "APPLY " + previewId, StringComparison.Ordinal),
            "The exact approval phrase returned by the preview is required. No project changes were made.");

        object published = ArchitecturalWorkspaceProjectStore.Publish(
            preview.ProposedModelJson, preview.ExpectedRevision, preview.BaseModelSha256);
        Pending.TryRemove(previewId, out _);
        return new
        {
            status = "architectural_edit_applied",
            workspace = "Next3D_internal_architectural_workspace",
            project_id = projectId,
            preview_id = previewId,
            previous_revision = preview.ExpectedRevision,
            new_revision = ReadPublishedRevision(published),
            base_model_sha256 = preview.BaseModelSha256,
            proposed_model_sha256 = preview.ProposedModelSha256,
            edit_receipt = preview.ChangeSummary,
            publication = published,
            revision_guard = "PASS_EXPECTED_REVISION_AND_MODEL_HASH",
            approval_phrase_verified = true,
            saved_in_next3d_workspace = true,
            native_application_commands_used = false,
            export_status = "NOT_REQUESTED",
            code_compliance_status = "NOT_ASSESSED",
            professional_approval = "NOT_PROVIDED"
        };
    }

    private static void ApplyOperation(JsonObject model, JsonElement operation, int index,
        List<JsonElement> changes, HashSet<string> seenOperations)
    {
        string kind = RequiredText(operation, "operation");
        string buildingId = RequiredText(operation, "building_id");
        string levelId = RequiredText(operation, "level_id");
        JsonObject building = FindById(RequiredArray(model, "buildings"), buildingId, $"operation[{index}].building_id");
        JsonObject level = FindById(RequiredArray(building, "levels"), levelId, $"operation[{index}].level_id");
        string objectId;
        string before;
        string after;
        string key;

        switch (kind)
        {
            case "rename_space":
            {
                objectId = RequiredText(operation, "object_id");
                key = $"{buildingId}/{levelId}/space/{objectId}/{kind}";
                EnsureUniqueOperation(seenOperations, key);
                JsonObject space = FindById(RequiredArray(level, "spaces"), objectId, "space");
                before = space["name"]?.GetValue<string>() ?? string.Empty;
                after = RequiredText(operation, "name");
                Require(!string.IsNullOrWhiteSpace(after) && after.Length <= 160,
                    "A space name must contain 1 to 160 non-whitespace characters.");
                space["name"] = after;
                AddChange(changes, index, kind, buildingId, levelId, objectId, "name", before, after);
                return;
            }
            case "replace_space_geometry":
            {
                objectId = RequiredText(operation, "object_id");
                key = $"{buildingId}/{levelId}/space/{objectId}/{kind}";
                EnsureUniqueOperation(seenOperations, key);
                JsonObject space = FindById(RequiredArray(level, "spaces"), objectId, "space");
                JsonNode geometry = operation.GetProperty("geometry").ValueKind == JsonValueKind.Object
                    ? JsonNode.Parse(operation.GetProperty("geometry").GetRawText())!
                    : throw new InvalidDataException("replacement space geometry must be a JSON object.");
                before = Sha256(space["geometry"]?.ToJsonString() ?? string.Empty);
                after = Sha256(geometry.ToJsonString());
                space["geometry"] = geometry;
                AddChange(changes, index, kind, buildingId, levelId, objectId, "geometry_sha256", before, after);
                return;
            }
            case "move_opening":
            {
                objectId = RequiredText(operation, "object_id");
                key = $"{buildingId}/{levelId}/opening/{objectId}/{kind}";
                EnsureUniqueOperation(seenOperations, key);
                JsonObject opening = FindById(RequiredArray(level, "openings"), objectId, "opening");
                double station = RequiredPositiveOrZero(operation, "station_mm");
                before = opening["station_mm"]?.ToJsonString() ?? "null";
                after = station.ToString("R", CultureInfo.InvariantCulture);
                opening["station_mm"] = JsonValue.Create(station);
                AddChange(changes, index, kind, buildingId, levelId, objectId, "station_mm", before, after);
                return;
            }
            case "set_door_swing_clearance_geometry":
            {
                objectId = RequiredText(operation, "object_id");
                key = $"{buildingId}/{levelId}/opening/{objectId}/{kind}";
                EnsureUniqueOperation(seenOperations, key);
                JsonObject opening = FindById(RequiredArray(level, "openings"), objectId, "opening");
                Require(string.Equals(opening["kind"]?.GetValue<string>(), "door", StringComparison.Ordinal),
                    $"Opening '{objectId}' is not a door and cannot receive a door swing envelope.");
                string swingSpaceId = RequiredText(operation, "swing_space_id");
                string geometryStatus = RequiredText(operation, "swing_geometry_status");
                Require(geometryStatus is "confirmed" or "proposed" or "assumed" or "unknown",
                    "swing_geometry_status must be confirmed, proposed, assumed or unknown.");
                JsonNode geometry = operation.GetProperty("swing_clearance_geometry").ValueKind == JsonValueKind.Object
                    ? JsonNode.Parse(operation.GetProperty("swing_clearance_geometry").GetRawText())!
                    : throw new InvalidDataException("swing_clearance_geometry must be a JSON object.");
                before = Sha256(opening["swing_clearance_geometry"]?.ToJsonString() ?? string.Empty);
                after = Sha256(geometry.ToJsonString());
                string priorSpace = opening["swing_space_id"]?.GetValue<string>() ?? "not_set";
                string priorStatus = opening["swing_geometry_status"]?.GetValue<string>() ?? "not_set";
                opening["swing_space_id"] = JsonValue.Create(swingSpaceId);
                opening["swing_clearance_geometry"] = geometry;
                opening["swing_geometry_status"] = JsonValue.Create(geometryStatus);
                AddChange(changes, index, kind, buildingId, levelId, objectId,
                    "swing_clearance_geometry_sha256", before, after);
                AddChange(changes, index, kind, buildingId, levelId, objectId,
                    "swing_space_id", priorSpace, swingSpaceId);
                AddChange(changes, index, kind, buildingId, levelId, objectId,
                    "swing_geometry_status", priorStatus, geometryStatus);
                return;
            }
            case "clear_door_swing_clearance_geometry":
            {
                objectId = RequiredText(operation, "object_id");
                key = $"{buildingId}/{levelId}/opening/{objectId}/{kind}";
                EnsureUniqueOperation(seenOperations, key);
                JsonObject opening = FindById(RequiredArray(level, "openings"), objectId, "opening");
                Require(string.Equals(opening["kind"]?.GetValue<string>(), "door", StringComparison.Ordinal),
                    $"Opening '{objectId}' is not a door and has no door swing envelope to clear.");
                before = Sha256(opening["swing_clearance_geometry"]?.ToJsonString() ?? string.Empty);
                after = "not_set";
                string priorSpace = opening["swing_space_id"]?.GetValue<string>() ?? "not_set";
                string priorStatus = opening["swing_geometry_status"]?.GetValue<string>() ?? "not_set";
                opening.Remove("swing_space_id");
                opening.Remove("swing_clearance_geometry");
                opening.Remove("swing_geometry_status");
                AddChange(changes, index, kind, buildingId, levelId, objectId,
                    "swing_clearance_geometry_sha256", before, after);
                AddChange(changes, index, kind, buildingId, levelId, objectId,
                    "swing_space_id", priorSpace, "not_set");
                AddChange(changes, index, kind, buildingId, levelId, objectId,
                    "swing_geometry_status", priorStatus, "not_set");
                return;
            }
            case "resize_opening":
            {
                objectId = RequiredText(operation, "object_id");
                key = $"{buildingId}/{levelId}/opening/{objectId}/{kind}";
                EnsureUniqueOperation(seenOperations, key);
                JsonObject opening = FindById(RequiredArray(level, "openings"), objectId, "opening");
                double width = RequiredPositive(operation, "width_mm");
                before = opening["width_mm"]?.ToJsonString() ?? "null";
                after = width.ToString("R", CultureInfo.InvariantCulture);
                opening["width_mm"] = JsonValue.Create(width);
                AddChange(changes, index, kind, buildingId, levelId, objectId, "width_mm", before, after);
                if (operation.TryGetProperty("clear_opening_width_mm", out JsonElement clearNode))
                {
                    double clearWidth = ReadPositive(clearNode, "clear_opening_width_mm");
                    string priorClear = opening["clear_opening_width_mm"]?.ToJsonString() ?? "not_set";
                    opening["clear_opening_width_mm"] = JsonValue.Create(clearWidth);
                    AddChange(changes, index, kind, buildingId, levelId, objectId,
                        "clear_opening_width_mm", priorClear, clearWidth.ToString("R", CultureInfo.InvariantCulture));
                }
                return;
            }
            case "set_wall_thickness":
            {
                objectId = RequiredText(operation, "object_id");
                key = $"{buildingId}/{levelId}/wall/{objectId}/{kind}";
                EnsureUniqueOperation(seenOperations, key);
                JsonObject wall = FindById(RequiredArray(level, "walls"), objectId, "wall");
                double thickness = RequiredPositive(operation, "thickness_mm");
                before = wall["thickness_mm"]?.ToJsonString() ?? "null";
                after = thickness.ToString("R", CultureInfo.InvariantCulture);
                wall["thickness_mm"] = JsonValue.Create(thickness);
                AddChange(changes, index, kind, buildingId, levelId, objectId, "thickness_mm", before, after);
                return;
            }
            case "replace_space_component_geometry":
            {
                string spaceId = RequiredText(operation, "space_id");
                objectId = RequiredText(operation, "component_id");
                key = $"{buildingId}/{levelId}/space/{spaceId}/component/{objectId}/{kind}";
                EnsureUniqueOperation(seenOperations, key);
                JsonObject space = FindById(RequiredArray(level, "spaces"), spaceId, "space");
                JsonArray components = RequiredSpaceComponents(space, spaceId);
                JsonObject component = FindById(components, objectId, "space furniture/fixture");
                JsonNode geometry = operation.GetProperty("geometry").ValueKind == JsonValueKind.Object
                    ? JsonNode.Parse(operation.GetProperty("geometry").GetRawText())!
                    : throw new InvalidDataException("replacement space-component geometry must be a JSON object.");
                before = Sha256(component["geometry"]?.ToJsonString() ?? string.Empty);
                after = Sha256(geometry.ToJsonString());
                component["geometry"] = geometry;
                AddChange(changes, index, kind, buildingId, levelId, spaceId + "/" + objectId,
                    "geometry_sha256", before, after);
                return;
            }
            case "add_space_component":
            {
                string spaceId = RequiredText(operation, "space_id");
                JsonElement componentElement = operation.GetProperty("component");
                Require(componentElement.ValueKind == JsonValueKind.Object,
                    "A new room furniture/fixture must be a complete component object.");
                objectId = RequiredText(componentElement, "id");
                key = $"{buildingId}/{levelId}/space/{spaceId}/component/{objectId}/{kind}";
                EnsureUniqueOperation(seenOperations, key);
                JsonObject space = FindById(RequiredArray(level, "spaces"), spaceId, "space");
                JsonArray components = EnsureSpaceComponents(space, spaceId);
                Require(!components.Any(item => item is JsonObject existing &&
                    string.Equals(existing["id"]?.GetValue<string>(), objectId, StringComparison.Ordinal)),
                    $"Room '{spaceId}' already contains furniture/fixture ID '{objectId}'.");
                JsonNode componentNode = JsonNode.Parse(componentElement.GetRawText())!;
                before = "not_present";
                after = Sha256(componentNode.ToJsonString());
                components.Add(componentNode);
                AddChange(changes, index, kind, buildingId, levelId, spaceId + "/" + objectId,
                    "component_json_sha256", before, after);
                return;
            }
            case "set_space_component_vertical_extent":
            {
                string spaceId = RequiredText(operation, "space_id");
                objectId = RequiredText(operation, "component_id");
                key = $"{buildingId}/{levelId}/space/{spaceId}/component/{objectId}/{kind}";
                EnsureUniqueOperation(seenOperations, key);
                JsonObject space = FindById(RequiredArray(level, "spaces"), spaceId, "space");
                JsonObject component = FindById(RequiredSpaceComponents(space, spaceId), objectId, "space furniture/fixture");
                JsonObject parameters = component["parameters"] as JsonObject ?? new JsonObject();
                component["parameters"] = parameters;
                double height = RequiredPositive(operation, "height_mm");
                string heightStatus = RequiredText(operation, "height_status");
                Require(heightStatus is "confirmed" or "proposed" or "assumed" or "unknown",
                    "height_status must be confirmed, proposed, assumed or unknown.");
                before = parameters["height_mm"]?.ToJsonString() ?? "not_set";
                after = height.ToString("R", CultureInfo.InvariantCulture);
                parameters["height_mm"] = JsonValue.Create(height);
                string priorStatus = parameters["height_status"]?.GetValue<string>() ?? "not_set";
                parameters["height_status"] = JsonValue.Create(heightStatus);
                AddChange(changes, index, kind, buildingId, levelId, spaceId + "/" + objectId,
                    "height_mm", before, after);
                AddChange(changes, index, kind, buildingId, levelId, spaceId + "/" + objectId,
                    "height_status", priorStatus, heightStatus);
                if (operation.TryGetProperty("base_elevation_mm", out JsonElement baseElevation))
                {
                    double elevation = FiniteNumber(baseElevation, "base_elevation_mm");
                    string priorElevation = parameters["base_elevation_mm"]?.ToJsonString() ?? "not_set";
                    parameters["base_elevation_mm"] = JsonValue.Create(elevation);
                    AddChange(changes, index, kind, buildingId, levelId, spaceId + "/" + objectId,
                        "base_elevation_mm", priorElevation, elevation.ToString("R", CultureInfo.InvariantCulture));
                }
                return;
            }
            case "remove_space_component":
            {
                string spaceId = RequiredText(operation, "space_id");
                objectId = RequiredText(operation, "component_id");
                key = $"{buildingId}/{levelId}/space/{spaceId}/component/{objectId}/{kind}";
                EnsureUniqueOperation(seenOperations, key);
                JsonObject space = FindById(RequiredArray(level, "spaces"), spaceId, "space");
                JsonObject component = FindById(RequiredSpaceComponents(space, spaceId), objectId, "space furniture/fixture");
                before = component["status"]?.GetValue<string>() ?? "present";
                Require(before != "removed", $"Space component '{objectId}' is already removed.");
                after = "removed";
                component["status"] = after;
                AddChange(changes, index, kind, buildingId, levelId, spaceId + "/" + objectId,
                    "status", before, after);
                return;
            }
            case "move_grid_axis":
            {
                string gridId = RequiredText(operation, "grid_id");
                objectId = RequiredText(operation, "axis_id");
                JsonObject grid = FindById(RequiredArray(building, "grids"), gridId, "grid");
                Require(string.Equals(grid["coordinate_frame_id"]?.GetValue<string>(),
                    level["coordinate_frame_id"]?.GetValue<string>(), StringComparison.Ordinal),
                    "A grid axis can only be edited from a level using the same coordinate frame.");
                key = $"{buildingId}/{gridId}/grid_axis/{objectId}/{kind}";
                EnsureUniqueOperation(seenOperations, key);
                JsonObject axis = FindById(RequiredArray(grid, "axes"), objectId, "grid axis");
                double coordinate = RequiredPositiveOrZero(operation, "coordinate");
                before = axis["coordinate"]?.ToJsonString() ?? "null";
                after = coordinate.ToString("R", CultureInfo.InvariantCulture);
                axis["coordinate"] = JsonValue.Create(coordinate);
                AddChange(changes, index, kind, buildingId, levelId, gridId + "/" + objectId,
                    "coordinate", before, after);
                return;
            }
            default:
                throw new InvalidDataException(
                    $"operation[{index}] uses unsupported edit operation '{kind}'. No free-form JSON patching is allowed.");
        }
    }

    private static void AddChange(List<JsonElement> changes, int index, string operation,
        string buildingId, string levelId, string objectId, string property, string before, string after)
    {
        changes.Add(JsonSerializer.SerializeToElement(new
        {
            operation_index = index,
            operation,
            building_id = buildingId,
            level_id = levelId,
            object_id = objectId,
            property,
            before,
            after
        }));
    }

    private static void EnsureUniqueOperation(HashSet<string> seen, string key)
    {
        Require(seen.Add(key),
            "The same object/property edit was requested more than once in one batch. Build a single unambiguous operation.");
    }

    private static JsonArray RequiredSpaceComponents(JsonObject space, string spaceId)
    {
        return space["furniture_and_fixtures"] as JsonArray ??
            throw new InvalidDataException($"Room '{spaceId}' has no furniture_and_fixtures array to edit.");
    }

    private static JsonArray EnsureSpaceComponents(JsonObject space, string spaceId)
    {
        if (space["furniture_and_fixtures"] is JsonArray existing) return existing;
        if (space["furniture_and_fixtures"] is not null)
            throw new InvalidDataException($"Room '{spaceId}'.furniture_and_fixtures is not an array.");
        var created = new JsonArray();
        space["furniture_and_fixtures"] = created;
        return created;
    }

    private static double FiniteNumber(JsonElement node, string label)
    {
        if (node.ValueKind != JsonValueKind.Number || !node.TryGetDouble(out double value) || !double.IsFinite(value))
            throw new InvalidDataException($"'{label}' must be a finite number.");
        return value;
    }

    private static JsonArray RequiredArray(JsonObject value, string property)
    {
        return value[property] as JsonArray ??
            throw new InvalidDataException($"Required model array '{property}' is missing.");
    }

    private static JsonObject FindById(JsonArray items, string id, string label)
    {
        JsonObject? match = null;
        foreach (JsonNode? node in items)
        {
            if (node is not JsonObject item ||
                !string.Equals(item["id"]?.GetValue<string>(), id, StringComparison.Ordinal))
                continue;
            Require(match is null, $"The {label} ID '{id}' is not unique in its parent collection.");
            match = item;
        }
        return match ?? throw new InvalidDataException($"Unknown {label} ID '{id}'.");
    }

    private static string RequiredText(JsonElement value, string property)
    {
        string result = Text(value, property);
        Require(!string.IsNullOrWhiteSpace(result), $"'{property}' is required.");
        return result;
    }

    private static string Text(JsonElement value, string property)
    {
        return value.ValueKind == JsonValueKind.Object &&
               value.TryGetProperty(property, out JsonElement node) &&
               node.ValueKind == JsonValueKind.String
            ? node.GetString() ?? string.Empty : string.Empty;
    }

    private static int RequiredInt(JsonElement value, string property)
    {
        if (!value.TryGetProperty(property, out JsonElement node) ||
            node.ValueKind != JsonValueKind.Number || !node.TryGetInt32(out int result))
            throw new InvalidDataException($"'{property}' must be a whole number.");
        return result;
    }

    private static double RequiredPositive(JsonElement value, string property)
    {
        if (!value.TryGetProperty(property, out JsonElement node))
            throw new InvalidDataException($"'{property}' must be a finite positive number.");
        return ReadPositive(node, property);
    }

    private static double RequiredPositiveOrZero(JsonElement value, string property)
    {
        if (!value.TryGetProperty(property, out JsonElement node) || node.ValueKind != JsonValueKind.Number)
            throw new InvalidDataException($"'{property}' must be a finite non-negative number.");
        double number = node.GetDouble();
        if (!double.IsFinite(number) || number < 0)
            throw new InvalidDataException($"'{property}' must be a finite non-negative number.");
        return number;
    }

    private static double ReadPositive(JsonElement node, string property)
    {
        Require(node.ValueKind == JsonValueKind.Number, $"'{property}' must be a finite positive number.");
        double number = node.GetDouble();
        Require(double.IsFinite(number) && number > 0, $"'{property}' must be a finite positive number.");
        return number;
    }

    private static string Sha256(string value)
    {
        return Convert.ToHexString(SHA256.HashData(Encoding.UTF8.GetBytes(value))).ToLowerInvariant();
    }

    private static int ReadPublishedRevision(object published)
    {
        using JsonDocument document = JsonDocument.Parse(JsonSerializer.Serialize(published));
        return document.RootElement.GetProperty("revision").GetInt32();
    }

    private static void PruneExpired()
    {
        DateTimeOffset now = DateTimeOffset.UtcNow;
        foreach (KeyValuePair<string, PendingPreview> item in Pending)
            if (item.Value.ExpiresAtUtc < now)
                Pending.TryRemove(item.Key, out _);
    }

    private static void Require(bool condition, string message)
    {
        if (!condition) throw new InvalidDataException(message);
    }
}
