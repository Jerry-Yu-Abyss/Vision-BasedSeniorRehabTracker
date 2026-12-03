"""Read-only Git history and deterministic lane layout, without extra packages."""
from datetime import datetime, timezone, timedelta
from pathlib import Path
import os
import subprocess


def run_git(root, *args, timeout=15):
    try:
        result = subprocess.run(['git', *args], cwd=root, capture_output=True,
                                text=True, encoding='utf-8', errors='replace', timeout=timeout,
                                env={**os.environ, 'GIT_TERMINAL_PROMPT': '0', 'GCM_INTERACTIVE': 'Never'},
                                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ValueError('無法讀取 Git，請確認已安裝 Git 並在專案內啟動。') from exc
    if result.returncode:
        raise ValueError('Git 操作未完成，請確認儲存庫、網路與 Git 認證。')
    return result.stdout


def read_history(root: Path, *, fetch=False, limit=200):
    if type(limit) is not int or not 1 <= limit <= 1000:
        raise ValueError('提交數量須介於 1 與 1000。')
    warning = None
    if fetch:
        try:
            run_git(root, 'fetch', 'origin', timeout=45)
        except ValueError:
            warning = '更新遠端失敗；顯示本機已知的 Git 歷史，遠端分支可能尚未更新。'
    text = run_git(root, 'log', '--all', '--topo-order', f'--max-count={limit}',
                   '--format=%H%x00%P%x00%an%x00%aI%x00%D%x00%B%x00')
    fields = text.split('\0')
    commits = []
    for start in range(0, len(fields) - 1, 6):
        sha, parents, author, date, refs, message = fields[start:start + 6]
        commits.append({'sha': sha.strip(), 'parents': parents.split(), 'author': author,
                        'date': date, 'refs': [x.strip() for x in refs.split(',') if x.strip()],
                        'message': message.strip(), 'subject': message.strip().split('\n')[0]})
    shallow = run_git(root, 'rev-parse', '--is-shallow-repository').strip() == 'true'
    return {'commits': commits, 'warning': warning, 'shallow': shallow,
            'limit': limit, 'possibly_truncated': len(commits) == limit,
            'read_at': datetime.now(timezone(timedelta(hours=8))).isoformat(timespec='seconds'),
            'fetched': fetch and warning is None}


def layout_history(commits):
    """Assign lanes from actual parent links; preserve the first-parent lane."""
    lanes, rows = [], []
    for commit in commits:
        sha = commit['sha']
        if sha in lanes:
            lane = lanes.index(sha)
        elif None in lanes:
            lane = lanes.index(None)
            lanes[lane] = sha
        else:
            lane = len(lanes)
            lanes.append(sha)
        lanes[lane] = None
        for index, parent in enumerate(commit['parents']):
            if parent in lanes:
                continue
            if index == 0 and lanes[lane] is None:
                lanes[lane] = parent
            elif None in lanes:
                lanes[lanes.index(None)] = parent
            else:
                lanes.append(parent)
        rows.append({**commit, 'lane': lane, 'row': len(rows)})
        while lanes and lanes[-1] is None:
            lanes.pop()
    return rows
