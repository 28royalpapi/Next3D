using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text.Json;

namespace NextAI.DotNetWorkspace;

/// <summary>
/// Local, source-pinned BIMCraft structural drawing contract.
/// rebar_detail creates a detail from existing bars; steel_list is read-only read-back.
/// No structural calculations or bar sizing are performed here.
/// </summary>
public static class BimCraftStructuralCommandContracts
{
    public const string ContractVersion = "nextai.bimcraft-structural-command-contracts.v1";
    public const string UpstreamCommit = "e589172ce701d087185d8e83b665591dda675a1f";

    private static readonly Lazy<JsonDocument> Registry = new(LoadRegistry);

    private static JsonDocument LoadRegistry()
    {
        const string resourceName = "NextAI.DotNetWorkspace.bimcraft-structural-command-contracts.v1.json";
        using Stream? stream = typeof(BimCraftStructuralCommandContracts).Assembly.GetManifestResourceStream(resourceName);
        if (stream is null)
            throw new InvalidOperationException("The embedded BIMCraft structural contract registry is missing.");
        using var memory = new MemoryStream();
        stream.CopyTo(memory);
        return JsonDocument.Parse(memory.ToArray());
    }

    public static bool Supports(string commandId) => commandId == "rebar_detail";

    public static string SchemaJson(string commandId)
    {
        if (!Supports(commandId))
            throw new ArgumentOutOfRangeException(nameof(commandId), commandId, "No local BIMCraft structural write contract exists.");
        return Registry.Value.RootElement.GetProperty("commands").GetProperty(commandId)
            .GetProperty("parameter_schema").GetRawText();
    }

    public static bool LiveContractCompatible(JsonElement liveCommand, string commandId)
    {
        if (!Supports(commandId) || liveCommand.ValueKind != JsonValueKind.Object)
            return false;
        bool undoable = liveCommand.TryGetProperty("undoable", out JsonElement flag) && flag.ValueKind == JsonValueKind.True;
        return LiveContractCompatible(ReadDescription(liveCommand), undoable, commandId);
    }

    public static bool LiveContractCompatible(string description, bool undoable, string commandId)
    {
        // BIMCraft's upstream Command record exposes undoable, not registration_kind.
        // Derive this local "edit" classification from the actual live field.
        if (!Supports(commandId) || !undoable ||
            string.IsNullOrWhiteSpace(description))
            return false;
        foreach (string required in new[] { "host", "hosts", "stations", "scale", "list" })
            if (description.IndexOf(required, StringComparison.OrdinalIgnoreCase) < 0)
                return false;
        return description.IndexOf("one view for each", StringComparison.OrdinalIgnoreCase) >= 0 &&
            description.IndexOf("no bars", StringComparison.OrdinalIgnoreCase) >= 0;
    }

    public static void Validate(string commandId, JsonElement parameters, JsonElement liveCommand)
    {
        if (!LiveContractCompatible(liveCommand, commandId))
            throw new InvalidOperationException("BIMCraft rebar_detail is not confirmed as the exact live undoable edit described by the pinned source contract.");
        using JsonDocument schema = JsonDocument.Parse(SchemaJson(commandId));
        HostHandoffStore.ValidateNativeToolArguments(parameters, schema.RootElement);

        bool hasHost = parameters.TryGetProperty("host", out JsonElement host);
        bool hasHosts = parameters.TryGetProperty("hosts", out JsonElement hosts);
        if (hasHost == hasHosts)
            throw new InvalidDataException("BIMCraft rebar_detail requires exactly one of host or hosts.");
        if (hasHost && (host.ValueKind != JsonValueKind.String || string.IsNullOrWhiteSpace(host.GetString())))
            throw new InvalidDataException("BIMCraft rebar_detail host must be a non-empty native member ID.");
        if (hasHosts)
        {
            if (hosts.ValueKind != JsonValueKind.Array || hosts.GetArrayLength() is < 1 or > 1000)
                throw new InvalidDataException("BIMCraft rebar_detail hosts must contain 1 to 1,000 native IDs.");
            var ids = new HashSet<string>(StringComparer.Ordinal);
            foreach (JsonElement item in hosts.EnumerateArray())
                if (item.ValueKind != JsonValueKind.String || string.IsNullOrWhiteSpace(item.GetString()) || !ids.Add(item.GetString()!))
                    throw new InvalidDataException("BIMCraft rebar_detail hosts must be distinct non-empty native IDs.");
        }
        if (parameters.TryGetProperty("list", out JsonElement list) && list.ValueKind != JsonValueKind.True)
            throw new InvalidDataException("NextAI requires a steel list under each reinforcement detail.");
        if (parameters.TryGetProperty("scale", out JsonElement scale) &&
            (!scale.TryGetDouble(out double n) || !double.IsFinite(n) || n < 1 || n > 10000))
            throw new InvalidDataException("BIMCraft detail scale must be between 1 and 10,000.");
        if (parameters.TryGetProperty("stations", out JsonElement stations))
        {
            if (stations.ValueKind != JsonValueKind.Array || stations.GetArrayLength() > 6)
                throw new InvalidDataException("BIMCraft detail supports no more than six stations.");
            double previous = -1;
            foreach (JsonElement station in stations.EnumerateArray())
            {
                if (!station.TryGetDouble(out double value) || !double.IsFinite(value) || value < 0 || value <= previous)
                    throw new InvalidDataException("BIMCraft detail stations must be finite, non-negative, unique and strictly increasing millimetre distances.");
                previous = value;
            }
        }
    }

    public static void ValidateSteelListReadbackCommand(JsonElement liveCommand)
    {
        if (liveCommand.ValueKind != JsonValueKind.Object ||
            !liveCommand.TryGetProperty("undoable", out JsonElement undoable) ||
            undoable.ValueKind != JsonValueKind.False)
            throw new InvalidOperationException("BIMCraft steel_list must remain explicitly non-undoable/read-only.");
        string description = ReadDescription(liveCommand);
        if (description.IndexOf("ids", StringComparison.OrdinalIgnoreCase) < 0 ||
            description.IndexOf("changes nothing", StringComparison.OrdinalIgnoreCase) < 0 ||
            description.IndexOf("rows", StringComparison.OrdinalIgnoreCase) < 0)
            throw new InvalidOperationException("Live BIMCraft steel_list no longer matches its pinned read-only IDs/rows contract.");
    }

    private static string ReadDescription(JsonElement command)
    {
        foreach (string key in new[] { "parameters", "params_doc", "params" })
            if (command.TryGetProperty(key, out JsonElement node))
                return node.ValueKind == JsonValueKind.String ? node.GetString() ?? "" :
                    node.ValueKind == JsonValueKind.Object ? node.GetRawText() : "";
        return "";
    }

    private static string ReadString(JsonElement value, string key)
    {
        return value.TryGetProperty(key, out JsonElement node) && node.ValueKind == JsonValueKind.String
            ? node.GetString() ?? "" : "";
    }
}
