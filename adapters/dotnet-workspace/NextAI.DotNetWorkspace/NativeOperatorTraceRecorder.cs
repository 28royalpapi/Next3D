using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;

namespace NextAI.DotNetWorkspace;

/// <summary>
/// Optional, local-only capture of successful native operator transactions.
/// Capture is disabled unless the user explicitly opts in for one approved task
/// in the in-app consent control, or sets NEXTAI_ENABLE_NATIVE_TRACE_CAPTURE=1.
/// No files are uploaded by this class.
/// </summary>
public static class NativeOperatorTraceRecorder
{
    private const string EnableVariable = "NEXTAI_ENABLE_NATIVE_TRACE_CAPTURE";
    private const string RootFolder = "operator-traces";
    private static readonly object CapturePermissionGate = new();
    private static string? _nextApprovedOperationHost;

    private static bool EnvironmentCaptureEnabled =>
        string.Equals(Environment.GetEnvironmentVariable(EnableVariable), "1", StringComparison.OrdinalIgnoreCase) ||
        string.Equals(Environment.GetEnvironmentVariable(EnableVariable), "true", StringComparison.OrdinalIgnoreCase);

    public static bool IsCaptureEnabled
    {
        get
        {
            if (EnvironmentCaptureEnabled) return true;
            lock (CapturePermissionGate) return _nextApprovedOperationHost is not null;
        }
    }

    /// <summary>
    /// Arms exactly one native execution from the explicit in-application
    /// consent control, scoped to the host whose plan was approved.
    /// </summary>
    public static void ArmForNextApprovedExecution(string hostId)
    {
        string host = (hostId ?? string.Empty).Trim().ToLowerInvariant();
        if (host is not ("autocad" or "revit" or "freecad" or "bimcraft"))
            throw new ArgumentException("Unsupported native operator trace host.", nameof(hostId));
        lock (CapturePermissionGate) _nextApprovedOperationHost = host;
    }

    /// <summary>Discard an unused one-shot consent after a failed/unobserved operation.</summary>
    public static void DiscardPendingOneShotCapture(string hostId)
    {
        string host = (hostId ?? string.Empty).Trim().ToLowerInvariant();
        lock (CapturePermissionGate)
            if (string.Equals(_nextApprovedOperationHost, host, StringComparison.Ordinal))
                _nextApprovedOperationHost = null;
    }

    private static bool ConsumeCapturePermission(string hostId)
    {
        if (EnvironmentCaptureEnabled) return true;
        string host = (hostId ?? string.Empty).Trim().ToLowerInvariant();
        lock (CapturePermissionGate)
        {
            if (!string.Equals(_nextApprovedOperationHost, host, StringComparison.Ordinal))
                return false;
            _nextApprovedOperationHost = null;
            return true;
        }
    }

    public static string PendingRoot
    {
        get
        {
            string local = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
            if (string.IsNullOrWhiteSpace(local))
                local = Path.Combine(
                    Environment.GetFolderPath(Environment.SpecialFolder.UserProfile),
                    "AppData", "Local");
            return Path.Combine(local, "NextAI", RootFolder, "pending");
        }
    }

    public static string LifecycleRoot
    {
        get
        {
            string local = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
            if (string.IsNullOrWhiteSpace(local))
                local = Path.Combine(
                    Environment.GetFolderPath(Environment.SpecialFolder.UserProfile),
                    "AppData", "Local");
            return Path.Combine(local, "NextAI", RootFolder, "lifecycle", "closed");
        }
    }

    /// <summary>
    /// Records a native host's explicit document-close/destruction event.
    /// Python adapters use the same JSON format and SHA-256 identity rules.
    /// </summary>
    public static bool RecordNativeDocumentClosed(
        string hostId,
        string applicationVersion,
        string documentId,
        string nativeFilePath,
        string closeEvent)
    {
        if (string.IsNullOrWhiteSpace(applicationVersion) ||
            string.IsNullOrWhiteSpace(documentId) ||
            string.IsNullOrWhiteSpace(nativeFilePath) ||
            string.IsNullOrWhiteSpace(closeEvent) ||
            !File.Exists(nativeFilePath))
            return false;
        try
        {
            string host = HostHandoffStore.ValidateHost(hostId);
            if (host is not ("autocad" or "revit" or "freecad" or "bimcraft"))
                return false;
            string version = CanonicalReleaseVersion(host, applicationVersion);
            string projectHash = Sha256(host + "|" + documentId);
            string filePathHash = NativeFilePathHash(nativeFilePath);
            string markerPath = Path.Combine(LifecycleRoot, host, projectHash + ".json");
            WriteJson(markerPath, new Dictionary<string, object?>
            {
                ["schema_version"] = "nextai-native-document-close-marker.v1",
                ["host_id"] = host,
                ["application_version"] = version,
                ["project_id_hash"] = projectHash,
                ["native_file_path_sha256"] = filePathHash,
                ["close_confirmed"] = true,
                ["close_event"] = closeEvent,
                ["source_type"] = "native_host_close_event",
                ["synthetic"] = false,
                ["closed_at_utc"] = DateTimeOffset.UtcNow.ToString("O", CultureInfo.InvariantCulture)
            });
            return true;
        }
        catch
        {
            // Optional lifecycle evidence must never interrupt the native host.
            return false;
        }
    }

