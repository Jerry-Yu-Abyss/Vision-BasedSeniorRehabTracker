"""Layout and review-bridge checks for the optional pywebview dashboard."""

from pathlib import Path
import tempfile
import unittest
from unittest import mock

from rehab_records import RecordStore, SCHEMA_VERSION
from rehab_records.video import VideoAnalysis, file_sha256
from rehab_records.webview_app import RecordsApi


WEB_DIR = Path(__file__).resolve().parents[1] / "rehab_records" / "web"


class WebHistoryLayoutTests(unittest.TestCase):
    def test_history_view_uses_full_width_horizontal_panels(self):
        css = (WEB_DIR / "styles.css").read_text(encoding="utf-8")
        html = (WEB_DIR / "index.html").read_text(encoding="utf-8")
        self.assertIn(".content-grid{display:grid;grid-template-columns:1fr;", css)
        self.assertIn(".detail-metrics{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));", css)
        self.assertNotIn('class="welcome-card"', html)
        self.assertNotIn('class="sidebar"', html)
        self.assertIn('class="tab-strip"', html)
        self.assertIn('class="explorer-bar"', html)
        self.assertIn('role="tablist"', html)
        self.assertNotIn("nav-breathe", css)
        self.assertNotIn("scale(1.1)", css)
        self.assertNotIn(".start-layout:has(", css)
        self.assertNotIn(".content-grid:has(", css)

    def test_history_view_prompts_match_stacked_horizontal_layout(self):
        html = (WEB_DIR / "index.html").read_text(encoding="utf-8")
        js = (WEB_DIR / "app.js").read_text(encoding="utf-8")
        self.assertIn("選取上方場次查看", html)
        self.assertIn("選取上方場次查看", js)
        self.assertNotIn("選取左側場次查看", html)
        self.assertNotIn("選取左側場次查看", js)
        self.assertIn('id="subject-combo"', html)
        self.assertIn('id="subject-toggle"', html)
        self.assertIn('role="combobox"', html)
        self.assertIn("showSubjectPopup", js)
        self.assertIn("state.subjects = subjects", js)
        self.assertIn('id="review-button"', html)
        self.assertIn("open_review", js)
        self.assertIn("reviewableIds", js)
        for element_id in (
            "records-body",
            "detail-subtitle",
            "detail-complete",
            "detail-partial",
            "detail-gaps",
            "detail-rom",
            "event-chart",
            "review-button",
            "history-open-button",
            "export-button",
            "detail-note",
        ):
            self.assertIn(f'id="{element_id}"', html)


class WebReviewApiTests(unittest.TestCase):
    def _sample_record(self, record_id):
        return dict(
            schema_version=SCHEMA_VERSION,
            record_id=record_id,
            session_id=f"sess-{record_id}",
            subject_id="patient-web-review",
            source=dict(kind="model", reference="mocked live"),
            started_at="2026-12-16T16:33:00+08:00",
            exercise="knee_extension",
            sides=["right"],
            status="ok",
            duration_ms=2000,
            events=[dict(kind="complete", side="right", start_ms=200, end_ms=1800, reason=None)],
            summaries=[dict(side="right", confirmed_complete=1, partial=0, gap_segments=0,
                            actual_complete_total=1, min_angle_deg=90.0, max_angle_deg=160.0, rom_deg=70.0)],
            error=None,
        )

    def test_snapshot_reports_reviewable_ids_and_open_review_spawns_review_window(self):
        with tempfile.TemporaryDirectory() as folder:
            store = RecordStore(Path(folder))
            rec_with_video = self._sample_record("live-web-1")
            rec_without_video = self._sample_record("live-web-2")
            store.append(rec_with_video)
            store.append(rec_without_video)
            video_dir = store.session_dir("live-web-1")
            video_dir.mkdir(parents=True, exist_ok=True)
            video_file = video_dir / "session.mp4"
            video_file.write_bytes(b"sample-video-bytes")
            analysis = VideoAnalysis(
                rec_with_video,
                dict(source_label="即時鏡頭 1／MSMF", video_sha256=file_sha256(video_file),
                     decoded_frames=2, video_filename="session.mp4"),
                [
                    dict(time_ms=0, angle_deg=90.0, reason=None, phase="起始位"),
                    dict(time_ms=500, angle_deg=160.0, reason=None, phase="已達目標"),
                ],
                str(video_file),
            )
            store.save_session_evidence(analysis)

            api = RecordsApi(store=store)
            data = api.load_store()
            self.assertEqual(data["reviewableIds"], ["live-web-1"])

            with self.assertRaisesRegex(ValueError, "沒有對應的影片與逐格證據"):
                api.open_review("live-web-2")
            with self.assertRaises(ValueError):
                api.open_review("../escape")

            with mock.patch("rehab_records.webview_app.subprocess.Popen") as popen:
                result = api.open_review("live-web-1")
                self.assertEqual(result, {"opened": True, "record_id": "live-web-1"})
                popen.assert_called_once()
                command = popen.call_args.args[0]
                self.assertIn("review", command)
                self.assertIn("live-web-1", command)
                self.assertIn(str(store.root), command)


if __name__ == "__main__":
    unittest.main()
