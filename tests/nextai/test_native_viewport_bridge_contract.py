from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[2]


def source(path: str) -> str:
    return (ROOT / path).read_text(encoding="utf-8")


class NativeViewportBridgeContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.host = source("apps/NextAI.Desktop/NativeViewportHwndHost.cs")
        cls.workspace = source("apps/NextAI.Desktop/MainWindow.xaml.cs")
        cls.shell = source("apps/NextAI.Desktop/MainWindow.xaml")
        cls.store = source("adapters/dotnet-workspace/NextAI.DotNetWorkspace/HostHandoffStore.cs")
        cls.python_handoff = source("adapters/universal-host/host_handoff.py")
        cls.freecad = source("adapters/freecad/NextAIWorkbench/nextai_panel.py")
        cls.autocad = source("adapters/autocad/NextAI.AutoCAD/NativeViewportWindowLocator.cs")
        cls.revit = source("adapters/revit/NextAI.Revit/NativeViewportWindowLocator.cs")
        cls.revit_app = source("adapters/revit/NextAI.Revit/NextAIApplication.cs")

    def test_wpf_surface_is_black_and_only_filled_by_verified_host_child(self):
        self.assertIn('Background="#000000"', self.shell)
        self.assertIn('x:Name="NativeViewportControl"', self.shell)
        self.assertIn('x:Name="ViewportPlaceholder"', self.shell)
        self.assertIn("TryReadNativeViewportDescriptor", self.workspace)
        self.assertIn('kind != "viewport_child"', self.workspace)
        self.assertIn("document != expectedDocumentId", self.workspace)
        self.assertIn("session != heartbeatSession", self.workspace)
        self.assertIn("!verified || !visible", self.workspace)

    def test_wpf_reparents_only_the_verified_child_and_restores_original_parent(self):
        self.assertIn("GetWindowThreadProcessId(_viewportWindow", self.host)
        self.assertIn("ownerProcessId != _expectedProcessId", self.host)
        self.assertIn("SetParent(_viewportWindow, _containerWindow)", self.host)
        self.assertIn("SetParent(_viewportWindow, _originalParent)", self.host)
        self.assertIn("SetWindowLongPtr(_viewportWindow, GwlStyle, _originalStyle)", self.host)
        self.assertIn("DestroyWindow(_containerWindow)", self.host)
        self.assertNotIn("Application.MainWindow", self.host)

    def test_dotnet_heartbeat_rejects_top_level_or_foreign_process_windows(self):
        self.assertIn('windowKind != "viewport_child"', self.store)
        self.assertIn("processId == (uint)Process.GetCurrentProcess().Id", self.store)
        self.assertIn("viewportDocumentId != (documentId ?? \"\")", self.store)
        self.assertIn("viewportSession != resolvedSessionId", self.store)
        self.assertIn("native_viewport = connected ? nativeViewport : null", self.store)

    def test_python_handoff_enforces_same_viewport_identity(self):
        self.assertIn('native_viewport.get("window_kind") != "viewport_child"', self.python_handoff)
        self.assertIn('native_viewport.get("is_verified_viewport") is not True', self.python_handoff)
        self.assertIn('native_viewport.get("process_id") != os.getpid()', self.python_handoff)
        self.assertIn('"native_viewport": dict(native_viewport)', self.python_handoff)

    def test_freecad_publishes_only_active_document_mdi_widget(self):
        self.assertIn("Gui.activeDocument()", self.freecad)
        self.assertIn("mdi_area.activeSubWindow()", self.freecad)
        self.assertIn("active_subwindow.widget()", self.freecad)
        self.assertIn("owner_pid.value != os.getpid()", self.freecad)
        self.assertIn('"verification_source": "active_freecad_document_mdi_widget"', self.freecad)

    def test_autocad_uses_document_view_export_and_checks_active_document_window(self):
        self.assertIn('GetProcAddress(coreModule, "adsw_acadDocWnd")', self.autocad)
        self.assertIn("IsChild(mainWindow, viewWindow)", self.autocad)
        self.assertIn("IsChild(documentWindow, viewWindow)", self.autocad)
        self.assertIn("ownerProcessId != (uint)Process.GetCurrentProcess().Id", self.autocad)
        self.assertIn('window_kind = "viewport_child"', self.autocad)

    def test_revit_matches_active_uiview_bounds_and_requires_unique_child(self):
        self.assertIn("matches.Count != 1", self.revit)
        self.assertIn("activeViewBounds", self.revit)
        self.assertIn("EnumChildWindows(mainWindowHandle", self.revit)
        self.assertIn("GetWindowThreadProcessId(window", self.revit)
        self.assertIn("GetOpenUIViews()", self.revit_app)
        self.assertIn("uiView.GetWindowRectangle()", self.revit_app)
        self.assertIn("nativeViewport: NextAIEventHandler.CaptureNativeViewportStatus()", self.revit_app)

    def test_bimcraft_is_not_misrepresented_as_a_live_viewport_provider(self):
        self.assertNotIn("nativeViewport:", source("apps/NextAI.Desktop/BIMCraftMcpService.cs"))
        self.assertIn("The black surface will remain empty", self.workspace)


if __name__ == "__main__":
    unittest.main(verbosity=2)
