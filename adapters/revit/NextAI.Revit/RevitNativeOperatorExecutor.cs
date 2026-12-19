using System;
using System.Collections.Generic;
using System.Linq;
using System.Text.Json;
using Autodesk.Revit.DB;
using Autodesk.Revit.DB.Architecture;
using Autodesk.Revit.DB.Structure;
using Autodesk.Revit.UI;
using NextAI.DotNetWorkspace;

namespace NextAI.Revit;

/// <summary>
/// Executes an approved plan against the exact active Revit document.
/// All model writes run inside one Revit Transaction on the ExternalEvent thread.
/// </summary>
internal static class RevitNativeOperatorExecutor
{
    internal static IReadOnlyDictionary<string, object> Execute(
        UIApplication uiapp, string planJson, string expectedVersion)
    {
        using JsonDocument plan = JsonDocument.Parse(planJson);
        JsonElement root = plan.RootElement;
        if (root.GetProperty("schema_version").GetString() != "nextai-native-operator-plan/1.0" ||
            root.GetProperty("host_id").GetString() != "revit")
            throw new InvalidOperationException("The approved plan is not a supported Revit operator plan.");
        if (!string.Equals(root.GetProperty("application_version").GetString(), expectedVersion, StringComparison.Ordinal) ||
            !string.Equals(uiapp.Application.VersionNumber, expectedVersion, StringComparison.Ordinal))
            throw new InvalidOperationException("The active Revit API version differs from the version used to prepare the operation.");
        UIDocument uidoc = uiapp.ActiveUIDocument ?? throw new InvalidOperationException("No active Revit project is open.");
        Document doc = uidoc.Document;
        string documentId = string.IsNullOrWhiteSpace(doc.PathName) ? doc.Title : doc.PathName;
        if (!string.Equals(root.GetProperty("document_id").GetString(), documentId, StringComparison.Ordinal))
            throw new InvalidOperationException("The active Revit document changed after the plan was prepared.");

        if (!RevitWorkspaceObserver.PublishCurrentNow(uiapp, expectedVersion))
            throw new InvalidOperationException("NextAI could not refresh the active Revit project immediately before execution.");
        string? latestWorkspaceJson = LiveWorkspaceClient.ReadWorkspaceJsonAsync("revit", expectedVersion).GetAwaiter().GetResult();
        if (string.IsNullOrWhiteSpace(latestWorkspaceJson))
            throw new InvalidOperationException("NextAI cannot verify the current Revit workspace revision. No operations were executed.");
        using JsonDocument latestWorkspace = JsonDocument.Parse(latestWorkspaceJson);
        JsonElement latest = latestWorkspace.RootElement;
        if (latest.GetProperty("host_id").GetString() != "revit" ||
            latest.GetProperty("observation_is_live").ValueKind != JsonValueKind.True ||
            latest.GetProperty("application_version").GetString() != expectedVersion ||
            latest.GetProperty("document").GetProperty("id").GetString() != documentId)
            throw new InvalidOperationException("The current Revit workspace identity no longer matches the approved plan.");
        int approvedSequence = root.GetProperty("workspace_sequence").GetInt32();
        int currentSequence = latest.GetProperty("sequence").GetInt32();
        string expectedRevision = root.TryGetProperty("model_revision_hash", out JsonElement rev) ? rev.GetString() ?? "" : "";
        string latestRevision = latest.TryGetProperty("model_revision_hash", out JsonElement currentRevision)
            ? currentRevision.GetString() ?? "" : "";
        if (approvedSequence != currentSequence || string.IsNullOrWhiteSpace(expectedRevision) ||
            !string.Equals(expectedRevision, latestRevision, StringComparison.Ordinal))
            throw new InvalidOperationException("The Revit model changed after approval. NextAI refreshed the model; review a new plan before editing.");

        JsonElement actions = root.GetProperty("actions");
        if (actions.ValueKind != JsonValueKind.Array || actions.GetArrayLength() is < 1 or > 40)
            throw new InvalidOperationException("The approved Revit plan must contain between one and forty operations.");

        // StairsEditScope owns a transaction group and must start before a normal Transaction.
        JsonElement firstOperatorAction = actions[0];
        string firstOperatorTool = firstOperatorAction.GetProperty("tool").GetString() ?? "";
        if (firstOperatorTool == "revit.create_stair")
        {
            if (actions.GetArrayLength() != 1)
                throw new InvalidOperationException("Revit stair creation must be a single atomic action because it uses StairsEditScope.");
            return ExecuteStraightStair(
                uiapp, doc, firstOperatorAction.GetProperty("arguments"),
                planJson, latestWorkspaceJson, expectedVersion, expectedRevision,
                documentId, root.GetProperty("goal").GetString() ?? "Create a native Revit stair.");
        }
        if (actions.EnumerateArray().Any(action =>
            string.Equals(action.GetProperty("tool").GetString(), "revit.create_stair", StringComparison.Ordinal)))
            throw new InvalidOperationException("Revit stair creation must be the first and only action in its approved plan.");

        var createdIds = new List<string>();
        var modifiedIds = new List<string>();
        var deletedIds = new List<string>();
        var operationNames = new List<string>();
        using Transaction transaction = new(doc, "NextAI approved native operator plan");
        if (transaction.Start() != TransactionStatus.Started)
            throw new InvalidOperationException("Revit did not start the native operator transaction.");
        try
        {
            foreach (JsonElement action in actions.EnumerateArray())
            {
                string tool = action.GetProperty("tool").GetString() ?? "";
                JsonElement args = action.GetProperty("arguments");
                operationNames.Add(tool);
                switch (tool)
                {
                    case "revit.create_wall":
                    {
                        XYZ start = new(ToInternal(args.GetProperty("start_mm")[0].GetDouble()),
                            ToInternal(args.GetProperty("start_mm")[1].GetDouble()), 0);
                        XYZ end = new(ToInternal(args.GetProperty("end_mm")[0].GetDouble()),
                            ToInternal(args.GetProperty("end_mm")[1].GetDouble()), 0);
                        if (start.DistanceTo(end) < ToInternal(10))
                            throw new InvalidOperationException("A Revit wall needs a baseline at least 10 mm long.");
                        Level level = doc.GetElement(args.GetProperty("level_unique_id").GetString()!) as Level
                            ?? throw new InvalidOperationException("The selected Revit Level no longer exists.");
                        WallType wallType = doc.GetElement(args.GetProperty("wall_type_unique_id").GetString()!) as WallType
                            ?? throw new InvalidOperationException("The selected Revit WallType no longer exists.");
                        if (wallType.Kind != WallKind.Basic)
                            throw new InvalidOperationException("The selected Revit wall type is not a basic wall.");
                        start = new XYZ(start.X, start.Y, level.Elevation);
                        end = new XYZ(end.X, end.Y, level.Elevation);
                        double height = ToInternal(args.GetProperty("height_mm").GetDouble());
                        Wall wall = Wall.Create(doc, Line.CreateBound(start, end), wallType.Id, level.Id, height, 0, false, false);
                        doc.Regenerate();
                        if (wall.Location is not LocationCurve location ||
                            Math.Abs(location.Curve.Length - start.DistanceTo(end)) > ToInternal(1))
                            throw new InvalidOperationException("The created Revit wall failed baseline geometry validation.");
                        createdIds.Add(wall.UniqueId);
                        break;
                    }
                    case "revit.create_floor":
                    {
                        Level level = doc.GetElement(args.GetProperty("level_unique_id").GetString()!) as Level
                            ?? throw new InvalidOperationException("The selected Revit Level no longer exists.");
                        FloorType floorType = doc.GetElement(args.GetProperty("floor_type_unique_id").GetString()!) as FloorType
                            ?? throw new InvalidOperationException("The selected Revit FloorType no longer exists.");
                        JsonElement boundary = args.GetProperty("boundary_mm");
                        if (boundary.ValueKind != JsonValueKind.Array || boundary.GetArrayLength() is < 3 or > 200)
                            throw new InvalidOperationException("A Revit floor boundary must contain between three and 200 millimetre vertices.");
                        var points = new List<XYZ>();
                        var planar = new List<(double X, double Y)>();
                        foreach (JsonElement point in boundary.EnumerateArray())
                        {
                            if (point.ValueKind != JsonValueKind.Array || point.GetArrayLength() != 2)
                                throw new InvalidOperationException("Every Revit floor boundary vertex must be [x,y] millimetres.");
                            double xMm = point[0].GetDouble();
                            double yMm = point[1].GetDouble();
                            if (double.IsNaN(xMm) || double.IsInfinity(xMm) ||
                                double.IsNaN(yMm) || double.IsInfinity(yMm) ||
                                Math.Abs(xMm) > 100_000_000 || Math.Abs(yMm) > 100_000_000)
                                throw new InvalidOperationException("Revit floor boundary contains an invalid coordinate.");
                            planar.Add((xMm, yMm));
                            // Floor.Create profiles must be horizontal; their Z elevation is not
                            // used to place the floor. The selected Level plus explicit offset below
                            // is the authoritative vertical placement.
                            points.Add(new XYZ(ToInternal(xMm), ToInternal(yMm), 0));
                        }
                        for (int i = 0; i < points.Count; i++)
                        {
                            if (points[i].DistanceTo(points[(i + 1) % points.Count]) < ToInternal(10))
                                throw new InvalidOperationException("Revit floor boundary contains a zero-length or sub-10 mm edge.");
                        }
                        double twiceArea = 0;
                        for (int i = 0; i < planar.Count; i++)
                        {
                            var current = planar[i];
                            var next = planar[(i + 1) % planar.Count];
                            twiceArea += current.X * next.Y - next.X * current.Y;
                        }
                        if (Math.Abs(twiceArea) < 20_000)
                            throw new InvalidOperationException("Revit floor boundary area must exceed 0.01 square metres.");
                        var loop = new CurveLoop();
                        for (int i = 0; i < points.Count; i++)
                            loop.Append(Line.CreateBound(points[i], points[(i + 1) % points.Count]));
                        var profile = new List<CurveLoop> { loop };
                        ValidateSimpleBoundary(planar);
#if REVIT2021
                        CurveArray legacyFloorProfile = ToCurveArray(loop);
                        Floor floor = doc.Create.NewFloor(legacyFloorProfile, floorType, level, false);
#else
                        Floor floor = Floor.Create(doc, profile, floorType.Id, level.Id);
#endif
                        Parameter levelOffset = floor.get_Parameter(BuiltInParameter.FLOOR_HEIGHTABOVELEVEL_PARAM)
                            ?? throw new InvalidOperationException("Revit did not expose the floor's height-above-level parameter.");
                        if (levelOffset.IsReadOnly || levelOffset.StorageType != StorageType.Double || !levelOffset.Set(0.0))
                            throw new InvalidOperationException("Revit could not place the floor at the selected Level elevation.");
                        doc.Regenerate();
                        double area = floor.get_Parameter(BuiltInParameter.HOST_AREA_COMPUTED)?.AsDouble() ?? 0;
                        if (area <= 0)
                            throw new InvalidOperationException("Revit created a floor without a positive computed area.");
                        createdIds.Add(floor.UniqueId);
                        break;
                    }
                    case "revit.create_ceiling":
                    {
#if REVIT2021
                        throw new NotSupportedException(
                            "The Revit 2021 API does not expose the native Ceiling.Create profile API. " +
                            "Use Revit 2022 or later for native ceiling creation.");
#else
                        Level level = doc.GetElement(args.GetProperty("level_unique_id").GetString()!) as Level
                            ?? throw new InvalidOperationException("The selected Revit Level no longer exists.");
                        CeilingType ceilingType = doc.GetElement(args.GetProperty("ceiling_type_unique_id").GetString()!) as CeilingType
                            ?? throw new InvalidOperationException("The selected Revit CeilingType no longer exists.");
                        JsonElement boundary = args.GetProperty("boundary_mm");
                        if (boundary.ValueKind != JsonValueKind.Array || boundary.GetArrayLength() is < 3 or > 200)
                            throw new InvalidOperationException("A Revit ceiling boundary must contain between three and 200 millimetre vertices.");
                        var points = new List<XYZ>();
                        var planar = new List<(double X, double Y)>();
                        foreach (JsonElement point in boundary.EnumerateArray())
                        {
                            if (point.ValueKind != JsonValueKind.Array || point.GetArrayLength() != 2)
                                throw new InvalidOperationException("Every Revit ceiling boundary vertex must be [x,y] millimetres.");
                            double xMm = point[0].GetDouble();
                            double yMm = point[1].GetDouble();
                            if (double.IsNaN(xMm) || double.IsInfinity(xMm) ||
                                double.IsNaN(yMm) || double.IsInfinity(yMm) ||
                                Math.Abs(xMm) > 100_000_000 || Math.Abs(yMm) > 100_000_000)
                                throw new InvalidOperationException("Revit ceiling boundary contains an invalid coordinate.");
                            planar.Add((xMm, yMm));
                            // Ceiling profile must be a horizontal sketch; level placement
                            // is controlled by the selected Level and explicit offset.
                            points.Add(new XYZ(ToInternal(xMm), ToInternal(yMm), 0));
                        }
                        for (int i = 0; i < points.Count; i++)
                            if (points[i].DistanceTo(points[(i + 1) % points.Count]) < ToInternal(10))
                                throw new InvalidOperationException("Revit ceiling boundary contains a zero-length or sub-10 mm edge.");
                        double twiceArea = 0;
                        for (int i = 0; i < planar.Count; i++)
                        {
                            var current = planar[i];
                            var next = planar[(i + 1) % planar.Count];
                            twiceArea += current.X * next.Y - next.X * current.Y;
                        }
                        if (Math.Abs(twiceArea) < 20_000)
                            throw new InvalidOperationException("Revit ceiling boundary area must exceed 0.01 square metres.");
                        var loop = new CurveLoop();
                        for (int i = 0; i < points.Count; i++)
                            loop.Append(Line.CreateBound(points[i], points[(i + 1) % points.Count]));
                        var profile = new List<CurveLoop> { loop };
                        ValidateSimpleBoundary(planar);
                        Ceiling ceiling = Ceiling.Create(doc, profile, ceilingType.Id, level.Id);
                        double offset = args.GetProperty("offset_mm").GetDouble();
                        if (double.IsNaN(offset) || double.IsInfinity(offset) || Math.Abs(offset) > 100_000)
                            throw new InvalidOperationException("Ceiling offset must be finite and within +/-100,000 mm.");
                        Parameter? offsetParameter = ceiling.get_Parameter(BuiltInParameter.CEILING_HEIGHTABOVELEVEL_PARAM);
                        if (offsetParameter is null || offsetParameter.IsReadOnly ||
                            offsetParameter.StorageType != StorageType.Double ||
                            !offsetParameter.Set(ToInternal(offset)))
                            throw new InvalidOperationException("Revit could not set the requested ceiling height above level.");
                        doc.Regenerate();
                        double area = ceiling.get_Parameter(BuiltInParameter.HOST_AREA_COMPUTED)?.AsDouble() ?? 0;
                        if (area <= 0)
                            throw new InvalidOperationException("Revit created a ceiling without a positive computed area.");
                        createdIds.Add(ceiling.UniqueId);
                        break;
#endif
                    }
                    case "revit.create_roof":
                    {
                        Level level = doc.GetElement(args.GetProperty("level_unique_id").GetString()!) as Level
                            ?? throw new InvalidOperationException("The selected Revit roof Level no longer exists.");
                        RoofType roofType = doc.GetElement(args.GetProperty("roof_type_unique_id").GetString()!) as RoofType
                            ?? throw new InvalidOperationException("The selected Revit RoofType is no longer loaded.");
                        JsonElement boundary = args.GetProperty("boundary_mm");
                        if (boundary.ValueKind != JsonValueKind.Array || boundary.GetArrayLength() is < 3 or > 200)
                            throw new InvalidOperationException("A Revit roof footprint must contain between three and 200 millimetre vertices.");

                        var points = new List<XYZ>();
                        var planar = new List<(double X, double Y)>();
                        foreach (JsonElement point in boundary.EnumerateArray())
                        {
                            if (point.ValueKind != JsonValueKind.Array || point.GetArrayLength() != 2)
                                throw new InvalidOperationException("Every Revit roof vertex must be [x,y] millimetre coordinates.");
                            double xMm = point[0].GetDouble();
                            double yMm = point[1].GetDouble();
                            if (double.IsNaN(xMm) || double.IsInfinity(xMm) ||
                                double.IsNaN(yMm) || double.IsInfinity(yMm) ||
                                Math.Abs(xMm) > 100_000_000 || Math.Abs(yMm) > 100_000_000)
                                throw new InvalidOperationException("Revit roof footprint contains an invalid coordinate.");
                            planar.Add((xMm, yMm));
                            points.Add(new XYZ(ToInternal(xMm), ToInternal(yMm), level.Elevation));
                        }
                        for (int i = 0; i < points.Count; i++)
                            if (points[i].DistanceTo(points[(i + 1) % points.Count]) < ToInternal(10))
                                throw new InvalidOperationException("Revit roof footprint contains a zero-length or sub-10 mm edge.");

                        double twiceArea = 0;
                        for (int i = 0; i < planar.Count; i++)
                        {
                            var current = planar[i];
                            var next = planar[(i + 1) % planar.Count];
                            twiceArea += current.X * next.Y - next.X * current.Y;
                        }
                        if (Math.Abs(twiceArea) < 20_000)
                            throw new InvalidOperationException("Revit roof footprint area must exceed 0.01 square metres.");

                        var boundaryLoop = new CurveLoop();
                        CurveArray footprint = doc.Application.Create.NewCurveArray();
                        for (int i = 0; i < points.Count; i++)
                        {
                            Line edge = Line.CreateBound(points[i], points[(i + 1) % points.Count]);
                            boundaryLoop.Append(edge);
                            footprint.Append(edge);
                        }
                        var profile = new List<CurveLoop> { boundaryLoop };
                        if (!BoundaryValidation.IsValidHorizontalBoundary(profile))
                            throw new InvalidOperationException(
                                "Revit rejected the roof footprint: it must form a closed, non-intersecting horizontal boundary.");

                        double slopeDegrees = args.GetProperty("slope_degrees").GetDouble();
                        if (double.IsNaN(slopeDegrees) || double.IsInfinity(slopeDegrees) ||
                            slopeDegrees < 1.0 || slopeDegrees > 65.0)
                            throw new InvalidOperationException("Revit roof slope must be between 1 and 65 degrees.");
                        double slopeRatio = Math.Tan(slopeDegrees * Math.PI / 180.0);

                        JsonElement slopeIndices = args.GetProperty("slope_edge_indices");
                        if (slopeIndices.ValueKind != JsonValueKind.Array ||
                            slopeIndices.GetArrayLength() < 1 ||
                            slopeIndices.GetArrayLength() > points.Count)
                            throw new InvalidOperationException("Select at least one roof footprint edge to define the pitch.");
                        var selectedSlopeEdges = new HashSet<int>();
                        foreach (JsonElement edgeIndex in slopeIndices.EnumerateArray())
                        {
                            if (edgeIndex.ValueKind != JsonValueKind.Number ||
                                !edgeIndex.TryGetInt32(out int index) ||
                                index < 0 || index >= points.Count ||
                                !selectedSlopeEdges.Add(index))
                                throw new InvalidOperationException(
                                    "Revit slope_edge_indices must contain unique, zero-based footprint edge indexes.");
                        }

                        FootPrintRoof roof = doc.Create.NewFootPrintRoof(
                            footprint, level, roofType, out ModelCurveArray edgeMapping);
                        var mappedEdges = new List<ModelCurve>();
                        ModelCurveArrayIterator edgeIterator = edgeMapping.ForwardIterator();
                        edgeIterator.Reset();
                        while (edgeIterator.MoveNext())
                        {
                            if (edgeIterator.Current is ModelCurve modelCurve)
                                mappedEdges.Add(modelCurve);
                        }
                        if (mappedEdges.Count != points.Count)
                            throw new InvalidOperationException("Revit did not return one native model-curve mapping per roof footprint edge.");

                        foreach (int index in selectedSlopeEdges)
                        {
                            ModelCurve modelCurve = mappedEdges[index];
                            roof.set_DefinesSlope(modelCurve, true);
                            roof.set_SlopeAngle(modelCurve, slopeRatio);
                        }
                        doc.Regenerate();
                        BoundingBoxXYZ? roofBounds = roof.get_BoundingBox(null);
                        if (roofBounds is null ||
                            roofBounds.Max.X <= roofBounds.Min.X ||
                            roofBounds.Max.Y <= roofBounds.Min.Y ||
                            roofBounds.Max.Z <= roofBounds.Min.Z)
                            throw new InvalidOperationException("Revit created a roof without a valid three-dimensional bounding box.");

                        createdIds.Add(roof.UniqueId);
                        break;
                    }
                    case "revit.create_room":
                    {
                        Level level = doc.GetElement(args.GetProperty("level_unique_id").GetString()!) as Level
                            ?? throw new InvalidOperationException("The selected Revit Level no longer exists.");
                        JsonElement locationNode = args.GetProperty("location_mm");
                        if (locationNode.ValueKind != JsonValueKind.Array || locationNode.GetArrayLength() != 2)
                            throw new InvalidOperationException("Revit room location must contain [x,y] millimetre coordinates.");
                        double xMm = locationNode[0].GetDouble();
                        double yMm = locationNode[1].GetDouble();
                        if (new[] { xMm, yMm }.Any(value => double.IsNaN(value) || double.IsInfinity(value) || Math.Abs(value) > 100_000_000))
                            throw new InvalidOperationException("Revit room location contains an invalid coordinate.");
                        string roomName = args.GetProperty("name").GetString() ?? "";
                        string roomNumber = args.GetProperty("number").GetString() ?? "";
                        if (string.IsNullOrWhiteSpace(roomName) || roomName.Length > 100 ||
                            string.IsNullOrWhiteSpace(roomNumber) || roomNumber.Length > 20)
                            throw new InvalidOperationException("Revit room needs a name (1-100 chars) and number (1-20 chars).");
                        Room room = doc.Create.NewRoom(level, new UV(ToInternal(xMm), ToInternal(yMm)))
                            ?? throw new InvalidOperationException("Revit did not create a Room at the requested point.");
                        room.Name = roomName;
                        room.Number = roomNumber;
                        doc.Regenerate();
                        if (room.Area <= 1e-8 || room.Location is not LocationPoint)
                            throw new InvalidOperationException("The requested Revit Room is not enclosed by room-bounding elements at this location.");
                        createdIds.Add(room.UniqueId);
                        break;
                    }
                    case "revit.create_beam":
                    {
                        Level level = doc.GetElement(args.GetProperty("level_unique_id").GetString()!) as Level
                            ?? throw new InvalidOperationException("The selected Revit Level no longer exists.");
                        FamilySymbol symbol = doc.GetElement(args.GetProperty("family_symbol_unique_id").GetString()!) as FamilySymbol
                            ?? throw new InvalidOperationException("The selected Revit structural framing FamilySymbol no longer exists.");
                        if (symbol.Category == null || RevitElementIdCompat.ToInt64(symbol.Category.Id) != (long)(int)BuiltInCategory.OST_StructuralFraming)
                            throw new InvalidOperationException("The selected Revit FamilySymbol is not a Structural Framing type.");
                        JsonElement startNode = args.GetProperty("start_mm");
                        JsonElement endNode = args.GetProperty("end_mm");
                        if (startNode.ValueKind != JsonValueKind.Array || startNode.GetArrayLength() != 2 ||
                            endNode.ValueKind != JsonValueKind.Array || endNode.GetArrayLength() != 2)
                            throw new InvalidOperationException("Revit beam baselines must contain [x,y] millimetre points.");
                        XYZ start = new(ToInternal(startNode[0].GetDouble()), ToInternal(startNode[1].GetDouble()), level.Elevation);
                        XYZ end = new(ToInternal(endNode[0].GetDouble()), ToInternal(endNode[1].GetDouble()), level.Elevation);
                        if (start.DistanceTo(end) < ToInternal(100))
                            throw new InvalidOperationException("A Revit beam baseline must be at least 100 mm long.");
                        if (!symbol.IsActive) symbol.Activate();
                        doc.Regenerate();
                        FamilyInstance beam = doc.Create.NewFamilyInstance(
                            Line.CreateBound(start, end), symbol, level, StructuralType.Beam)
                            ?? throw new InvalidOperationException("Revit did not create the requested structural beam.");
                        doc.Regenerate();
                        if (beam.Location is not LocationCurve beamLocation ||
                            beamLocation.Curve.Length < ToInternal(100))
                            throw new InvalidOperationException("The Revit beam does not have a valid native location curve.");
                        createdIds.Add(beam.UniqueId);
                        break;
                    }
                    case "revit.create_column":
                    {
                        Level level = doc.GetElement(args.GetProperty("level_unique_id").GetString()!) as Level
                            ?? throw new InvalidOperationException("The selected Revit base Level no longer exists.");
                        Level topLevel = doc.GetElement(args.GetProperty("top_level_unique_id").GetString()!) as Level
                            ?? throw new InvalidOperationException("The selected Revit top Level no longer exists.");
                        if (topLevel.Elevation <= level.Elevation + ToInternal(100))
                            throw new InvalidOperationException("A Revit structural column top level must be at least 100 mm above its base level.");
                        FamilySymbol symbol = doc.GetElement(args.GetProperty("family_symbol_unique_id").GetString()!) as FamilySymbol
                            ?? throw new InvalidOperationException("The selected Revit structural column FamilySymbol no longer exists.");
                        if (symbol.Category == null || RevitElementIdCompat.ToInt64(symbol.Category.Id) != (long)(int)BuiltInCategory.OST_StructuralColumns)
                            throw new InvalidOperationException("The selected Revit FamilySymbol is not a Structural Columns type.");
                        JsonElement locationNode = args.GetProperty("location_mm");
                        if (locationNode.ValueKind != JsonValueKind.Array || locationNode.GetArrayLength() != 2)
                            throw new InvalidOperationException("Revit column location must contain [x,y] millimetre coordinates.");
                        double xMm = locationNode[0].GetDouble();
                        double yMm = locationNode[1].GetDouble();
                        if (new[] { xMm, yMm }.Any(value => double.IsNaN(value) || double.IsInfinity(value) || Math.Abs(value) > 100_000_000))
                            throw new InvalidOperationException("Revit column location contains an invalid coordinate.");
                        if (!symbol.IsActive) symbol.Activate();
                        doc.Regenerate();
                        FamilyInstance column = doc.Create.NewFamilyInstance(
                            new XYZ(ToInternal(xMm), ToInternal(yMm), level.Elevation),
                            symbol, level, StructuralType.Column)
                            ?? throw new InvalidOperationException("Revit did not create the requested structural column.");
                        Parameter topConstraint = column.get_Parameter(BuiltInParameter.FAMILY_TOP_LEVEL_PARAM)
                            ?? throw new InvalidOperationException("The selected structural column family exposes no top-level constraint.");
                        if (topConstraint.IsReadOnly || !topConstraint.Set(topLevel.Id))
                            throw new InvalidOperationException("Revit could not set the structural column top-level constraint.");
                        doc.Regenerate();
                        if (column.Location is not LocationPoint)
                            throw new InvalidOperationException("The new Revit structural column has no native point location.");
                        createdIds.Add(column.UniqueId);
                        break;
                    }
                    case "revit.create_level":
                    {
                        string name = args.GetProperty("name").GetString() ?? "";
                        if (string.IsNullOrWhiteSpace(name) || name.Length > 100)
                            throw new InvalidOperationException("A Revit Level name between 1 and 100 characters is required.");
                        if (new FilteredElementCollector(doc).OfClass(typeof(Level)).Cast<Level>()
                            .Any(level => string.Equals(level.Name, name, StringComparison.OrdinalIgnoreCase)))
                            throw new InvalidOperationException("A Revit Level with that name already exists.");
                        double elevation = ToInternal(args.GetProperty("elevation_mm").GetDouble());
                        Level level = Level.Create(doc, elevation);
                        level.Name = name;
                        doc.Regenerate();
                        createdIds.Add(level.UniqueId);
                        break;
                    }
                    case "revit.create_grid":
                    {
                        string name = args.GetProperty("name").GetString() ?? "";
                        if (string.IsNullOrWhiteSpace(name) || name.Length > 100)
                            throw new InvalidOperationException("A Revit Grid name between 1 and 100 characters is required.");
                        if (new FilteredElementCollector(doc).OfClass(typeof(Grid)).Cast<Grid>()
                            .Any(grid => string.Equals(grid.Name, name, StringComparison.OrdinalIgnoreCase)))
                            throw new InvalidOperationException("A Revit Grid with that name already exists.");
                        JsonElement startNode = args.GetProperty("start_mm");
                        JsonElement endNode = args.GetProperty("end_mm");
                        if (startNode.ValueKind != JsonValueKind.Array || startNode.GetArrayLength() != 2 ||
                            endNode.ValueKind != JsonValueKind.Array || endNode.GetArrayLength() != 2)
                            throw new InvalidOperationException("Revit Grid baselines must contain [x,y] millimetre points.");
                        XYZ start = new(ToInternal(startNode[0].GetDouble()), ToInternal(startNode[1].GetDouble()), 0);
                        XYZ end = new(ToInternal(endNode[0].GetDouble()), ToInternal(endNode[1].GetDouble()), 0);
                        if (start.DistanceTo(end) < ToInternal(10))
                            throw new InvalidOperationException("A Revit Grid baseline must be at least 10 mm long.");
                        Grid grid = Grid.Create(doc, Line.CreateBound(start, end));
                        grid.Name = name;
                        createdIds.Add(grid.UniqueId);
                        break;
                    }
                    case "revit.move_element":
                    {
                        string uniqueId = args.GetProperty("unique_id").GetString()!;
                        Element element = doc.GetElement(uniqueId)
                            ?? throw new InvalidOperationException("The Revit element no longer exists: " + uniqueId);
                        JsonElement delta = args.GetProperty("displacement_mm");
                        XYZ move = new(ToInternal(delta[0].GetDouble()), ToInternal(delta[1].GetDouble()), ToInternal(delta[2].GetDouble()));
                        ElementTransformUtils.MoveElement(doc, element.Id, move);
                        modifiedIds.Add(uniqueId);
                        break;
                    }
                    case "revit.copy_element":
                    {
                        string uniqueId = args.GetProperty("unique_id").GetString()!;
                        Element source = doc.GetElement(uniqueId)
                            ?? throw new InvalidOperationException("The Revit element no longer exists: " + uniqueId);
                        JsonElement delta = args.GetProperty("displacement_mm");
                        if (delta.ValueKind != JsonValueKind.Array || delta.GetArrayLength() != 3)
                            throw new InvalidOperationException("Revit copy displacement must contain [x,y,z] millimetres.");
                        XYZ move = new(ToInternal(delta[0].GetDouble()), ToInternal(delta[1].GetDouble()), ToInternal(delta[2].GetDouble()));
                        ICollection<ElementId> copied = ElementTransformUtils.CopyElement(doc, source.Id, move);
                        if (copied.Count == 0)
                            throw new InvalidOperationException("Revit returned no elements for the copy operation.");
                        foreach (ElementId id in copied)
                        {
                            Element? copy = doc.GetElement(id);
                            if (copy == null) throw new InvalidOperationException("A copied Revit element could not be resolved.");
                            createdIds.Add(copy.UniqueId);
                        }
                        break;
                    }
                    case "revit.delete_element":
                    {
                        string uniqueId = args.GetProperty("unique_id").GetString()!;
                        Element element = doc.GetElement(uniqueId)
                            ?? throw new InvalidOperationException("The Revit element no longer exists: " + uniqueId);
                        doc.Delete(element.Id);
                        deletedIds.Add(uniqueId);
                        break;
                    }
                    case "revit.set_parameter":
                    {
                        string uniqueId = args.GetProperty("unique_id").GetString()!;
                        Element element = doc.GetElement(uniqueId)
                            ?? throw new InvalidOperationException("The Revit element no longer exists: " + uniqueId);
                        if (element is ElementType)
                            throw new InvalidOperationException("This operation changes instance parameters only; type-wide edits require a separate explicit request.");
                        string parameterName = args.GetProperty("parameter_name").GetString() ?? "";
                        string valueText = args.GetProperty("value_text").GetString() ?? "";
                        if (string.IsNullOrWhiteSpace(parameterName) || parameterName.Length > 160 ||
                            valueText.Length > 1000)
                            throw new InvalidOperationException("The parameter name or value is invalid.");
                        IList<Parameter> matches = element.GetParameters(parameterName);
                        if (matches.Count != 1)
                            throw new InvalidOperationException(matches.Count == 0
                                ? "The element has no instance parameter named '" + parameterName + "'."
                                : "The instance parameter name is ambiguous; NextAI needs a unique parameter identity.");
                        Parameter parameter = matches[0];
                        if (parameter.IsReadOnly)
                            throw new InvalidOperationException("The requested Revit parameter is read-only.");
                        bool success;
                        switch (parameter.StorageType)
                        {
                            case StorageType.String:
                                success = parameter.Set(valueText);
                                break;
                            case StorageType.Integer:
                                if (bool.TryParse(valueText, out bool booleanValue))
                                    success = parameter.Set(booleanValue ? 1 : 0);
                                else if (int.TryParse(valueText, System.Globalization.NumberStyles.Integer,
                                    System.Globalization.CultureInfo.InvariantCulture, out int integerValue))
                                    success = parameter.Set(integerValue);
                                else
                                    throw new InvalidOperationException("This Revit integer parameter requires a whole number or true/false.");
                                break;
                            case StorageType.Double:
                                success = parameter.SetValueString(valueText);
                                break;
                            case StorageType.ElementId:
                                Element? referenced = doc.GetElement(valueText);
                                if (referenced == null)
                                    throw new InvalidOperationException("The ElementId parameter value must identify an existing Revit element by UniqueId.");
                                success = parameter.Set(referenced.Id);
                                break;
                            default:
                                throw new InvalidOperationException("The requested Revit parameter has an unsupported storage type.");
                        }
                        if (!success)
                            throw new InvalidOperationException("Revit rejected the value for parameter '" + parameterName + "'.");
                        modifiedIds.Add(uniqueId);
                        break;
                    }
                    case "revit.place_door":
                    case "revit.place_window":
                    {
                        string symbolId = args.GetProperty("family_symbol_unique_id").GetString()!;
                        string wallId = args.GetProperty("host_wall_unique_id").GetString()!;
                        FamilySymbol symbol = doc.GetElement(symbolId) as FamilySymbol
                            ?? throw new InvalidOperationException("The selected Revit family type is no longer loaded.");
                        Wall host = doc.GetElement(wallId) as Wall
                            ?? throw new InvalidOperationException("The requested host is no longer a Revit Wall.");
                        bool isDoor = tool == "revit.place_door";
                        int expectedCategory = (int)(isDoor ? BuiltInCategory.OST_Doors : BuiltInCategory.OST_Windows);
                        if (symbol.Category == null || RevitElementIdCompat.ToInt64(symbol.Category.Id) != expectedCategory)
                            throw new InvalidOperationException("The selected FamilySymbol is not in the required native " + (isDoor ? "door" : "window") + " category.");
                        if (host.Location is not LocationCurve hostLocation)
                            throw new InvalidOperationException("The selected host wall has no editable location curve.");
                        double length = hostLocation.Curve.Length;
                        double offset = ToInternal(args.GetProperty("offset_mm").GetDouble());
                        if (offset < 0 || offset > length)
                            throw new InvalidOperationException("The requested opening offset lies outside the host wall.");
                        double normalized = length <= 1e-9 ? 0 : offset / length;
                        XYZ insert = hostLocation.Curve.Evaluate(normalized, true);
                        if (!isDoor)
                        {
                            double sillMm = args.TryGetProperty("sill_height_mm", out JsonElement sill) ? sill.GetDouble() : 900;
                            insert = insert + XYZ.BasisZ * ToInternal(sillMm);
                        }
                        if (!symbol.IsActive)
                        {
                            symbol.Activate();
                            doc.Regenerate();
                        }
                        FamilyInstance instance = doc.Create.NewFamilyInstance(insert, symbol, host, StructuralType.NonStructural);
                        doc.Regenerate();
                        if (instance.Host == null || instance.Host.Id != host.Id)
                            throw new InvalidOperationException("Revit created the family instance without preserving the requested wall host.");
                        createdIds.Add(instance.UniqueId);
                        break;
                    }
                    default:
                        throw new InvalidOperationException("Revit does not implement the requested typed action: " + tool);
                }
            }

            doc.Regenerate();
            foreach (string id in createdIds)
            {
                Element? element = doc.GetElement(id);
                if (element is null)
                    throw new InvalidOperationException("A newly created Revit element could not be re-read from the active project: " + id);
                if (element is FamilyInstance family && family.Host is null)
                    throw new InvalidOperationException("A newly placed Revit family instance lost its required host: " + id);
            }
            if (transaction.Commit() != TransactionStatus.Committed)
                throw new InvalidOperationException("Revit did not commit the approved native operator transaction.");
        }
        catch
        {
            if (transaction.GetStatus() == TransactionStatus.Started)
                transaction.RollBack();
            throw;
        }
        try { RevitWorkspaceObserver.PublishCurrentNow(uiapp, expectedVersion); } catch { }
        var receipt = new Dictionary<string, object>
        {
            ["status"] = "executed",
            ["host_id"] = "revit",
            ["document_id"] = documentId,
            ["goal"] = root.GetProperty("goal").GetString() ?? "",
            ["executed_tools"] = operationNames,
            ["created_unique_ids"] = createdIds,
            ["modified_unique_ids"] = modifiedIds,
            ["deleted_unique_ids"] = deletedIds,
            ["transaction"] = "committed",
            ["save_reopen"] = "not_performed",
            ["model_revision_hash_before_execution"] = expectedRevision
        };
        try
        {
            string? afterWorkspaceJson = LiveWorkspaceClient.ReadWorkspaceJsonAsync("revit", expectedVersion)
                .GetAwaiter().GetResult();
            if (!string.IsNullOrWhiteSpace(afterWorkspaceJson))
            {
                string? traceId = NativeOperatorTraceRecorder.TryRecordSuccessfulExecution(
                    "revit", expectedVersion, documentId, planJson,
                    latestWorkspaceJson, receipt, afterWorkspaceJson);
                if (!string.IsNullOrWhiteSpace(traceId))
                    receipt["training_trace_capture_id"] = traceId;
                else
                    receipt["training_trace_capture_status"] = "not_captured_post_action_observation_or_validation_unavailable";
            }
            else
            {
                NativeOperatorTraceRecorder.DiscardPendingOneShotCapture("revit");
                receipt["training_trace_capture_status"] = "not_captured_post_action_workspace_unavailable";
            }
        }
        catch { /* Optional local training capture must never break Revit. */ }
        return receipt;
    }


