using System;
using System.Globalization;
using System.Reflection;
using Autodesk.Revit.DB;

namespace NextAI.Revit;

/// <summary>
/// Reads Revit element identifiers across API generations. Revit 2024+ exposes
/// 64-bit ElementId.Value, while older releases expose IntegerValue.
/// Reflection keeps this shared source compilable against both SDK families.
/// </summary>
internal static class RevitElementIdCompat
{
    private static readonly PropertyInfo? ValueProperty =
        typeof(ElementId).GetProperty("Value", BindingFlags.Instance | BindingFlags.Public);

    private static readonly PropertyInfo? IntegerValueProperty =
        typeof(ElementId).GetProperty("IntegerValue", BindingFlags.Instance | BindingFlags.Public);

    internal static long ToInt64(ElementId id)
    {
        if (id is null) throw new ArgumentNullException(nameof(id));
        object? raw = ValueProperty?.GetValue(id, null);
        if (raw is null) raw = IntegerValueProperty?.GetValue(id, null);
        if (raw is null)
            throw new InvalidOperationException("This Revit release did not expose a readable numeric ElementId value.");
        return Convert.ToInt64(raw, CultureInfo.InvariantCulture);
    }
}

/// <summary>
/// Leaves Revit's normal failure processing intact when committing a native stair.
/// This preprocessor does not delete or suppress warnings.
/// </summary>
internal sealed class NextAIFailuresPreprocessor : IFailuresPreprocessor
{
    public FailureProcessingResult PreprocessFailures(FailuresAccessor failuresAccessor)
        => FailureProcessingResult.Continue;
}
