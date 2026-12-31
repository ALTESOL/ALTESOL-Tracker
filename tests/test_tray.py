import queue
import unittest
from unittest.mock import Mock, patch

from main import Application


class TrayTests(unittest.TestCase):
    def setUp(self):
        self.app = Application.__new__(Application)
        self.app.root = Mock()
        self.app.tray = Mock()
        self.app.tray_ready = True
        self.app.closed = False
        self.app.demo = False
        self.app.messages = queue.Queue()
        self.app.quit = Mock()
        self.app.show = Mock()
        self.app.toggle_pause = Mock()

    def test_close_hides_without_stopping(self):
        self.app.close_window()
        self.app.root.withdraw.assert_called_once()
        self.app.quit.assert_not_called()

    def test_starting_tray_minimizes_until_ready(self):
        self.app.tray_ready = False
        self.app.close_window()
        self.app.root.withdraw.assert_not_called()
        self.app.root.iconify.assert_called_once()
        self.app.root.state.return_value = "iconic"
        self.app.messages.put("tray_ready")
        self.app.handle_messages()
        self.assertTrue(self.app.tray_ready)
        self.app.root.withdraw.assert_called_once()
        self.app.quit.assert_not_called()

    def test_tray_failure_restores_window(self):
        self.app.messages.put("tray_failed")
        self.app.handle_messages()
        self.assertIsNone(self.app.tray)
        self.assertFalse(self.app.tray_ready)
        self.app.show.assert_called_once()
        self.app.quit.assert_not_called()

    def test_tray_can_restore_pause_and_quit(self):
        for action in ("show", "pause", "quit"):
            self.app.messages.put(action)
        self.app.handle_messages()
        self.app.show.assert_called_once()
        self.app.toggle_pause.assert_called_once()
        self.app.quit.assert_called_once()

    @patch("main.messagebox.askyesno", return_value=False)
    def test_unavailable_tray_does_not_quit_without_consent(self, confirm):
        self.app.tray = None
        self.app.tray_ready = False
        self.app.close_window()
        confirm.assert_called_once()
        self.app.quit.assert_not_called()
        confirm.return_value = True
        self.app.close_window()
        self.app.quit.assert_called_once()

    def test_hidden_widget_still_tracks(self):
        self.app.root.state.return_value = "withdrawn"
        self.app.engine = Mock()
        self.app.probe = Mock()
        self.app.status = "active"
        self.app.snapshot = None
        self.app.tick()
        self.app.engine.tick.assert_called_once_with(self.app.probe.poll.return_value)
        self.app.root.after.assert_called_once_with(1000, self.app.tick)

    def test_demo_can_close(self):
        self.app.demo = True
        self.app.close_window()
        self.app.quit.assert_called_once()


if __name__ == "__main__":
    unittest.main()
