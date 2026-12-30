using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using System.Text.Json;
using System.Text.RegularExpressions;

namespace NextAI.DotNetWorkspace;

/// <summary>
/// Local, versioned parameter contracts for the BIMCraft MEP run commands.
/// BIMCraft currently documents these command parameters in prose, not per-command JSON Schema.
/// NextAI validates against this source-pinned contract and then rechecks the live command ID,
/// edit registration, undoability and live parameter description immediately before execution.
/// </summary>
public static class BimCraftMepCommandContracts
{
    public const string ContractVersion = "nextai.bimcraft-mep-command-contracts.v1";
    public const string UpstreamCommit = "e589172ce701d087185d8e83b665591dda675a1f";
    public const string UpstreamSourcePath = "crates/core/src/commands.rs";

    private const string PipeSchema = """
    {
      "type":"object",
      "required":["points"],
      "properties":{
        "points":{"type":"array","minItems":2,"maxItems":10000,"items":{"type":"array","minItems":2,"maxItems":3,"items":{"type":"number"}}},
        "closed":{"type":"boolean"},
        "type":{"type":"string","minLength":1,"maxLength":200},
        "level":{"type":"string","minLength":1,"maxLength":200},
        "offset":{"type":"number"},
        "end_offset":{"type":"number"},
        "slope":{"type":"number","minimum":-100,"maximum":100},
        "justify":{"type":"string","enum":["top","centre","bottom"]},
        "system":{"type":"string","maxLength":200},
        "size":{"type":"string","minLength":1,"maxLength":80},
        "slope_arrow":{"type":"boolean"}
      },
      "additionalProperties":false
    }
    """;

    private const string DuctSchema = """
    {
      "type":"object",
      "required":["points"],
      "properties":{
        "points":{"type":"array","minItems":2,"maxItems":10000,"items":{"type":"array","minItems":2,"maxItems":3,"items":{"type":"number"}}},
        "closed":{"type":"boolean"},
        "type":{"type":"string","minLength":1,"maxLength":200},
        "level":{"type":"string","minLength":1,"maxLength":200},
        "offset":{"type":"number"},
        "end_offset":{"type":"number"},
        "justify":{"type":"string","enum":["top","centre","bottom"]},
        "system":{"type":"string","maxLength":200},
        "size":{"type":"string","minLength":1,"maxLength":80},
        "roll":{"type":"number","enum":[0,90,180,270]}
      },
      "additionalProperties":false
    }
    """;

    private const string WireSchema = """
    {
      "type":"object",
      "required":["points"],
      "properties":{
        "points":{"type":"array","minItems":2,"maxItems":10000,"items":{"type":"array","minItems":2,"maxItems":2,"items":{"type":"number"}}},
        "closed":{"type":"boolean"},
        "type":{"type":"string","minLength":1,"maxLength":200},
        "level":{"type":"string","minLength":1,"maxLength":200},
        "offset":{"type":"number"},
        "end_offset":{"type":"number"},
        "justify":{"type":"string","enum":["top","centre","bottom"]},
        "system":{"type":"string","maxLength":200}
      },
      "additionalProperties":false
    }
    """;

    public static string[] CommandsForDiscipline(string discipline) => discipline switch
    {
        "electrical" => new[] { "wire" },
        "mechanical" => new[] { "duct" },
        "plumbing" => new[] { "pipe" },
        _ => Array.Empty<string>()
    };

    public static bool Supports(string commandId)
        => commandId is "wire" or "duct" or "pipe";

    public static string SchemaJson(string commandId) => commandId switch
    {
        "pipe" => PipeSchema,
        "duct" => DuctSchema,
        "wire" => WireSchema,
        _ => throw new ArgumentOutOfRangeException(nameof(commandId), commandId, "No local BIMCraft MEP parameter contract exists.")
    };

    public static bool LiveDescriptionDocuments(JsonElement liveCommand, string commandId, JsonElement arguments)
    {
        string description = ReadDescription(liveCommand).Trim();
        if (description.Length == 0) return false;
        string[] required = { "points" };
        if (required.Any(key => !Regex.IsMatch(description, @"\b" + Regex.Escape(key) + @"\b", RegexOptions.IgnoreCase)))
            return false;
        foreach (JsonProperty property in arguments.EnumerateObject())
            if (!Regex.IsMatch(description, @"\b" + Regex.Escape(property.Name) + @"\b", RegexOptions.IgnoreCase))
                return false;
        if (commandId == "wire" && description.IndexOf("[[x,y]", StringComparison.OrdinalIgnoreCase) < 0)
            return false;
        if (commandId is "pipe" or "duct" &&
            description.IndexOf("[[x,y,z]", StringComparison.OrdinalIgnoreCase) < 0)
            return false;
        return true;
    }

    public static bool LiveContractCompatible(JsonElement liveCommand, string commandId)
    {
        if (liveCommand.ValueKind != JsonValueKind.Object)
            return false;
        string registrationKind = liveCommand.TryGetProperty("registration_kind", out JsonElement registration) &&
            registration.ValueKind == JsonValueKind.String ? registration.GetString() ?? "" : "";
        bool undoable = liveCommand.TryGetProperty("undoable", out JsonElement undoNode) &&
            undoNode.ValueKind == JsonValueKind.True;
        return LiveContractCompatible(ReadDescription(liveCommand), registrationKind, undoable, commandId);
    }