    private static string NativeFilePathHash(string nativeFilePath) =>
        Sha256(Path.GetFullPath(nativeFilePath).ToUpperInvariant());

    private static bool HasMatchingNativeCloseMarker(
        string host,
        string expectedVersion,
        string projectHash,
        string nativeFilePath,
        DateTimeOffset reopenedObservedAt)
    {
        try
        {
            string markerPath = Path.Combine(LifecycleRoot, host, projectHash + ".json");
            if (!File.Exists(markerPath)) return false;
            using JsonDocument marker = JsonDocument.Parse(File.ReadAllText(markerPath, Encoding.UTF8));
            JsonElement root = marker.RootElement;
            DateTimeOffset closedAt = DateTimeOffset.Parse(
                root.GetProperty("closed_at_utc").GetString() ?? "",
                CultureInfo.InvariantCulture);
            return reopenedObservedAt > closedAt &&
                root.GetProperty("schema_version").GetString() == "nextai-native-document-close-marker.v1" &&
                root.GetProperty("host_id").GetString() == host &&
                root.GetProperty("application_version").GetString() == expectedVersion &&
                root.GetProperty("project_id_hash").GetString() == projectHash &&
                root.GetProperty("native_file_path_sha256").GetString() == NativeFilePathHash(nativeFilePath) &&
                root.GetProperty("close_confirmed").ValueKind == JsonValueKind.True &&
                root.GetProperty("source_type").GetString() == "native_host_close_event" &&
                root.GetProperty("synthetic").ValueKind == JsonValueKind.False;
        }
        catch
        {
            return false;
        }
    }

    private static bool TryReadObservationTime(JsonElement workspace, out DateTimeOffset observedAt)
    {
        observedAt = DateTimeOffset.MinValue;
        if (!workspace.TryGetProperty("last_observed_at", out JsonElement value) ||
            value.ValueKind != JsonValueKind.Number ||
            !value.TryGetDouble(out double unixSeconds) ||
            double.IsNaN(unixSeconds) || double.IsInfinity(unixSeconds) || unixSeconds <= 0)
            return false;
        try
        {
            observedAt = DateTimeOffset.FromUnixTimeMilliseconds(
                checked((long)Math.Round(unixSeconds * 1000.0)));
            return true;
        }
        catch (ArgumentOutOfRangeException) { return false; }
        catch (OverflowException) { return false; }
    }

    private static void DeleteNativeCloseMarker(string host, string projectHash)
    {
        try
        {
            string markerPath = Path.Combine(LifecycleRoot, host, projectHash + ".json");
            if (File.Exists(markerPath)) File.Delete(markerPath);
        }
        catch { }
    }

