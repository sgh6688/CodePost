import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import tray

try:
    import PIL
except ImportError:
    PIL = None

ICON = Path(__file__).resolve().parents[1] / 'CodePost.ico'


@unittest.skipUnless(PIL, 'Pillow required only for artwork inspection')
class IconArtwork(unittest.TestCase):
    def test_native_frames_and_small_size_contrast(self):
        from PIL import Image, IcoImagePlugin
        with IcoImagePlugin.IcoImageFile(ICON) as ico, Image.open(ICON.with_suffix('.png')) as logo:
            for n in (16, 20, 24, 28, 32, 36, 40, 48, 56, 60, 64, 72, 80, 96, 128, 256):
                with self.subTest(size=n):
                    self.assertIn((n, n), ico.ico.sizes())
                    frame = ico.ico.getimage((n, n))
                    self.assertEqual(frame.size, (n, n))
                    self.assertEqual(frame.getchannel('A').getextrema(), (0, 255))
                    if n <= 32:
                        pixels = list(frame.convert('RGB').getdata())
                        self.assertGreater(sum(min(p) > 220 for p in pixels), n*n*.055)
                        self.assertGreater(sum(b > 220 and g > 170 and r < 120 for r,g,b in pixels), n*n*.055)
                    if n == 40:
                        self.assertEqual(logo.tobytes(), frame.tobytes())

class WindowsIcons(unittest.TestCase):
    def test_dpi_metrics_and_legacy_fallback(self):
        user = Mock()
        user.GetDpiForWindow.return_value = 144
        user.GetSystemMetricsForDpi.side_effect = lambda metric, dpi: {49:24, 50:24, 11:48, 12:48}[metric]
        self.assertEqual(tray._icon_size(user, 123, small=True), (24, 24))
        self.assertEqual(tray._icon_size(user, 123, small=False), (48, 48))
        user.GetSystemMetricsForDpi.assert_called_with(12, 144)
        del user.GetDpiForWindow
        user.GetSystemMetrics.return_value = 16
        self.assertEqual(tray._icon_size(user, 123, small=True), (16, 16))

    def test_window_icons_refresh_and_release_only_owned_handles(self):
        root, user = Mock(), Mock()
        root.winfo_id.return_value = 11
        user.GetAncestor.return_value = 22
        user.GetDpiForWindow.return_value = 96
        user.GetSystemMetricsForDpi.side_effect = lambda m,d: d // (6 if m >= 49 else 3)
        user.LoadImageW.side_effect = (101, 102, 103, 104)
        event = Mock(widget=root)
        tray._bind_icons(root, ICON, user)
        handlers = {args[0]:args[1] for args, kw in root.bind.call_args_list}
        handlers['<Map>'](event)
        handlers['<Configure>'](event)
        self.assertEqual(user.LoadImageW.call_count, 2)
        user.SendMessageW.assert_any_call(22, 0x80, 0, 101)
        user.SendMessageW.assert_any_call(22, 0x80, 1, 102)
        user.GetDpiForWindow.return_value = 144
        handlers['<Configure>'](event)
        self.assertEqual([call.args[3] for call in user.LoadImageW.call_args_list], [16,32,24,48])
        handlers['<Destroy>'](event)
        self.assertEqual([call.args[0] for call in user.DestroyIcon.call_args_list], [101,102,103,104])

    def test_enable_system_dpi(self):
        with patch.object(tray.os, 'name', 'nt'), patch.object(tray.c, 'windll', create=True) as dll:
            tray.enable_dpi_awareness()
            dll.user32.SetProcessDPIAware.assert_called_once_with()
