using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Text.Json;

namespace NextAI.McpServer;

/// <summary>
/// Validates a model-produced architectural review submission against the
/// canonical review rubric. It checks completeness and gates; it does not
/// independently prove each claimed design finding or statutory compliance.
/// </summary>
internal static class ArchitecturalDesignReviewValidator
{
    private const string RubricResourceName = "NextAI.McpServer.architectural-design-quality-rubric.v1.json";
    private const string SchemaVersion = "nextai.architectural-design-review.v1";
    private static readonly HashSet<string> AllowedStatuses =
        new(StringComparer.Ordinal) { "PASS", "FAIL", "UNKNOWN", "NOT_APPLICABLE" };

    private sealed record RubricCheck(string Id, string Gate, bool Statutory);

    public static object Validate(string reviewJson)
    {
        if (string.IsNullOrWhiteSpace(reviewJson) ||
            System.Text.Encoding.UTF8.GetByteCount(reviewJson) > 2 * 1024 * 1024)
            throw new InvalidDataException("Architectural design review submission is empty or exceeds 2 MiB.");

        using JsonDocument rubricDocument = LoadRubric();
        JsonElement rubric = rubricDocument.RootElement;
        var rubricChecks = rubric.GetProperty("checks").EnumerateArray()
            .Select(item => new RubricCheck(
                item.GetProperty("check_id").GetString()!,
                item.GetProperty("gate").GetString()!,
                item.GetProperty("statutory").GetBoolean()))
            .ToDictionary(item => item.Id, StringComparer.Ordinal);

        using JsonDocument reviewDocument = JsonDocument.Parse(reviewJson);
        JsonElement root = reviewDocument.RootElement;
        Require(Text(root, "schema_version") == SchemaVersion,
            "schema_version must be " + SchemaVersion + ".");
        string projectId = RequiredText(root, "project_id");
        string designStage = RequiredText(root, "design_stage");
        Require(new[] { "brief", "concept", "developed_design", "technical_design_review" }
            .Contains(designStage, StringComparer.Ordinal),
            "design_stage must be brief, concept, developed_design or technical_design_review.");
        string? modelHash = OptionalText(root, "model_hash");

        JsonElement assessments = RequiredArray(root, "assessments");
        Require(assessments.GetArrayLength() == rubricChecks.Count,
            "Every rubric check must appear exactly once. Expected " +
            rubricChecks.Count + " assessments; received " + assessments.GetArrayLength() + ".");

        var seen = new HashSet<string>(StringComparer.Ordinal);
        var results = new List<object>();
        var blockingFailures = new List<string>();
        var blockingUnknowns = new List<string>();
        var reviewFailures = new List<string>();
        var reviewUnknowns = new List<string>();
        var specialistOutstanding = new List<string>();
        var coordinationOutstanding = new List<string>();
        var otherUnknowns = new List<string>();
        var resultCounts = AllowedStatuses.ToDictionary(status => status, _ => 0, StringComparer.Ordinal);

        foreach (JsonElement item in assessments.EnumerateArray())
        {
            string checkId = RequiredText(item, "check_id");
            Require(rubricChecks.TryGetValue(checkId, out RubricCheck? check),
                "Unknown rubric check_id: " + checkId + ".");
            Require(seen.Add(checkId), "Duplicate rubric assessment: " + checkId + ".");

            string status = RequiredText(item, "status");
            Require(AllowedStatuses.Contains(status),
                checkId + " status must be PASS, FAIL, UNKNOWN or NOT_APPLICABLE.");
            string finding = RequiredText(item, "finding");
            string reviewer = RequiredText(item, "reviewer");
            string? reviewedAt = OptionalText(item, "reviewed_at");
            JsonElement evidence = RequiredArray(item, "evidence_references");
            string[] references = evidence.EnumerateArray()
                .Where(value => value.ValueKind == JsonValueKind.String)
                .Select(value => value.GetString() ?? string.Empty)
                .Where(value => !string.IsNullOrWhiteSpace(value))
                .ToArray();
            Require(references.Length == evidence.GetArrayLength(),
                checkId + " evidence_references must contain only non-empty strings.");

            if (status is "PASS" or "FAIL")
                Require(references.Length > 0,
                    checkId + " requires at least one evidence reference for a PASS or FAIL finding.");
            if (status == "UNKNOWN")
                Require(finding.Length >= 8,
                    checkId + " must explain what evidence or decision is still unknown.");
            if (status == "NOT_APPLICABLE")
            {
                string reason = OptionalText(item, "applicability_reason") ?? string.Empty;
                Require(reason.Length >= 8,
                    checkId + " requires an applicability_reason of at least eight characters.");
                Require(check!.Gate != "blocking_before_concept_approval",
                    checkId + " is a blocking check and cannot be marked NOT_APPLICABLE.");
            }

            resultCounts[status]++;
            switch (check!.Gate)
            {
                case "blocking_before_concept_approval":
                    if (status == "FAIL") blockingFailures.Add(checkId);
                    if (status == "UNKNOWN") blockingUnknowns.Add(checkId);
                    break;
                case "required_for_design_review":
                    if (status == "FAIL") reviewFailures.Add(checkId);
                    if (status == "UNKNOWN") reviewUnknowns.Add(checkId);
                    break;
                case "specialist_verification_required":
                    if (status is "FAIL" or "UNKNOWN") specialistOutstanding.Add(checkId);
                    break;
                case "architectural_coordination_required":
                    if (status is "FAIL" or "UNKNOWN") coordinationOutstanding.Add(checkId);
                    break;
            }

            if (status == "UNKNOWN" &&
                check.Gate is not ("blocking_before_concept_approval" or
                    "required_for_design_review" or "specialist_verification_required" or
                    "architectural_coordination_required"))
                otherUnknowns.Add(checkId);

            results.Add(new
            {
                check_id = checkId,
                gate = check.Gate,
                status,
                finding,
                evidence_references = references,
                reviewer,
                reviewed_at = reviewedAt,
                statutory = check.Statutory
            });
        }