    public static string? TryRecordSuccessfulExecution(
        string hostId,
        string applicationVersion,
        string documentId,
        string approvedPlanJson,
        string beforeWorkspaceJson,
        object nativeExecutionReceipt,
        string afterWorkspaceJson)
    {
        if (!ConsumeCapturePermission(hostId)) return null;

        try
        {
            string host = HostHandoffStore.ValidateHost(hostId);
            if (host is not ("autocad" or "revit" or "freecad" or "bimcraft")) return null;
            if (string.IsNullOrWhiteSpace(applicationVersion) ||
                string.IsNullOrWhiteSpace(documentId) ||
                string.IsNullOrWhiteSpace(approvedPlanJson) ||
                string.IsNullOrWhiteSpace(beforeWorkspaceJson) ||
                string.IsNullOrWhiteSpace(afterWorkspaceJson) ||
                nativeExecutionReceipt is null)
                return null;

            using JsonDocument plan = JsonDocument.Parse(approvedPlanJson);
            using JsonDocument before = JsonDocument.Parse(beforeWorkspaceJson);
            using JsonDocument after = JsonDocument.Parse(afterWorkspaceJson);
            using JsonDocument result = JsonDocument.Parse(JsonSerializer.Serialize(nativeExecutionReceipt));
            JsonElement planRoot = plan.RootElement;
            JsonElement beforeRoot = before.RootElement;
            JsonElement afterRoot = after.RootElement;
            JsonElement resultRoot = result.RootElement;

            string expectedHostVersion = CanonicalReleaseVersion(host, applicationVersion);
            if (planRoot.GetProperty("host_id").GetString() != host ||
                beforeRoot.GetProperty("host_id").GetString() != host ||
                afterRoot.GetProperty("host_id").GetString() != host ||
                resultRoot.GetProperty("status").GetString() != "executed" ||
                resultRoot.GetProperty("transaction").GetString() != "committed")
                return null;

            string planDocumentId = planRoot.GetProperty("document_id").GetString() ?? "";
            string beforeDocumentId = beforeRoot.GetProperty("document").GetProperty("id").GetString() ?? "";
            string afterDocumentId = afterRoot.GetProperty("document").GetProperty("id").GetString() ?? "";
            if (!string.Equals(planDocumentId, documentId, StringComparison.Ordinal) ||
                !string.Equals(beforeDocumentId, documentId, StringComparison.Ordinal) ||
                !string.Equals(afterDocumentId, documentId, StringComparison.Ordinal))
                return null;

            string rawBeforeVersion = beforeRoot.GetProperty("application_version").GetString() ?? "";
            string rawAfterVersion = afterRoot.GetProperty("application_version").GetString() ?? "";
            string rawPlanVersion = planRoot.GetProperty("application_version").GetString() ?? "";
            if (!string.Equals(rawBeforeVersion, applicationVersion, StringComparison.Ordinal) ||
                !string.Equals(rawAfterVersion, applicationVersion, StringComparison.Ordinal) ||
                !string.Equals(rawPlanVersion, applicationVersion, StringComparison.Ordinal))
                return null;

            JsonElement actions = planRoot.GetProperty("actions");
            if (actions.ValueKind != JsonValueKind.Array || actions.GetArrayLength() < 1)
                return null;

            string recordId = host + "-native-" + DateTimeOffset.UtcNow.ToString("yyyyMMddTHHmmssfff", CultureInfo.InvariantCulture)
                + "-" + Guid.NewGuid().ToString("N");
            string projectIdentity = beforeRoot.GetProperty("document").TryGetProperty("persistent_id", out JsonElement persistentId)
                ? persistentId.GetString() ?? documentId : documentId;
            string projectHash = Sha256(host + "|" + projectIdentity);
            string recordDirectory = Path.Combine(PendingRoot, host, recordId);
            string assetsDirectory = Path.Combine(recordDirectory, "assets");
            Directory.CreateDirectory(assetsDirectory);

            var imagePaths = new List<string>();
            var beforeSanitized = SanitizeWorkspace(beforeRoot, assetsDirectory, recordId, "before", imagePaths);
            var afterSanitized = SanitizeWorkspace(afterRoot, assetsDirectory, recordId, "after", imagePaths);
            string beforeJson = JsonSerializer.Serialize(beforeSanitized);
            string afterJson = JsonSerializer.Serialize(afterSanitized);
            string beforeHash = Sha256(beforeJson);
            string afterHash = Sha256(afterJson);
            string resultJson = resultRoot.GetRawText();
            string resultHash = Sha256(resultJson);

            var toolSchemas = new List<Dictionary<string, object?>>();
            var planActions = new List<Dictionary<string, object?>>();
            Dictionary<string, JsonElement> liveSchemasByTool = new(StringComparer.Ordinal);
            if (host is "freecad" or "bimcraft")
            {
                if (!resultRoot.TryGetProperty("live_tool_schemas", out JsonElement liveSchemas) ||
                    liveSchemas.ValueKind != JsonValueKind.Array ||
                    liveSchemas.GetArrayLength() != actions.GetArrayLength())
                    return null;
                foreach (JsonElement liveSchema in liveSchemas.EnumerateArray())
                {
                    if (liveSchema.ValueKind != JsonValueKind.Object ||
                        !liveSchema.TryGetProperty("tool_name", out JsonElement liveToolName) ||
                        liveToolName.ValueKind != JsonValueKind.String ||
                        !liveSchema.TryGetProperty("schema_source", out JsonElement source) ||
                        source.GetString() != "live_host" ||
                        !liveSchema.TryGetProperty("schema_version", out JsonElement version) ||
                        version.ValueKind != JsonValueKind.String ||
                        string.IsNullOrWhiteSpace(version.GetString()) ||
                        !liveSchema.TryGetProperty("schema", out JsonElement schema) ||
                        schema.ValueKind != JsonValueKind.Object)
                        return null;
                    string toolNameKey = liveToolName.GetString()!;
                    if (liveSchemasByTool.ContainsKey(toolNameKey))
                        return null;
                    liveSchemasByTool.Add(toolNameKey, liveSchema.Clone());
                }
            }

            foreach (JsonElement action in actions.EnumerateArray())
            {
                string toolName = action.GetProperty("tool").GetString() ?? "";
                string purpose = action.TryGetProperty("purpose", out JsonElement purposeNode)
                    ? purposeNode.GetString() ?? "" : "";
                JsonElement arguments = action.GetProperty("arguments");
                if (arguments.ValueKind != JsonValueKind.Object) return null;

                if (host is "freecad" or "bimcraft")
                {
                    if (!liveSchemasByTool.TryGetValue(toolName, out JsonElement liveSchema))
                        return null;
                    JsonElement exactSchema = liveSchema.GetProperty("schema");
                    string exactSchemaJson = exactSchema.GetRawText();
                    toolSchemas.Add(new Dictionary<string, object?>
                    {
                        ["tool_name"] = toolName,
                        ["schema_version"] = liveSchema.GetProperty("schema_version").GetString(),
                        ["application"] = host,
                        ["application_version"] = expectedHostVersion,
                        ["schema_source"] = "live_host",
                        ["validation_source"] = "The exact tool/command schema was read from the running application before the approved operation.",
                        ["schema"] = exactSchema.Clone(),
                        ["tool_schema_sha256"] = Sha256(exactSchemaJson)
                    });
                }
                else
                {
                    var properties = new List<Dictionary<string, string>>();
                    foreach (JsonProperty property in arguments.EnumerateObject())
                        properties.Add(new Dictionary<string, string>
                        {
                            ["name"] = property.Name,
                            ["type"] = JsonKindName(property.Value.ValueKind)
                        });

                    var schema = new Dictionary<string, object?>
                    {
                        ["tool_name"] = toolName,
                        ["schema_version"] = "nextai-native-operator-plan/1.0",
                        ["application"] = host,
                        ["application_version"] = expectedHostVersion,
                        ["schema_source"] = "installed_native_adapter",
                        ["validation_source"] = "Installed NextAI typed native action contract; exact host-specific operation and argument shape passed validation before the native transaction.",
                        ["additional_properties_allowed"] = false,
                        ["properties"] = properties
                    };
                    string schemaJson = JsonSerializer.Serialize(schema);
                    toolSchemas.Add(new Dictionary<string, object?>(schema)
                    {
                        ["tool_schema_sha256"] = Sha256(schemaJson)
                    });
                }
                planActions.Add(new Dictionary<string, object?>
                {
                    ["tool"] = toolName,
                    ["purpose"] = purpose,
                    ["arguments_json"] = arguments.GetRawText()
                });
            }

            var cleanPlan = new Dictionary<string, object?>
            {
                ["schema_version"] = "nextai-native-operator-plan/1.0",
                ["host_id"] = host,
                ["application_version"] = expectedHostVersion,
                ["document_id_hash"] = projectHash,
                ["goal"] = planRoot.GetProperty("goal").GetString() ?? "",
                ["actions"] = planActions
            };
            var trace = new Dictionary<string, object?>
            {
                ["schema_version"] = "nextai-native-execution-trace.v1",
                ["record_id"] = recordId,
                ["source_type"] = "native_host_capture",
                ["evidence_level"] = "L2_native_execution_trace",
                ["synthetic"] = false,
                ["application"] = host,
                ["application_version"] = expectedHostVersion,
                ["runtime_application_version"] = applicationVersion,
                ["project_id_hash"] = projectHash,
                ["split"] = "train",
                ["workspace_before"] = beforeSanitized,
                ["workspace_before_sha256"] = beforeHash,
                ["approved_operator_plan"] = cleanPlan,
                ["tool_schemas"] = toolSchemas,
                ["native_execution_result"] = resultRoot.Clone(),
                ["tool_result_sha256"] = resultHash,
                ["workspace_after"] = afterSanitized,
                ["workspace_after_sha256"] = afterHash,
                ["captured_at_utc"] = DateTimeOffset.UtcNow.ToString("O", CultureInfo.InvariantCulture),
                ["viewport_assets"] = imagePaths
            };

            string tracePath = Path.Combine(recordDirectory, "trace.json");
            WriteJson(tracePath, trace);
            string traceHash = Sha256File(tracePath);

            string request = planRoot.GetProperty("goal").GetString() ?? "Perform the approved native engineering operation.";
            var userContext = new Dictionary<string, object?>
            {
                ["application"] = host,
                ["application_version"] = expectedHostVersion,
                ["request"] = request,
                ["workspace"] = beforeSanitized,
                ["available_tools"] = toolSchemas,
                ["instruction"] = "Use only the supplied host-native tools and their supplied schema. Plan the smallest valid operation sequence."
            };
            var planResponse = new Dictionary<string, object?>
            {
                ["message"] = "I inspected the live project and prepared the approved native operation.",
                ["brief_updates"] = new Dictionary<string, object?>
                {
                    ["active_host"] = host,
                    ["operator_state"] = "native_plan_approved"
                },
                ["floor_plan"] = null,
                ["building_spec"] = null,
                ["operator_plan"] = new Dictionary<string, object?>
                {
                    ["goal"] = request,
                    ["actions"] = planActions
                }
            };
            var resultContext = new Dictionary<string, object?>
            {
                ["event"] = "native_host_execution_result",
                ["native_result"] = resultRoot.Clone(),
                ["workspace_after"] = afterSanitized,
                ["before_workspace_sha256"] = beforeHash,
                ["after_workspace_sha256"] = afterHash,
                ["instruction"] = "Inspect the actual native result and updated workspace. Report what succeeded, what failed, and what still needs checking. Do not assume unverified success."
            };
            var finalResponse = new Dictionary<string, object?>
            {
                ["message"] = "The native operation completed. The updated project state is available for inspection; save/reopen verification has not yet been performed.",
                ["brief_updates"] = new Dictionary<string, object?>
                {
                    ["active_host"] = host,
                    ["operator_state"] = "executed_pending_save_reopen"
                },
                ["floor_plan"] = null,
                ["building_spec"] = null,
                ["operator_plan"] = null
            };
            var trainingRecord = new Dictionary<string, object?>
            {
                ["record_id"] = recordId,
                ["split"] = "train",
                ["application"] = host,
                ["application_version"] = expectedHostVersion,
                ["domain"] = "cad_native_operation",
                ["curriculum_stage"] = "operator_methods",
                ["scenario_mode"] = "observe_plan_execute_inspect",
                ["evidence_level"] = "L2_native_execution_trace",
                ["source_type"] = "native_host_capture",
                ["synthetic"] = false,
                ["source_group_sha256"] = projectHash,
                ["split_group"] = projectHash,
                ["images"] = imagePaths,
                ["messages"] = new object[]
                {
                    new { role = "system", content = "You are NextAI, a native CAD/BIM engineering operator. Inspect the supplied host workspace, reason from observed state, and use only the exact typed native tools supplied. Do not invent IDs, geometry, dimensions or commands." },
                    new { role = "user", content = JsonSerializer.Serialize(userContext) },
                    new { role = "assistant", content = JsonSerializer.Serialize(planResponse) },
                    new { role = "user", content = JsonSerializer.Serialize(resultContext) },
                    new { role = "assistant", content = JsonSerializer.Serialize(finalResponse) }
                },
                ["operator_training_evidence"] = new Dictionary<string, object?>
                {
                    ["host_id"] = host,
                    ["workspace_observation"] = true,
                    ["tool_use_episode"] = true,
                    ["native_execution_trace"] = true,
                    ["save_reopen_receipt"] = false,
                    ["trace_artifact_sha256"] = traceHash
                }
            };
            WriteJson(Path.Combine(recordDirectory, "training_record.json"), trainingRecord);

            var evidence = new Dictionary<string, object?>
            {
                ["schema_version"] = "nextai-native-operator-evidence.v1",
                ["record_id"] = recordId,
                ["application"] = host,
                ["application_version"] = expectedHostVersion,
                ["project_id_hash"] = projectHash,
                ["split"] = "train",
                ["source_type"] = "native_host_capture",
                ["synthetic"] = false,
                ["artifact_path"] = "trace.json",
                ["artifact_sha256"] = traceHash,
                ["workspace_observation"] = new Dictionary<string, object?>
                {
                    ["evidence_id"] = recordId + "-workspace",
                    ["workspace_state_sha256"] = beforeHash,
                    ["live_observation"] = true,
                    ["viewport_or_native_state_captured"] = true
                },
                ["tool_use_episode"] = new Dictionary<string, object?>
                {
                    ["evidence_id"] = recordId + "-tool-use",
                    ["tool_schema_sha256"] = Sha256(JsonSerializer.Serialize(toolSchemas)),
                    ["arguments_sha256"] = Sha256(JsonSerializer.Serialize(planActions)),
                    ["tool_result_sha256"] = resultHash,
                    ["schema_source"] = host is "autocad" or "revit" ? "installed_native_adapter" : "live_host",
                    ["schema_validation_pass"] = true,
                    ["tool_name"] = string.Join(",", toolSchemas.Select(item => Convert.ToString(item["tool_name"]) ?? ""))
                },
                ["native_execution_trace"] = new Dictionary<string, object?>
                {
                    ["evidence_id"] = recordId + "-execution",
                    ["before_state_sha256"] = beforeHash,
                    ["after_state_sha256"] = afterHash,
                    ["tool_result_sha256"] = resultHash,
                    ["native_execution_confirmed"] = true,
                    ["execution_status"] = "succeeded"
                },
                ["save_reopen_receipt"] = null
            };
            WriteJson(Path.Combine(recordDirectory, "evidence.json"), evidence);
            return recordId;
        }
        catch
        {
            // Training capture is auxiliary and must never interrupt native CAD/BIM use.
            return null;
        }
    }

