import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import vs_start as vs


class VisualStudioStart(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.target = self.root / "Demo.sln"
        self.target.write_text('Project("guid") = "Host", "Host.csproj", "id"')
        (self.root / "Host.csproj").write_text("<AssemblyName>Example</AssemblyName>")
        self.dte = Mock()
        self.dte.Debugger.CurrentMode = 1
        self.dte.Solution.SolutionBuild.BuildState = 3
        self.launch = Mock()
        self.rows = []
        self.enterContext(patch.object(vs, "snapshot", return_value=self.rows))
        self.find = self.enterContext(patch.object(vs, "find_instance", return_value=self.dte))
        self.enterContext(patch.object(vs.threading, "Thread"))
        self.enterContext(patch.dict(vs._pending, {}, clear=True))

    def start(self):
        return vs.start(self.target, self.launch)

    def test_reuse(self):
        self.start()
        self.start()
        self.launch.assert_not_called()
        self.dte.ExecuteCommand.assert_called_once_with("Debug.StartWithoutDebugging", "")

    def test_new_window_and_double_click(self):
        self.find.return_value = None
        self.start()
        self.start()
        self.launch.assert_called_once()

    def test_busy(self):
        self.dte.Debugger.CurrentMode = 3
        self.assertIn("调试", self.start())
        self.dte.Debugger.CurrentMode = 1
        self.dte.Solution.SolutionBuild.BuildState = 2
        self.assertIn("编译", self.start())
        self.dte.ExecuteCommand.assert_not_called()
        self.launch.assert_not_called()

    def test_process_identity(self):
        for row in [
            dict(exe=str(self.root / "bin/Debug/Example.exe")),
            dict(name="dotnet.exe", cmdline=["dotnet", str(self.root / "bin/Debug/Example.dll")]),
            dict(name="iisexpress.exe", cmdline=["iisexpress", "/config:" + str(self.root / ".vs/config/applicationhost.config"), "/site:Host"]),
        ]:
            self.rows[:] = [row]
            self.assertIn("已在运行", self.start())
        self.dte.ExecuteCommand.assert_not_called()
        self.rows[:] = [dict(exe=str(self.root / "other/bin/Debug/Example.exe"))]
        self.start()
        self.dte.ExecuteCommand.assert_called_once()

    def test_retry_on_error(self):
        self.find.side_effect = RuntimeError("busy")
        with self.assertRaises(RuntimeError):
            self.start()
        self.find.side_effect = None
        self.start()
        self.dte.ExecuteCommand.assert_called_once()
