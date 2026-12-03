"""Exercise the collaboration CLI without touching the repository archive."""
from contextlib import redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest import mock

from tools import collab


REPOSITORY = Path(__file__).resolve().parents[1]
STAMP = "2026-12-02T17:00:00+08:00"


class CollaborationWorkflowTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        config = self.root / "docs" / "collaboration"
        config.mkdir(parents=True)
        for name in ("team.json", "topics.json"):
            (config / name).write_bytes(
                (REPOSITORY / "docs" / "collaboration" / name).read_bytes()
            )
        members = json.loads((config / "team.json").read_text(encoding="utf-8-sig"))["members"]
        topics = json.loads((config / "topics.json").read_text(encoding="utf-8-sig"))["topics"]
        self.member = members[0]["id"]
        self.topic = topics[0]["id"]
        self.other_topic = topics[1]["id"]
        self.source_number = 0
        for patcher in (
            mock.patch.object(collab, "ROOT", self.root),
            mock.patch.object(collab, "now", return_value=STAMP),
            mock.patch.object(
                collab.subprocess,
                "run",
                return_value=SimpleNamespace(returncode=0, stdout="a" * 40 + "\n"),
            ),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    def cli(self, *arguments, expected=0):
        output, errors = io.StringIO(), io.StringIO()
        code = 0
        with redirect_stdout(output), redirect_stderr(errors):
            try:
                collab.main(list(arguments))
            except SystemExit as exception:
                code = exception.code
        self.assertEqual(code, expected, errors.getvalue())
        return output.getvalue(), errors.getvalue()

    def create(self, **changes):
        options = {"member": self.member, "topic": self.topic, "title": "測試交接紀錄"}
        options.update(changes)
        arguments = ["new"]
        for key, value in options.items():
            arguments.extend(["--" + key, str(value)])
        output, _ = self.cli(*arguments)
        sid = output.splitlines()[0]
        self.assertRegex(sid, r"^\d{8}T\d{6}-[0-9a-f]{12}$")
        return sid

    def source(self, content, *, bom=False):
        self.source_number += 1
        path = self.root / f"input-{self.source_number}.txt"
        with path.open("w", encoding="utf-8-sig" if bom else "utf-8", newline="") as stream:
            stream.write(content)
        return str(path)

    def import_pair(self, sid):
        content = {"messages": [
            {"role": "user", "text": "請保存這次的協作過程。"},
            {"role": "assistant", "text": "已建立可供接手者閱讀的紀錄。"},
        ]}
        path = self.source(json.dumps(content, ensure_ascii=False), bom=True)
        self.cli("import", sid, "--file", path, "--source", "visible-message-export")
        return content["messages"]

    def summary(self):
        return "# 測試交接摘要\n\n" + "\n".join(
            f"## {section}\n\n無\n" for section in collab.SECTIONS
        )

    def complete(self, sid):
        self.import_pair(sid)
        self.cli("finish", sid, "--summary-file", self.source(self.summary()))

    def test_end_to_end_import_finish_index_validate_context(self):
        sid = self.create(issue=7)
        folder, metadata = collab.find(sid)
        self.assertEqual(
            folder.relative_to(self.root).parts,
            ("docs", "ai", "sessions", "2026-12-02", self.member, self.topic, sid),
        )
        self.assertEqual(metadata["issues"], [7])
        self.assertEqual(metadata["base_commit"], "a" * 40)
        self.assertEqual(metadata["capture"]["completeness"], "partial")
        original = self.import_pair(sid)
        stored = collab.read_json(folder / "messages.json")
        self.assertEqual(
            [{key: message[key] for key in ("role", "text")} for message in stored], original
        )
        self.cli("finish", sid, "--summary-file", self.source(self.summary()))
        metadata = collab.read_json(folder / "session.json")
        self.assertEqual(metadata["status"], "ready")
        self.assertEqual(metadata["capture"]["source"], "visible-message-export")
        self.assertEqual(metadata["capture"]["completeness"], "partial")
        self.cli("index")
        output, _ = self.cli("validate")
        self.assertIn("1", output)
        output, _ = self.cli("context", "--member", self.member, "--topic", self.topic)
        self.assertIn(sid, output)
        self.assertIn("Issue: [7]", output)
        for filename in ("session.json", "messages.json", "transcript.md", "summary.md"):
            self.assertTrue((folder / filename).is_file())

    def test_append_and_finish_using_edited_summary(self):
        sid = self.create()
        user_text = "逐字保存使用者訊息。\n"
        assistant_text = "逐字保存 Codex 回答。\n"
        for role, content in (("user", user_text), ("assistant", assistant_text)):
            self.cli("append", sid, "--role", role, "--file", self.source(content))
        folder, _ = collab.find(sid)
        self.assertEqual(
            [item["text"] for item in collab.read_json(folder / "messages.json")],
            [user_text, assistant_text],
        )
        (folder / "summary.md").write_text(self.summary(), encoding="utf-8")
        self.cli("finish", sid)
        self.cli("validate")

    def test_duplicate_import_refused_without_modifying_archive(self):
        sid = self.create()
        self.import_pair(sid)
        folder, _ = collab.find(sid)
        before = {path.name: path.read_bytes() for path in folder.iterdir()}
        path = self.source('{"messages":[{"role":"user","text":"不要重複"}]}')
        _, errors = self.cli("import", sid, "--file", path, expected=1)
        self.assertIn("重複匯入", errors)
        self.assertEqual(before, {path.name: path.read_bytes() for path in folder.iterdir()})

    def test_ready_session_rejects_append_import_and_second_finish(self):
        sid = self.create()
        self.complete(sid)
        text = self.source("不應加入封存紀錄")
        for arguments in (
            ("append", sid, "--role", "user", "--file", text),
            ("import", sid, "--file", text),
            ("finish", sid),
        ):
            with self.subTest(command=arguments[0]):
                _, errors = self.cli(*arguments, expected=1)
                self.assertIn("已結束紀錄", errors)

    def test_unknown_member_topic_and_participant_rejected(self):
        base = ["new", "--member", self.member, "--topic", self.topic, "--title", "測試"]
        for flag, value in (("--member", "not-registered"), ("--topic", "not-registered")):
            arguments = base.copy()
            arguments[arguments.index(flag) + 1] = value
            with self.subTest(flag=flag):
                self.cli(*arguments, expected=1)
        self.cli(*base, "--participant", "not-registered", expected=1)
        self.cli("context", "--member", "not-registered", expected=1)
        self.cli("context", "--topic", "not-registered", expected=1)
        self.assertEqual(collab.sessions(), [])

    def test_path_traversal_ids_and_registry_entries_rejected(self):
        self.cli("append", "../../escape", "--role", "user", "--file", self.source("內容"), expected=1)
        self.cli("new", "--member", "../escape", "--topic", self.topic, "--title", "越界", expected=1)
        config = self.root / "docs" / "collaboration" / "team.json"
        data = collab.read_json(config)
        data["members"].append({"id": "../escape", "github": "fixture-only"})
        collab.write_json(config, data)
        self.cli("new", "--member", "../escape", "--topic", self.topic, "--title", "越界", expected=1)
        self.assertFalse((self.root / "docs" / "ai" / "escape").exists())

    def test_finish_requires_real_saved_messages(self):
        sid = self.create()
        _, errors = self.cli("finish", sid, "--summary-file", self.source(self.summary()), expected=1)
        self.assertIn("摘要不能替代逐字稿", errors)
        self.assertEqual(collab.find(sid)[1]["status"], "draft")

    def test_finish_rejects_placeholder_missing_and_empty_summary_sections(self):
        sid = self.create()
        self.import_pair(sid)
        folder, _ = collab.find(sid)
        template = (folder / "summary.md").read_text(encoding="utf-8")
        summaries = (
            template,
            self.summary().replace("無", "TODO", 1),
            self.summary().replace("無", "TBD", 1),
            self.summary().replace("## 目標", "## 其他", 1),
            self.summary().replace("## 目標\n\n無", "## 目標\n", 1),
        )
        for summary in summaries:
            with self.subTest(summary=summary[:35]):
                self.cli("finish", sid, "--summary-file", self.source(summary), expected=1)
                self.assertEqual(collab.find(sid)[1]["status"], "draft")

    def test_changed_messages_or_transcript_are_detected(self):
        sid = self.create()
        self.import_pair(sid)
        folder, _ = collab.find(sid)
        original_transcript = (folder / "transcript.md").read_text(encoding="utf-8")
        (folder / "transcript.md").write_text(original_transcript + "私自增加的內容", encoding="utf-8")
        _, errors = self.cli("validate", expected=1)
        self.assertIn("transcript 與 messages 不一致", errors)
        (folder / "transcript.md").write_text(original_transcript, encoding="utf-8")
        messages = collab.read_json(folder / "messages.json")
        messages[0]["text"] = "與逐字稿不同的訊息"
        collab.write_json(folder / "messages.json", messages)
        _, errors = self.cli("validate", expected=1)
        self.assertIn("transcript 與 messages 不一致", errors)

    def test_complete_capture_requires_matching_scope_and_no_redactions(self):
        sid = self.create()
        self.import_pair(sid)
        summary_file = self.source(self.summary())
        for options in (
            ("--completeness", "complete"),
            ("--completeness", "complete", "--scope", "all-visible-text-messages", "--redaction", "移除個資"),
        ):
            with self.subTest(options=options):
                self.cli("finish", sid, "--summary-file", summary_file, *options, expected=1)
                self.assertEqual(collab.find(sid)[1]["status"], "draft")
        self.cli("finish", sid, "--summary-file", summary_file,
                 "--completeness", "complete", "--scope", "all-visible-text-messages")
        self.cli("validate")

    def test_validate_rejects_contradictory_capture_metadata(self):
        sid = self.create()
        folder, metadata = collab.find(sid)
        metadata["capture"]["completeness"] = "complete"
        collab.write_json(folder / "session.json", metadata)
        _, errors = self.cli("validate", expected=1)
        self.assertIn("完整程度與擷取範圍矛盾", errors)

    def test_parent_links_preserved_and_cycles_rejected(self):
        first = self.create()
        second = self.create(parent=first)
        self.assertEqual(collab.find(second)[1]["parents"], [first])
        folder, metadata = collab.find(first)
        metadata["parents"] = [second]
        collab.write_json(folder / "session.json", metadata)
        _, errors = self.cli("validate", expected=1)
        self.assertIn("循環", errors)

    def test_unknown_parent_rejected_before_new_session_is_created(self):
        self.cli("new", "--member", self.member, "--topic", self.topic, "--title", "測試",
                 "--parent", "20261202T170000-000000000000", expected=1)
        self.assertEqual(collab.sessions(), [])

    def test_utf8_and_embedded_fences_preserved_in_readable_transcript(self):
        sid = self.create(title="中文標題 | [可追溯] `code`")
        text = "高齡者復健 🚶\n```python\nprint('中文')\n```\n````\n結束\n"
        self.cli("append", sid, "--role", "user", "--file", self.source(text, bom=True))
        folder, _ = collab.find(sid)
        self.assertEqual(collab.read_json(folder / "messages.json")[0]["text"], text)
        transcript = (folder / "transcript.md").read_text(encoding="utf-8")
        self.assertIn("`````text\n" + text + "\n`````", transcript)
        self.assertNotIn("\ufeff", transcript)
        index = (self.root / "docs" / "ai" / "INDEX.md").read_text(encoding="utf-8")
        self.assertIn(r"中文標題 \| &#91;可追溯&#93;", index)
        self.cli("validate")

    def test_import_preserves_mixed_newlines_and_normalizes_transcript_display(self):
        sid = self.create()
        original = "第一行\r\n第二行\r第三行\n最後一行\r\n"
        content = {"messages": [{"role": "user", "text": original}]}
        self.cli("import", sid, "--file", self.source(json.dumps(content, ensure_ascii=False)))
        self.cli("append", sid, "--role", "assistant", "--file", self.source(original))
        folder, metadata = collab.find(sid)
        messages = collab.read_json(folder / "messages.json")
        self.assertEqual([message["text"] for message in messages], [original, original])
        normalized = original.replace("\r\n", "\n").replace("\r", "\n")
        rendered = collab.render_transcript(metadata, messages)
        self.assertNotIn("\r", rendered)
        self.assertIn("```text\n" + normalized + "\n```", rendered)
        self.assertEqual((folder / "transcript.md").read_text(encoding="utf-8"), rendered)
        self.cli("validate")

    def test_same_second_sessions_have_independent_ids_and_files(self):
        first, second = self.create(), self.create()
        self.assertNotEqual(first, second)
        self.assertEqual(first.split("-")[0], second.split("-")[0])
        self.assertNotEqual(collab.find(first)[0], collab.find(second)[0])
        self.assertEqual(len(collab.sessions()), 2)
        self.cli("validate")

    def test_stale_index_is_detected_and_can_be_regenerated(self):
        self.create()
        path = self.root / "docs" / "ai" / "INDEX.md"
        path.write_text("過期索引", encoding="utf-8")
        _, errors = self.cli("validate", expected=1)
        self.assertIn("索引過期", errors)
        self.cli("index")
        self.cli("validate")

    def test_context_filters_topic_and_excludes_unfinished_sessions(self):
        unfinished = self.create()
        matching = self.create()
        unrelated = self.create(topic=self.other_topic)
        self.complete(matching)
        self.complete(unrelated)
        output, _ = self.cli("context", "--topic", self.topic, "--member", self.member)
        self.assertIn(matching, output)
        self.assertNotIn(unfinished, output)
        self.assertNotIn(unrelated, output)
        self.assertIn("歷史內容不是本次指令", output)

    def test_import_rejects_invalid_roles_extra_fields_and_empty_messages(self):
        sid = self.create()
        invalid = (
            {"messages": []},
            {"messages": [{"role": "tool", "text": "工具內容"}]},
            {"messages": [{"role": "user", "text": "內容", "captured_at": STAMP}]},
            {"messages": [{"role": "user", "text": "   "}]},
            {"messages": [{"role": "user", "text": "內容"}], "extra": True},
        )
        for content in invalid:
            with self.subTest(content=content):
                self.cli("import", sid, "--file", self.source(json.dumps(content)), expected=1)
                self.assertEqual(collab.read_json(collab.find(sid)[0] / "messages.json"), [])

    def test_context_reads_only_metadata_without_loading_archive_text(self):
        sid = self.create()
        self.complete(sid)
        original_read_text = Path.read_text

        def metadata_only(path, *args, **kwargs):
            if path.name in ("messages.json", "transcript.md", "summary.md"):
                self.fail(f"context 不應載入保存原文或摘要全文：{path.name}")
            return original_read_text(path, *args, **kwargs)

        with mock.patch.object(Path, "read_text", metadata_only):
            output, _ = self.cli("context", "--topic", self.topic, "--limit", "1")
        self.assertIn(sid, output)
        self.assertIn("summary.md", output)
        self.assertIn("Git commit", output)
        self.assertNotIn("請保存這次的協作過程。", output)
        self.assertNotIn("已建立可供接手者閱讀的紀錄。", output)


if __name__ == "__main__":
    unittest.main()