    public static bool TryRecordSaveReopen(
        string hostId,
        string traceId,
        string savedNativeFilePath,
        string reopenedWorkspaceJson)
    {
        // A matching trace directory can only exist after the same episode was
        // explicitly opted into. Save/close/reopen is the continuation of that
        // user-approved evidence episode; it does not need a second consent.
        if (string.IsNullOrWhiteSpace(savedNativeFilePath) ||
            string.IsNullOrWhiteSpace(reopenedWorkspaceJson))
            return false;
        try
        {
            string host = HostHandoffStore.ValidateHost(hostId);
            string recordDirectory = Path.Combine(PendingRoot, host, traceId);
            string evidencePath = Path.Combine(recordDirectory, "evidence.json");
            string tracePath = Path.Combine(recordDirectory, "trace.json");
            if (!File.Exists(evidencePath) || !File.Exists(tracePath) || !File.Exists(savedNativeFilePath))
                return false;

            using JsonDocument evidence = JsonDocument.Parse(File.ReadAllText(evidencePath, Encoding.UTF8));
            using JsonDocument trace = JsonDocument.Parse(File.ReadAllText(tracePath, Encoding.UTF8));
            using JsonDocument reopened = JsonDocument.Parse(reopenedWorkspaceJson);
            string expectedProjectHash = evidence.RootElement.GetProperty("project_id_hash").GetString() ?? "";
            string expectedHostVersion = evidence.RootElement.GetProperty("application_version").GetString() ?? "";
            JsonElement reopenedRoot = reopened.RootElement;
            if (!TryReadObservationTime(reopenedRoot, out DateTimeOffset reopenedObservedAt) ||
                !HasMatchingNativeCloseMarker(
                    host, expectedHostVersion, expectedProjectHash, savedNativeFilePath, reopenedObservedAt))
                return false;
            JsonElement reopenedDocument = reopenedRoot.GetProperty("document");
            string reopenedDocId = reopenedDocument.TryGetProperty("persistent_id", out JsonElement reopenedPersistentId)
                ? reopenedPersistentId.GetString() ?? ""
                : reopenedDocument.GetProperty("id").GetString() ?? "";
            string reopenedVersion = CanonicalReleaseVersion(host,
                reopenedRoot.GetProperty("application_version").GetString() ?? "");
            string reopenedProjectHash = Sha256(host + "|" + reopenedDocId);
            if (!string.Equals(expectedProjectHash, reopenedProjectHash, StringComparison.Ordinal) ||
                !string.Equals(expectedHostVersion, reopenedVersion, StringComparison.Ordinal) ||
                !reopenedRoot.TryGetProperty("observation_is_live", out JsonElement reopenedLive) ||
                reopenedLive.ValueKind != JsonValueKind.True)
                return false;

            // A project identity alone does not prove persistence. Re-opened native
            // model contents must match the model captured immediately after execution.
            if (!trace.RootElement.TryGetProperty("workspace_after", out JsonElement workspaceAfter))
                return false;
            string postExecutionModelHash = ModelContentHash(workspaceAfter);
            string reopenedModelHash = ModelContentHash(reopenedRoot);
            if (!string.Equals(postExecutionModelHash, reopenedModelHash, StringComparison.Ordinal))
                return false;

            string nativeFileHash = Sha256File(savedNativeFilePath);
            string reopenedStateHash = Sha256(JsonSerializer.Serialize(
                SanitizeWorkspace(reopenedRoot, null, traceId, "reopened", new List<string>())));
            string receiptPath = Path.Combine(recordDirectory, "save-reopen.json");
            WriteJson(receiptPath, new Dictionary<string, object?>
            {
                ["schema_version"] = "nextai-native-save-reopen-receipt.v1",
                ["record_id"] = traceId,
                ["application"] = host,
                ["application_version"] = expectedHostVersion,
                ["project_id_hash"] = expectedProjectHash,
                ["split"] = "train",
                ["source_type"] = "native_host_capture",
                ["synthetic"] = false,
                ["saved_native_file_sha256"] = nativeFileHash,
                ["reopened_state_sha256"] = reopenedStateHash,
                ["reopened_observed_at_utc"] = reopenedObservedAt.ToString("O", CultureInfo.InvariantCulture),
                ["post_execution_model_sha256"] = postExecutionModelHash,
                ["reopened_model_sha256"] = reopenedModelHash,
                ["model_content_unchanged"] = true,
                ["save_confirmed"] = true,
                ["close_confirmed"] = true,
                ["reopen_confirmed"] = true,
                ["state_revalidated"] = true,
                ["saved_at_utc"] = DateTimeOffset.UtcNow.ToString("O", CultureInfo.InvariantCulture)
            });

            using JsonDocument currentEvidence = JsonDocument.Parse(File.ReadAllText(evidencePath, Encoding.UTF8));
            var updated = JsonSerializer.Deserialize<Dictionary<string, JsonElement>>(currentEvidence.RootElement.GetRawText())
                ?? new Dictionary<string, JsonElement>();
            updated["save_reopen_receipt"] = JsonDocument.Parse(JsonSerializer.Serialize(new Dictionary<string, object?>
            {
                ["evidence_id"] = traceId + "-save-reopen",
                ["saved_file_sha256"] = nativeFileHash,
                ["reopened_state_sha256"] = reopenedStateHash,
                ["reopened_observed_at_utc"] = reopenedObservedAt.ToString("O", CultureInfo.InvariantCulture),
                ["post_execution_model_sha256"] = postExecutionModelHash,
                ["reopened_model_sha256"] = reopenedModelHash,
                ["model_content_unchanged"] = true,
                ["save_confirmed"] = true,
                ["close_confirmed"] = true,
                ["reopen_confirmed"] = true,
                ["state_revalidated"] = true
            })).RootElement.Clone();
            WriteJson(evidencePath, updated);
            return true;
        }
        catch
        {
            return false;
        }
    }

