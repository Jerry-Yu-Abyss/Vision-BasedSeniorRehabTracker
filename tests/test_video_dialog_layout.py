"""Video dialog presentation without a camera or real inference."""

import tkinter as tk
import unittest
from rehab_records.gui import RecordViewer


class VideoLayoutTests(unittest.TestCase):
    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(str(error))
        self.root.withdraw()
        self.viewer = RecordViewer(self.root)
        self.addCleanup(self.viewer.close)

    def png(self, dialog, width, height):
        source = tk.PhotoImage(master=dialog, width=width, height=height)
        source.put('white', to=(0, 0, width, height))
        for color, x, y in [('red', 0, 0), ('green', width-16, 0),
                            ('blue', 0, height-16), ('yellow', width-16, height-16)]:
            source.put(color, to=(x, y, x+16, y+16))
        return source.tk.call(str(source), 'data', '-format', 'png')

    def test_three_exercises_fit_small_window_and_advanced_settings(self):
        for exercise in ('knee_extension', 'elbow_flexion_extension', 'trunk_side_bend'):
            with self.subTest(exercise=exercise):
                dialog = self.viewer.open_video(exercise=exercise)
                dialog.geometry('820x620')
                dialog.update()
                size = dialog.preview.winfo_width(), dialog.preview.winfo_height()
                dialog.toggle_advanced()
                dialog.update()
                self.assertEqual(size, (dialog.preview.winfo_width(), dialog.preview.winfo_height()))
                self.assertGreater(size[1], 150)
                for button in (dialog.start_button, dialog.cancel_button, dialog.review_button,
                               dialog.report_button, dialog.evidence_button, dialog.browse):
                    self.assertTrue(button.winfo_ismapped())
                    self.assertGreaterEqual(button.winfo_rootx(), dialog.winfo_rootx())
                    self.assertLessEqual(button.winfo_rootx()+button.winfo_width(),
                                         dialog.winfo_rootx()+dialog.winfo_width())
                    self.assertLessEqual(button.winfo_rooty()+button.winfo_height(),
                                         dialog.winfo_rooty()+dialog.winfo_height())
                timestamp = next(w for w in dialog.inputs if str(w.cget('textvariable')) == str(dialog.values['started_at']))
                self.assertEqual(timestamp.grid_info()['columnspan'], 2)
                self.assertEqual(dialog.start_button.cget('style'), 'LivePrimary.TButton')
                dialog.close()

    def test_preview_corners_resize_and_pending_close(self):
        dialog = self.viewer.open_video()
        dialog.geometry('820x620')
        dialog.update()
        for width, height in ((720, 360), (202, 360), (360, 360)):
            with self.subTest(width=width, height=height):
                dialog._preview_png = self.png(dialog, width, height)
                dialog._queue_preview_resize()
                dialog.update()
                image = dialog.photo
                self.assertLessEqual(image.width(), dialog.preview.winfo_width()-24)
                self.assertLessEqual(image.height(), dialog.preview.winfo_height()-24)
                self.assertLessEqual(abs(image.width()*height-image.height()*width), max(width, height))
                self.assertEqual(image.get(0, 0), (255, 0, 0))
                self.assertEqual(image.get(image.width()-1, image.height()-1), (255, 255, 0))
        small = dialog.photo.height()
        dialog.geometry('1080x820')
        dialog.update()
        self.assertGreater(dialog.photo.height(), small)
        dialog._queue_preview_resize()
        pending = dialog._preview_resize_id
        dialog.close()
        self.assertNotIn(pending, self.root.tk.splitlist(self.root.tk.call('after', 'info')))
        self.root.update()

    def test_failure_clears_preview_and_keeps_retry_available(self):
        dialog = self.viewer.open_video()
        dialog.update()
        dialog._preview_png = self.png(dialog, 720, 360)
        dialog._queue_preview_resize()
        dialog.update()
        dialog.completed.put((None, RuntimeError('synthetic decode failure')))
        dialog.after_cancel(dialog.poll_id)
        dialog.poll()
        self.assertIsNone(dialog.photo)
        self.assertIsNone(dialog._preview_png)
        self.assertIn('分析失敗', dialog.message.get())
        self.assertTrue(dialog.start_button.instate(['!disabled']))
        self.assertFalse(self.viewer.records)
