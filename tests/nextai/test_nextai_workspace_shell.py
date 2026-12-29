from __future__ import annotations

from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[2]
XAML = ROOT / "apps" / "NextAI.Desktop" / "MainWindow.xaml"
CODEBEHIND = ROOT / "apps" / "NextAI.Desktop" / "MainWindow.xaml.cs"
DESIGNER = ROOT / "adapters" / "dotnet-workspace" / "NextAI.DotNetWorkspace" / "NextAIDesignerControl.cs"


class NextAIWorkspaceShellTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.xaml = XAML.read_text(encoding="utf-8")
        cls.codebehind = CODEBEHIND.read_text(encoding="utf-8")
        cls.designer = DESIGNER.read_text(encoding="utf-8")

    def test_workspace_has_dark_three_panel_cad_bim_layout(self):
        self.assertIn('Title="NextAI Workspace"', self.xaml)
        self.assertIn('Background="#090D13"', self.xaml)
        self.assertIn('ColumnDefinition Width="238"', self.xaml)
        self.assertIn('ColumnDefinition Width="410"', self.xaml)
        self.assertIn('x:Name="AssistantSurface"', self.xaml)
        self.assertIn('x:Name="NativeToolsList"', self.xaml)
        self.assertIn('Header="Native Tools"', self.xaml)

    def test_existing_connector_and_operator_controls_are_preserved(self):
        for name in (
            "HostSelector",
            "ModelState",
            "HostState",
            "InstallConnectorsButton",
            "VerifyBIMCraftReopenButton",
            "AssistantSurface",
        ):
            self.assertIn('x:Name="' + name + '"', self.xaml)
        self.assertIn("InstallConnectors_Click", self.xaml)
        self.assertIn("VerifyBIMCraftReopen_Click", self.xaml)
        self.assertIn("HostSelector_SelectionChanged", self.xaml)
        self.assertIn("workspaceMode: true", self.codebehind)

    def test_viewport_does_not_claim_fake_or_live_model_geometry(self):
        self.assertIn("LIVE VIEWPORT BINDING", self.xaml)
        self.assertIn("NOT CONNECTED IN THIS BUILD", self.xaml)
        self.assertIn("source of truth", self.xaml.lower())
        self.assertIn("will not draw a pretend replacement", self.xaml)

    def test_native_tools_are_read_only_catalogue_entries(self):
        self.assertIn("RefreshWorkspaceContext(host, status)", self.codebehind)
        self.assertIn("CaptureNativeUiCatalog()", self.codebehind)
        self.assertIn("available_native_tools", self.codebehind)
        self.assertIn("NativeToolsList.ItemsSource", self.codebehind)
        self.assertIn("read-only capabilities discovered", self.xaml.lower())
        self.assertNotIn("RunActionFromNativeToolDrawer", self.codebehind)

    def test_designer_control_supports_responsive_dark_workspace_mode(self):
        self.assertIn("bool workspaceMode = false", self.designer)
        self.assertIn("workspaceMode ? double.NaN : 356", self.designer)
        self.assertIn("Color.FromRgb(14, 22, 31)", self.designer)

    def test_drawing_input_accepts_complete_coordinated_mep_sheet_bundle(self):
        self.assertIn("MaxDrawingSheetsPerRequest = 8", self.designer)
        self.assertIn("no more than eight drawing sheets", self.designer)
        self.assertIn("electrical devices and circuits", self.designer)
        self.assertIn("HVAC equipment and routes", self.designer)
        self.assertIn("plumbing fixtures and pipe routes", self.designer)
        self.assertIn("not connected Pipe, Duct, CableTray or Conduit systems", self.designer)
        self.assertIn("workspaceMode ? double.NaN : 356", self.designer)


if __name__ == "__main__":
    unittest.main()