    public static int TryRecordPendingSaveReopen(
        string hostId,
        string savedNativeFilePath,
        string reopenedWorkspaceJson)
    {
        if (string.IsNullOrWhiteSpace(savedNativeFilePath) ||
            string.IsNullOrWhiteSpace(reopenedWorkspaceJson) ||
            !File.Exists(savedNativeFilePath))
            return 0;
        try
        {
            string host = HostHandoffStore.ValidateHost(hostId);
            if (host is not ("autocad" or "revit" or "freecad" or "bimcraft")) return 0;
            string hostRoot = Path.Combine(PendingRoot, host);
            if (!Directory.Exists(hostRoot)) return 0;
            int completed = 0;
            string? projectId = null;
            string? applicationVersion = null;
            using (JsonDocument reopened = JsonDocument.Parse(reopenedWorkspaceJson))
            {
                JsonElement root = reopened.RootElement;
                JsonElement document = root.GetProperty("document");
                projectId = document.TryGetProperty("persistent_id", out JsonElement persistentId)
                    ? persistentId.GetString() : document.GetProperty("id").GetString();
                applicationVersion = root.GetProperty("application_version").GetString();
            }
            if (string.IsNullOrWhiteSpace(projectId) || string.IsNullOrWhiteSpace(applicationVersion))
                return 0;
            string projectHash = Sha256(host + "|" + projectId);
            using (JsonDocument reopened = JsonDocument.Parse(reopenedWorkspaceJson))
            {
                if (!TryReadObservationTime(reopened.RootElement, out DateTimeOffset reopenedObservedAt) ||
                    !HasMatchingNativeCloseMarker(
                        host, CanonicalReleaseVersion(host, applicationVersion), projectHash,
                        savedNativeFilePath, reopenedObservedAt))
                    return 0;
            }

            foreach (string recordDirectory in Directory.EnumerateDirectories(hostRoot))
            {
                string recordId = Path.GetFileName(recordDirectory);
                if (string.IsNullOrWhiteSpace(recordId) ||
                    File.Exists(Path.Combine(recordDirectory, "save-reopen.json")))
                    continue;
                if (TryRecordSaveReopen(host, recordId, savedNativeFilePath, reopenedWorkspaceJson))
                    completed++;
            }
            if (completed > 0) DeleteNativeCloseMarker(host, projectHash);
            return completed;
        }
        catch
        {
            // Optional evidence must not interrupt document-open or UI events.
            return 0;
        }
    }