    public static bool LiveContractCompatible(
        string description, string registrationKind, bool undoable, string commandId)
    {
        if (!Supports(commandId) || registrationKind != "edit" || !undoable ||
            string.IsNullOrWhiteSpace(description) ||
            description.IndexOf("points", StringComparison.OrdinalIgnoreCase) < 0)
            return false;
        using JsonDocument schema = JsonDocument.Parse(SchemaJson(commandId));
        JsonElement properties = schema.RootElement.GetProperty("properties");
        foreach (JsonProperty property in properties.EnumerateObject())
            if (description.IndexOf(property.Name, StringComparison.OrdinalIgnoreCase) < 0)
                return false;
        if (commandId == "wire")
            return description.IndexOf("[[x,y]", StringComparison.OrdinalIgnoreCase) >= 0;
        return description.IndexOf("[[x,y]", StringComparison.OrdinalIgnoreCase) >= 0 &&
            description.IndexOf("[[x,y,z]", StringComparison.OrdinalIgnoreCase) >= 0;
    }

    public static void Validate(
        string commandId,
        JsonElement parameters,
        JsonElement liveCommand)
    {
        if (!Supports(commandId))
            throw new InvalidOperationException("NextAI has no source-pinned BIMCraft MEP contract for command " + commandId + ".");
        if (liveCommand.ValueKind != JsonValueKind.Object ||
            !liveCommand.TryGetProperty("registration_kind", out JsonElement registration) ||
            registration.ValueKind != JsonValueKind.String || registration.GetString() != "edit" ||
            !liveCommand.TryGetProperty("undoable", out JsonElement undoable) ||
            undoable.ValueKind != JsonValueKind.True)
            throw new InvalidOperationException("BIMCraft MEP command " + commandId + " is not confirmed as a live undoable edit.");

        using JsonDocument schema = JsonDocument.Parse(SchemaJson(commandId));
        HostHandoffStore.ValidateNativeToolArguments(parameters, schema.RootElement);
        if (!LiveDescriptionDocuments(liveCommand, commandId, parameters))
            throw new InvalidOperationException("The live BIMCraft " + commandId +
                " description no longer matches the locally source-pinned MEP contract. Refresh/review the host command catalogue.");

        JsonElement points = parameters.GetProperty("points");
        int dimension = -1;
        foreach (JsonElement point in points.EnumerateArray())
        {
            if (point.ValueKind != JsonValueKind.Array || point.GetArrayLength() is < 2 or > 3)
                throw new InvalidDataException("BIMCraft MEP points must each contain two or three numeric coordinates.");
            if (dimension < 0) dimension = point.GetArrayLength();
            if (point.GetArrayLength() != dimension)
                throw new InvalidDataException("A BIMCraft MEP route cannot mix 2D and 3D points.");
            foreach (JsonElement coordinate in point.EnumerateArray())
                if (!coordinate.TryGetDouble(out double number) || double.IsNaN(number) || double.IsInfinity(number))
                    throw new InvalidDataException("BIMCraft MEP route coordinates must be finite millimetre values.");
        }

        if (dimension == 2)
        {
            if (!parameters.TryGetProperty("level", out JsonElement level) ||
                level.ValueKind != JsonValueKind.String || string.IsNullOrWhiteSpace(level.GetString()))
                throw new InvalidDataException("A 2D BIMCraft MEP route must name its exact native level.");
        }
        else
        {
            foreach (string key in new[] { "level", "offset", "end_offset", "slope" })
                if (parameters.TryGetProperty(key, out _))
                    throw new InvalidDataException("3D BIMCraft MEP coordinates already include absolute height and cannot also carry " + key + ".");
        }

        bool hasEndOffset = parameters.TryGetProperty("end_offset", out _);
        bool hasSlope = parameters.TryGetProperty("slope", out _);
        if (hasEndOffset && (points.GetArrayLength() != 2 || dimension != 2))
            throw new InvalidDataException("BIMCraft end_offset requires one 2D segment with exactly two points.");
        if (hasSlope && (commandId != "pipe" || points.GetArrayLength() != 2 || dimension != 2 || hasEndOffset))
            throw new InvalidDataException("BIMCraft slope is supported only for one 2D pipe segment and cannot be combined with end_offset.");
        if (parameters.TryGetProperty("slope_arrow", out _) && commandId != "pipe")
            throw new InvalidDataException("Only a BIMCraft pipe accepts slope_arrow.");
        if (parameters.TryGetProperty("roll", out _) && commandId != "duct")
            throw new InvalidDataException("Only a BIMCraft duct accepts roll.");
    }

    private static string ReadDescription(JsonElement command)
    {
        foreach (string key in new[] { "parameters", "params_doc", "params" })
            if (command.TryGetProperty(key, out JsonElement value))
                if (value.ValueKind == JsonValueKind.String) return value.GetString() ?? "";
                else if (value.ValueKind == JsonValueKind.Object) return value.GetRawText();
        return "";
    }
}