    /// <summary>
    /// Creates one native straight Revit stair between two real Levels.
    /// This first typed operation does not claim dog-leg/open-well turns, a landing,
    /// railings or a slab opening.
    /// </summary>
    private static IReadOnlyDictionary<string, object> ExecuteStraightStair(
        UIApplication uiapp, Document doc, JsonElement args, string planJson,
        string beforeWorkspaceJson, string expectedVersion, string expectedRevision,
        string documentId, string goal)
    {
        Level baseLevel = doc.GetElement(args.GetProperty("base_level_unique_id").GetString()!) as Level
            ?? throw new InvalidOperationException("The selected Revit base Level no longer exists.");
        Level topLevel = doc.GetElement(args.GetProperty("top_level_unique_id").GetString()!) as Level
            ?? throw new InvalidOperationException("The selected Revit top Level no longer exists.");
        StairsType stairType = doc.GetElement(args.GetProperty("stair_type_unique_id").GetString()!) as StairsType
            ?? throw new InvalidOperationException("The selected Revit StairsType is no longer loaded.");

        if (topLevel.Elevation <= baseLevel.Elevation + ToInternal(10))
            throw new InvalidOperationException("The selected Revit top Level must be at least 10 mm above its base Level.");
        double requestedWidthMm = args.GetProperty("run_width_mm").GetDouble();
        int desiredRisers = args.GetProperty("desired_risers").GetInt32();
        if (desiredRisers < 2 || desiredRisers > 100)
            throw new InvalidOperationException("A Revit stair requires between 2 and 100 desired risers.");
        if (double.IsNaN(requestedWidthMm) || double.IsInfinity(requestedWidthMm) || requestedWidthMm <= 0)
            throw new InvalidOperationException("The requested Revit stair run width must be finite and positive.");
        if (stairType.MinRunWidth <= 0 || stairType.MinTreadDepth <= 0 || stairType.MaxRiserHeight <= 0)
            throw new InvalidOperationException("The selected Revit StairsType has invalid width, tread or riser limits.");

        double requestedWidth = ToInternal(requestedWidthMm);
        if (requestedWidth + ToInternal(0.5) < stairType.MinRunWidth)
            throw new InvalidOperationException("The requested stair run width is below the selected StairsType minimum.");
        double totalRise = topLevel.Elevation - baseLevel.Elevation;
        if (totalRise / desiredRisers > stairType.MaxRiserHeight + ToInternal(0.5))
            throw new InvalidOperationException("The requested riser count exceeds the selected StairsType maximum riser height.");

        JsonElement startNode = args.GetProperty("path_start_mm");
        JsonElement endNode = args.GetProperty("path_end_mm");
        XYZ start = new(ToInternal(startNode[0].GetDouble()), ToInternal(startNode[1].GetDouble()), baseLevel.Elevation);
        XYZ end = new(ToInternal(endNode[0].GetDouble()), ToInternal(endNode[1].GetDouble()), baseLevel.Elevation);
        double expectedPathLength = (desiredRisers - 1) * stairType.MinTreadDepth;
        if (start.DistanceTo(end) < ToInternal(10) ||
            Math.Abs(start.DistanceTo(end) - expectedPathLength) > ToInternal(2))
            throw new InvalidOperationException(
                "The Revit straight stair path length must equal (desired_risers - 1) multiplied by the selected type's minimum tread depth.");

        string stairUniqueId = "";
        string runUniqueId = "";
        int actualRisers = 0;
        int actualTreads = 0;
        double actualRiserHeightMm = 0;
        double actualTreadDepthMm = 0;
        double actualRunWidthMm = 0;

        using StairsEditScope editScope = new(doc, "NextAI approved native straight stair");
        try
        {
            ElementId stairsId = editScope.Start(baseLevel.Id, topLevel.Id);
            Stairs stairs = doc.GetElement(stairsId) as Stairs
                ?? throw new InvalidOperationException("Revit did not create a native Stairs element.");
            if (!stairs.IsValidType(stairType.Id))
                throw new InvalidOperationException("The selected StairsType is not valid for this Revit Stairs element.");

            using (Transaction transaction = new(doc, "Create and verify native stair run"))
            {
                if (transaction.Start() != TransactionStatus.Started)
                    throw new InvalidOperationException("Revit did not start the native stair component transaction.");
                try
                {
                    stairs = doc.GetElement(stairsId) as Stairs
                        ?? throw new InvalidOperationException("The Revit Stairs element disappeared after creation.");
                    stairs.ChangeTypeId(stairType.Id);
                    stairs = doc.GetElement(stairsId) as Stairs
                        ?? throw new InvalidOperationException("The Revit Stairs element disappeared after type assignment.");
                    stairs.DesiredRisersNumber = desiredRisers;
                    doc.Regenerate();

                    StairsRun run = StairsRun.CreateStraightRun(
                        doc, stairsId, Line.CreateBound(start, end), StairsRunJustification.Center);
                    run.ActualRunWidth = requestedWidth;
                    doc.Regenerate();

                    stairs = doc.GetElement(stairsId) as Stairs
                        ?? throw new InvalidOperationException("Revit could not re-read the native Stairs element.");
                    run = doc.GetElement(run.Id) as StairsRun
                        ?? throw new InvalidOperationException("Revit could not re-read the native StairsRun.");

                    actualRisers = stairs.ActualRisersNumber;
                    actualTreads = stairs.ActualTreadsNumber;
                    actualRiserHeightMm = UnitUtils.ConvertFromInternalUnits(stairs.ActualRiserHeight, UnitTypeId.Millimeters);
                    actualTreadDepthMm = UnitUtils.ConvertFromInternalUnits(stairs.ActualTreadDepth, UnitTypeId.Millimeters);
                    actualRunWidthMm = UnitUtils.ConvertFromInternalUnits(run.ActualRunWidth, UnitTypeId.Millimeters);

                    if (stairs.GetStairsRuns().Count != 1 || actualRisers != desiredRisers)
                        throw new InvalidOperationException("Revit generated a different stair run or riser count than requested.");
                    if (Math.Abs(stairs.BaseElevation - baseLevel.Elevation) > ToInternal(1) ||
                        Math.Abs(stairs.TopElevation - topLevel.Elevation) > ToInternal(1))
                        throw new InvalidOperationException("The Revit stair does not span the selected base and top Levels.");
                    if (stairs.ActualRiserHeight > stairType.MaxRiserHeight + ToInternal(0.5) ||
                        stairs.ActualTreadDepth < stairType.MinTreadDepth - ToInternal(0.5) ||
                        run.ActualRunWidth < stairType.MinRunWidth - ToInternal(0.5) ||
                        Math.Abs(run.ActualRunWidth - requestedWidth) > ToInternal(1))
                        throw new InvalidOperationException("The generated Revit stair failed riser, tread or run-width verification.");

                    BoundingBoxXYZ? bounds = stairs.get_BoundingBox(null);
                    if (bounds is null ||
                        bounds.Max.Z - bounds.Min.Z < totalRise - ToInternal(5) ||
                        bounds.Max.X - bounds.Min.X <= 0 ||
                        bounds.Max.Y - bounds.Min.Y <= 0)
                        throw new InvalidOperationException("The native Revit stair has no valid three-dimensional bounding geometry.");

                    stairUniqueId = stairs.UniqueId;
                    runUniqueId = run.UniqueId;
                    if (transaction.Commit() != TransactionStatus.Committed)
                        throw new InvalidOperationException("Revit did not commit the native stair run transaction.");
                }
                catch
                {
                    if (transaction.GetStatus() == TransactionStatus.Started) transaction.RollBack();
                    throw;
                }
            }
            editScope.Commit(new NextAIFailuresPreprocessor());
        }
        catch
        {
            if (editScope.IsActive) editScope.Cancel();
            throw;
        }

        var receipt = new Dictionary<string, object>
        {
            ["status"] = "executed",
            ["host_id"] = "revit",
            ["document_id"] = documentId,
            ["goal"] = goal,
            ["executed_tools"] = new[] { "revit.create_stair" },
            ["created_unique_ids"] = new[] { stairUniqueId, runUniqueId },
            ["modified_unique_ids"] = Array.Empty<string>(),
            ["deleted_unique_ids"] = Array.Empty<string>(),
            ["transaction"] = "stairs_edit_scope_committed_single_undo_item",
            ["save_reopen"] = "not_performed",
            ["model_revision_hash_before_execution"] = expectedRevision,
            ["stair_verification"] = new Dictionary<string, object>
            {
                ["base_level"] = baseLevel.Name,
                ["top_level"] = topLevel.Name,
                ["stair_type"] = stairType.Name,
                ["desired_risers"] = desiredRisers,
                ["actual_risers"] = actualRisers,
                ["actual_treads"] = actualTreads,
                ["actual_riser_height_mm"] = actualRiserHeightMm,
                ["actual_tread_depth_mm"] = actualTreadDepthMm,
                ["actual_run_width_mm"] = actualRunWidthMm,
                ["native_3d_bounds_verified"] = true,
                ["single_straight_run_only"] = true,
                ["landing_created"] = false,
                ["slab_opening_created"] = false
            }
        };

        try
        {
            RevitWorkspaceObserver.PublishCurrentNow(uiapp, expectedVersion);
            string? afterWorkspaceJson = LiveWorkspaceClient.ReadWorkspaceJsonAsync("revit", expectedVersion)
                .GetAwaiter().GetResult();
            if (!string.IsNullOrWhiteSpace(afterWorkspaceJson))
            {
                string? traceId = NativeOperatorTraceRecorder.TryRecordSuccessfulExecution(
                    "revit", expectedVersion, documentId, planJson,
                    beforeWorkspaceJson, receipt, afterWorkspaceJson);
                if (!string.IsNullOrWhiteSpace(traceId))
                    receipt["training_trace_capture_id"] = traceId;
                else
                    receipt["training_trace_capture_status"] = "not_captured_user_opt_in_or_validation_unavailable";
            }
            else
            {
                NativeOperatorTraceRecorder.DiscardPendingOneShotCapture("revit");
                receipt["training_trace_capture_status"] = "not_captured_post_action_workspace_unavailable";
            }
        }
        catch
        {
            receipt["training_trace_capture_status"] = "not_captured_post_action_observation_failed";
        }
        return receipt;
    }