    public static int TryRecordPendingSaveReopen(string hostId, string reopenedWorkspaceJson)
    {
        if (string.IsNullOrWhiteSpace(reopenedWorkspaceJson)) return 0;
        try
        {
            using JsonDocument reopened = JsonDocument.Parse(reopenedWorkspaceJson);
            string path = reopened.RootElement.GetProperty("document").GetProperty("path").GetString() ?? "";
            return TryRecordPendingSaveReopen(hostId, path, reopenedWorkspaceJson);
        }
        catch
        {
            return 0;
        }
    }

    private static string ModelContentHash(JsonElement workspace)
    {
        var model = new Dictionary<string, JsonElement>();
        foreach (string key in new[] { "units", "coordinate_system", "objects", "native_catalogue" })
            if (workspace.TryGetProperty(key, out JsonElement value))
                model[key] = value.Clone();
        return Sha256(JsonSerializer.Serialize(model));
    }

    private static Dictionary<string, object?> SanitizeWorkspace(
        JsonElement root,
        string? assetsDirectory,
        string recordId,
        string stage,
        List<string> imagePaths)
    {
        JsonElement document = root.GetProperty("document");
        string rawDocumentId = document.GetProperty("id").GetString() ?? "";
        var clean = new Dictionary<string, object?>
        {
            ["host_id"] = root.GetProperty("host_id").GetString(),
            ["application_name"] = root.TryGetProperty("application_name", out JsonElement app) ? app.GetString() : null,
            ["application_version"] = root.GetProperty("application_version").GetString(),
            ["document"] = new Dictionary<string, object?>
            {
                ["id_hash"] = Sha256(rawDocumentId),
                ["persistent_id_hash"] = document.TryGetProperty("persistent_id", out JsonElement persistentDocumentId)
                    ? Sha256(persistentDocumentId.GetString() ?? "") : Sha256(rawDocumentId),
                ["name"] = "training-project",
                ["dirty"] = document.TryGetProperty("dirty", out JsonElement dirty)
                    ? dirty.Clone() : (object?)null
            },
            ["units"] = root.TryGetProperty("units", out JsonElement units) ? units.Clone() : (object?)null,
            ["coordinate_system"] = root.TryGetProperty("coordinate_system", out JsonElement coords) ? coords.Clone() : (object?)null,
            ["active_view"] = root.TryGetProperty("active_view", out JsonElement view) ? view.Clone() : (object?)null,
            ["selection"] = root.TryGetProperty("selection", out JsonElement selection) ? selection.Clone() : (object?)null,
            ["active_command"] = root.TryGetProperty("active_command", out JsonElement command) ? command.Clone() : (object?)null,
            ["objects"] = root.TryGetProperty("objects", out JsonElement objects) ? objects.Clone() : (object?)null,
            ["native_catalogue"] = root.TryGetProperty("native_catalogue", out JsonElement catalogue) ? catalogue.Clone() : (object?)null,
            ["object_count"] = root.TryGetProperty("object_count", out JsonElement count) ? count.Clone() : (object?)null,
            ["objects_truncated"] = root.TryGetProperty("objects_truncated", out JsonElement truncated) ? truncated.Clone() : (object?)null,
            ["workspace_summary"] = root.TryGetProperty("workspace_summary", out JsonElement summary) ? summary.Clone() : (object?)null,
            ["sequence"] = root.TryGetProperty("sequence", out JsonElement sequence) ? sequence.Clone() : (object?)null,
            ["revision_hash"] = root.TryGetProperty("revision_hash", out JsonElement revision) ? revision.Clone() : (object?)null,
            ["model_revision_hash"] = root.TryGetProperty("model_revision_hash", out JsonElement modelRevision) ? modelRevision.Clone() : (object?)null,
            ["observation_is_live"] = root.TryGetProperty("observation_is_live", out JsonElement live) ? live.Clone() : (object?)true
        };

        if (assetsDirectory is not null &&
            root.TryGetProperty("viewport_image", out JsonElement viewport) &&
            viewport.ValueKind == JsonValueKind.Object)
        {
            string mime = viewport.TryGetProperty("mime_type", out JsonElement mimeNode) ? mimeNode.GetString() ?? "" : "";
            string data = viewport.TryGetProperty("data_base64", out JsonElement dataNode) ? dataNode.GetString() ?? "" : "";
            if (mime is "image/png" or "image/jpeg" && !string.IsNullOrWhiteSpace(data))
            {
                byte[] bytes = Convert.FromBase64String(data);
                if (bytes.Length > 0 && bytes.Length <= 300_000 &&
                    ((mime == "image/png" && bytes.Length >= 8 && bytes[0] == 0x89 && bytes[1] == 0x50) ||
                     (mime == "image/jpeg" && bytes.Length >= 2 && bytes[0] == 0xff && bytes[1] == 0xd8)))
                {
                    Directory.CreateDirectory(assetsDirectory);
                    string extension = mime == "image/png" ? ".png" : ".jpg";
                    string relative = "assets/" + recordId + "-" + stage + extension;
                    File.WriteAllBytes(Path.Combine(assetsDirectory, recordId + "-" + stage + extension), bytes);
                    imagePaths.Add(relative);
                    clean["viewport_image_asset"] = relative;
                    clean["viewport_image_mime_type"] = mime;
                }
            }
        }
        return clean;
    }

