using System;
using System.IO;
using System.Reflection;
using System.Text.Json;

namespace NextAI.McpServer;

/// <summary>
/// Serves the evidence-led architectural design quality rubric. The rubric is
/// non-statutory guidance and must not be represented as a code compliance engine.
/// </summary>
internal static class ArchitecturalDesignQualityRubric
{
    private const string ResourceName = "NextAI.McpServer.architectural-design-quality-rubric.v1.json";

    public static object Get()
    {
        using Stream stream = Assembly.GetExecutingAssembly().GetManifestResourceStream(ResourceName)
            ?? throw new FileNotFoundException("NextAI architectural design quality rubric resource is missing.");
        using JsonDocument document = JsonDocument.Parse(stream);
        JsonElement root = document.RootElement;
        return new
        {
            rubric = root.Clone(),
            check_count = root.GetProperty("checks").GetArrayLength(),
            catalogue_status = root.GetProperty("catalogue_status").GetString(),
            decision_policy = root.GetProperty("decision_policy").GetString(),
            assessment_statuses = root.GetProperty("assessment_statuses").Clone(),
            use_policy = "Assess every applicable check with evidence and PASS, FAIL, UNKNOWN or NOT_APPLICABLE. Never combine results into a compensating weighted score. A blocking failure prevents concept approval. Regulatory and specialist checks remain UNKNOWN until exact project basis and evidence exist."
        };
    }
}