        string candidateStatus =
            blockingFailures.Count > 0 ? "BLOCKED_BY_BLOCKING_FAILURE" :
            blockingUnknowns.Count > 0 ? "WAITING_FOR_BLOCKING_EVIDENCE" :
            reviewFailures.Count > 0 ? "BLOCKED_BY_DESIGN_REVIEW_FAILURE" :
            reviewUnknowns.Count > 0 ? "WAITING_FOR_DESIGN_REVIEW_EVIDENCE" :
            specialistOutstanding.Count + coordinationOutstanding.Count + otherUnknowns.Count > 0
                ? "READY_FOR_HUMAN_REVIEW_WITH_OPEN_SPECIALIST_OR_COORDINATION_ITEMS"
                : "READY_FOR_HUMAN_CONCEPT_REVIEW";

        return new
        {
            schema_version = "nextai.architectural-design-review-result.v1",
            review_status = "COMPLETE",
            project_id = projectId,
            design_stage = designStage,
            model_hash = modelHash,
            candidate_status = candidateStatus,
            concept_approval_gate_clear =
                blockingFailures.Count == 0 && blockingUnknowns.Count == 0 &&
                reviewFailures.Count == 0 && reviewUnknowns.Count == 0,
            assessment_count = results.Count,
            assessment_status_counts = resultCounts,
            blocking_failures = blockingFailures,
            blocking_unknowns = blockingUnknowns,
            required_review_failures = reviewFailures,
            required_review_unknowns = reviewUnknowns,
            specialist_verification_outstanding = specialistOutstanding,
            architectural_coordination_outstanding = coordinationOutstanding,
            other_unknowns = otherUnknowns,
            weighted_score = (double?)null,
            statutory_compliance_status = "NOT_CERTIFIED_BY_THIS_REVIEW",
            human_approval_required = true,
            project_publication_status = "NOT_PUBLISHED",
            mutation_permitted = false,
            assessments = results
        };
    }

    private static JsonDocument LoadRubric()
    {
        using Stream stream = Assembly.GetExecutingAssembly()
            .GetManifestResourceStream(RubricResourceName)
            ?? throw new FileNotFoundException("NextAI architectural design quality rubric resource is missing.");
        return JsonDocument.Parse(stream);
    }

    private static JsonElement RequiredArray(JsonElement value, string key)
    {
        Require(value.ValueKind == JsonValueKind.Object &&
            value.TryGetProperty(key, out JsonElement item) &&
            item.ValueKind == JsonValueKind.Array,
            key + " must be an array.");
        return value.GetProperty(key);
    }

    private static string RequiredText(JsonElement value, string key)
    {
        string? text = OptionalText(value, key);
        Require(!string.IsNullOrWhiteSpace(text), key + " is required.");
        Require(text!.Length <= 4000, key + " must not exceed 4000 characters.");
        return text;
    }

    private static string? OptionalText(JsonElement value, string key)
    {
        if (value.ValueKind != JsonValueKind.Object ||
            !value.TryGetProperty(key, out JsonElement item) ||
            item.ValueKind == JsonValueKind.Null) return null;
        Require(item.ValueKind == JsonValueKind.String,
            key + " must be a string or null.");
        return item.GetString();
    }

    private static string Text(JsonElement value, string key) =>
        OptionalText(value, key) ?? string.Empty;

    private static void Require(bool condition, string message)
    {
        if (!condition) throw new InvalidDataException(message);
    }
}