    private static string CanonicalReleaseVersion(string host, string rawVersion)
    {
        string raw = (rawVersion ?? "").Trim();
        if (host == "freecad" && raw.StartsWith("26.3", StringComparison.Ordinal)) return "26.3";
        if (host == "bimcraft" && raw.StartsWith("0.12", StringComparison.Ordinal)) return "0.12";
        if (raw.IndexOf("2025", StringComparison.Ordinal) >= 0) return "2025";
        if (raw.IndexOf("2026", StringComparison.Ordinal) >= 0) return "2026";
        if (raw.IndexOf("2027", StringComparison.Ordinal) >= 0) return "2027";
        if (host == "autocad")
        {
            string[] parts = raw.Split(new[] { '.', 's', 'S' }, StringSplitOptions.RemoveEmptyEntries);
            if (parts.Length > 0 && int.TryParse(parts[0], out int major))
            {
                if (major == 24)
                {
                    int minor = parts.Length > 1 && int.TryParse(parts[1], out int m) ? m : -1;
                    if (minor is >= 0 and <= 4) return (2021 + minor).ToString(CultureInfo.InvariantCulture);
                }
                if (major == 25) return "2026";
                if (major == 26) return "2027";
            }
        }
        return raw;
    }

    private static string JsonKindName(JsonValueKind kind) => kind switch
    {
        JsonValueKind.String => "string",
        JsonValueKind.Number => "number",
        JsonValueKind.True or JsonValueKind.False => "boolean",
        JsonValueKind.Array => "array",
        JsonValueKind.Object => "object",
        _ => "null"
    };

    private static string Sha256(string value)
    {
        using SHA256 sha = SHA256.Create();
        byte[] digest = sha.ComputeHash(Encoding.UTF8.GetBytes(value ?? ""));
        return BitConverter.ToString(digest).Replace("-", "").ToLowerInvariant();
    }

    private static string Sha256File(string path)
    {
        using SHA256 sha = SHA256.Create();
        using FileStream stream = File.OpenRead(path);
        return BitConverter.ToString(sha.ComputeHash(stream)).Replace("-", "").ToLowerInvariant();
    }

    private static void WriteJson(string path, object value)
    {
        Directory.CreateDirectory(Path.GetDirectoryName(path)!);
        File.WriteAllText(path, JsonSerializer.Serialize(value, new JsonSerializerOptions
        {
            WriteIndented = true,
            Encoder = System.Text.Encodings.Web.JavaScriptEncoder.UnsafeRelaxedJsonEscaping
        }), new UTF8Encoding(false));
    }
}