    private static CurveArray ToCurveArray(CurveLoop loop)
    {
        var curves = new CurveArray();
        foreach (Curve curve in loop)
            curves.Append(curve);
        return curves;
    }

    private static void ValidateSimpleBoundary(IReadOnlyList<(double X, double Y)> points)
    {
        if (points.Count < 3)
            throw new InvalidOperationException("A planar boundary requires at least three vertices.");

        static double Cross((double X, double Y) a, (double X, double Y) b, (double X, double Y) c)
            => (b.X - a.X) * (c.Y - a.Y) - (b.Y - a.Y) * (c.X - a.X);

        static bool OnSegment((double X, double Y) a, (double X, double Y) b, (double X, double Y) p)
            => p.X >= Math.Min(a.X, b.X) - 1e-7 && p.X <= Math.Max(a.X, b.X) + 1e-7 &&
               p.Y >= Math.Min(a.Y, b.Y) - 1e-7 && p.Y <= Math.Max(a.Y, b.Y) + 1e-7;

        static bool Intersects((double X, double Y) a, (double X, double Y) b,
                               (double X, double Y) c, (double X, double Y) d)
        {
            const double epsilon = 1e-7;
            double abC = Cross(a, b, c);
            double abD = Cross(a, b, d);
            double cdA = Cross(c, d, a);
            double cdB = Cross(c, d, b);
            if (((abC > epsilon && abD < -epsilon) || (abC < -epsilon && abD > epsilon)) &&
                ((cdA > epsilon && cdB < -epsilon) || (cdA < -epsilon && cdB > epsilon)))
                return true;
            return (Math.Abs(abC) <= epsilon && OnSegment(a, b, c)) ||
                   (Math.Abs(abD) <= epsilon && OnSegment(a, b, d)) ||
                   (Math.Abs(cdA) <= epsilon && OnSegment(c, d, a)) ||
                   (Math.Abs(cdB) <= epsilon && OnSegment(c, d, b));
        }

        int count = points.Count;
        for (int first = 0; first < count; first++)
        {
            var a = points[first];
            var b = points[(first + 1) % count];
            for (int second = first + 1; second < count; second++)
            {
                // Adjacent boundary segments meet by design.
                if (second == (first + 1) % count || first == (second + 1) % count)
                    continue;
                var c = points[second];
                var d = points[(second + 1) % count];
                if (Intersects(a, b, c, d))
                    throw new InvalidOperationException(
                        "Revit boundary self-intersects or overlaps; provide a simple closed horizontal profile.");
            }
        }
    }

    private static double ToInternal(double millimetres) =>
        UnitUtils.ConvertToInternalUnits(millimetres, UnitTypeId.Millimeters);
}
