using System.IO;
using System.Reflection;
using System.Text.Json;

namespace NextAI.McpServer;

/// <summary>
/// Serves the canonical typed architectural design-brief schema to reasoning
/// providers and workspace clients without an external schema download.
/// </summary>
internal static class ArchitecturalDesignBriefSchema
{
    private const string ResourceName = "NextAI.McpServer.nextai-architectural-design-brief.v1.schema.json";

    public static object Get()
    {
        using Stream stream = Assembly.GetExecutingAssembly().GetManifestResourceStream(ResourceName)
            ?? throw new FileNotFoundException("NextAI architectural design brief schema resource is missing.");
        using JsonDocument document = JsonDocument.Parse(stream);
        return new
        {
            schema_version = "nextai.architectural-design-brief.v1",
            schema = document.RootElement.Clone(),
            policy = "Partial briefs are valid. Unknown facts remain unresolved. Use the brief assessor to request missing information before planning. This schema is not a substitute for a selected and verified jurisdictional code basis."
        };
    }
}
