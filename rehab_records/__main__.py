"""Command line access to the draft JSON contract."""

import argparse
import json
import sys

from . import EXERCISES, SCHEMA_VERSION, export_records, load_records, select_records


def main(argv=None):
    parser = argparse.ArgumentParser(description="B 輸出介面草案：驗證、查詢、匯出合成或模型紀錄")
    commands = parser.add_subparsers(dest="command", required=True)
    gui = commands.add_parser("gui", help="開啟 Tkinter MVP：練習準備、三動作合成示範與紀錄小結")
    gui.add_argument("input", nargs="?")
    gui.add_argument("--session-json-stdin", action="store_true", help=argparse.SUPPRESS)
    gui.add_argument("--analysis-mode", choices=("live", "video"), help=argparse.SUPPRESS)
    commands.add_parser("web", help="開啟 PyWebView HTML 復健紀錄與趨勢工作台（試作）")
    review = commands.add_parser("review", help="開啟指定紀錄的同步回看視窗")
    review.add_argument("record_id")
    review.add_argument("--store-dir")
    validate = commands.add_parser("validate", help="驗證單筆 JSON 或紀錄陣列")
    validate.add_argument("input")
    export = commands.add_parser("export", help="驗證後以 JSON 陣列原子替換指定輸出檔")
    export.add_argument("input")
    export.add_argument("--output", required=True)
    query = commands.add_parser("query", help="依四個查詢條件篩選，輸出 JSON 陣列")
    query.add_argument("input")
    query.add_argument("--subject", required=True)
    query.add_argument("--date", required=True)
    query.add_argument("--exercise", choices=EXERCISES, required=True)
    query.add_argument("--side", choices=("left", "right"), required=True)
    query.add_argument("--output")
    arguments = parser.parse_args(argv)
    try:
        if arguments.command == "gui":
            from .gui import launch
            initial_session = json.load(sys.stdin) if arguments.session_json_stdin else None
            if arguments.analysis_mode and initial_session is None:
                raise ValueError("分析模式需要由工作台提供場次資料")
            launch(arguments.input, initial_session=initial_session,
                   analysis_mode=arguments.analysis_mode)
            return 0
        if arguments.command == "web":
            from .webview_app import launch_web
            launch_web()
            return 0
        if arguments.command == "review":
            from .review import launch_review
            launch_review(arguments.record_id, store_dir=arguments.store_dir)
            return 0
        records = load_records(arguments.input)
        if arguments.command == "query":
            records = select_records(records, subject_id=arguments.subject,
                                     local_date=arguments.date, exercise=arguments.exercise,
                                     side=arguments.side)
            if arguments.output:
                export_records(records, arguments.output)
            else:
                print(json.dumps(records, ensure_ascii=False, allow_nan=False, indent=2))
        elif arguments.command == "export":
            export_records(records, arguments.output)
            print(f"已匯出 {len(records)} 筆紀錄：{arguments.output}")
        else:
            print(f"驗證通過：{len(records)} 筆紀錄（{SCHEMA_VERSION}）")
    except (OSError, ValueError) as error:
        print(f"錯誤：{error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
