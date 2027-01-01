import io
import unittest
from unittest.mock import Mock, call, patch

from PIL import Image

from features import vision


class CaptureTest(unittest.TestCase):
    def capture(self, size, monitor=(0, 0, 100, 100)):
        with patch.object(vision, "_active_monitor", return_value=monitor), \
                patch("PIL.ImageGrab.grab", return_value=Image.new("RGB", size, "navy")) as grab, \
                patch("builtins.open", side_effect=AssertionError("wrote a file")):
            picture = vision.capture()
        grab.assert_called_once_with(monitor, all_screens=True)
        return Image.open(io.BytesIO(picture))

    def test_a_small_jpeg_of_the_active_monitor(self):
        picture = self.capture((3840, 2160), monitor=(-3840, 0, 0, 2160))
        self.assertEqual((picture.format, picture.size), ("JPEG", (1536, 864)))
        self.assertLess(picture.quantization[0][0], 5, "the quality is too low for small text")
        self.assertEqual(self.capture((1920, 1080)).size, (1024, 576))
        self.assertEqual(self.capture((1080, 1920)).size, (576, 1024))

    def test_a_small_screen_is_not_enlarged(self):
        self.assertEqual(self.capture((800, 600)).size, (800, 600))

    def test_finds_the_monitor(self):
        left, top, right, bottom = vision._active_monitor()
        self.assertTrue(right > left and bottom > top)

    def test_takes_the_monitor_of_the_active_window_in_real_pixels(self):
        user32 = Mock(**{"GetForegroundWindow.return_value": 77, "MonitorFromWindow.return_value": 5,
                         "SetThreadDpiAwarenessContext.return_value": 9})

        def fill(monitor, info):
            info._obj.screen = (-2560, 0, 0, 1440)
            return 1

        user32.GetMonitorInfoW.side_effect = fill
        with patch("ctypes.WinDLL", return_value=user32):
            self.assertEqual(vision._active_monitor(), (-2560, 0, 0, 1440))
            order = [name for name, *_ in user32.mock_calls]
            self.assertEqual(user32.MonitorFromWindow.call_args, call(77, 1))
            self.assertEqual(user32.GetMonitorInfoW.call_args.args[0], 5)
            self.assertEqual((order[0], order[-1]), ("SetThreadDpiAwarenessContext",) * 2)
            self.assertEqual(user32.SetThreadDpiAwarenessContext.mock_calls, [call(-4), call(9)])
            user32.GetMonitorInfoW.side_effect = lambda *_: 0
            with self.assertRaises(OSError):
                vision._active_monitor()
            self.assertEqual(user32.SetThreadDpiAwarenessContext.call_args, call(9))
