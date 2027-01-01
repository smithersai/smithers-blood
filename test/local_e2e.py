"""Drive the installed local CLI, including process restarts and MCP stdio."""
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile

exe = str(Path(sys.argv[1]).resolve())
with tempfile.TemporaryDirectory(prefix="bloody-smithers-") as temp:
    root = Path(temp).resolve()
    repo = root / 'sample'
    repo.mkdir()
    state = root / 'state'
    env = {
        'PATH': os.environ['PATH'], 'HOME': str(root), 'LANG': 'C',
        'GIT_CONFIG_NOSYSTEM': '1', 'GIT_CONFIG_GLOBAL': os.devnull,
        'SMITHERS_CI_STATE_DIR': str(state),
    }

    def git(*args):
        return subprocess.check_output(
            ['git', '-c', 'user.name=CI', '-c', 'user.email=ci@example.invalid',
             '-c', 'core.hooksPath=/dev/null', *args], cwd=repo, env=env,
        ).decode().strip()

    def cli(*args, code=0, stdin=b'', machine=True):
        result = subprocess.run(
            [exe, *args, *(['--json'] if machine else [])], cwd=repo, env=env,
            input=stdin, capture_output=True, timeout=30,
        )
        assert result.returncode == code, (args, result.returncode, result.stdout[:400], result.stderr[:400])
        if machine:
            assert not result.stderr, (args, result.stderr[:400])
            return json.loads(result.stdout)
        return result

    def commit(name):
        git('add', '.')
        git('commit', '-qm', name)
        return git('rev-parse', 'HEAD')

    git('init', '-q', '--initial-branch=main')
    (repo / 'package.json').write_text(json.dumps({
        'name': 'sample',
        'scripts': {'test': 'echo should-never-run > test-ran'},
    }))
    base = commit('base')
    source = repo / 'snow 雪.ts'
    source.write_text('export const a = 1\n')
    tip = commit('tip')
    source.write_text('uncommitted work\n')
    before = git('status', '--porcelain')
    assert cli('status', code=3)['code'] == 'missing'
    assert cli('attach', '--state-dir', str(repo / '.ci'), code=4, machine=False).stderr
    assert not (repo / '.ci').exists()
    op = cli('attach', '--key', 'initial', '--history', '1')
    assert op['state'] == 'done' and op['oid'] == tip
    assert cli('attach', '--key', 'initial', '--history', '1') == op
    assert cli('op', '--key', 'initial') == cli('op', op['id']) == op
    status = cli('status')
    assert status['unsafeHead'] == tip and status['safeHead'] is None
    assert status['sync'] == {'done': 1, 'total': 1, 'boundary': base, 'gap': 0}
    revision = cli('inspect')
    assert revision['oid'] == tip and revision['parents'] == [base]
    assert len(revision['checks']['items']) == 1 and revision['proof'] is None
    assert cli('inspect', base, code=3)['code'] == 'missing'
    assert cli('verify', '--wait', code=3)['issue']['code'] == 'build_unavailable'
    assert cli('status')['safeHead'] is None
    assert git('status', '--porcelain') == before and source.read_text() == 'uncommitted work\n'
    assert not (repo / 'test-ran').exists()
    new = commit('follow up')
    assert cli('inspect')['oid'] == tip
    check = cli('check', '--unsafe', code=3)
    assert check['revision']['verification'] == 'not_requested' and check['revision']['proof'] is None
    assert check['revision']['checks']['items'][0]['attempts'] == []
    assert not (repo / 'test-ran').exists()
    assert check['revision']['oid'] == check['status']['unsafeHead'] == new
    assert cli('inspect', tip)['oid'] == tip
    git('checkout', '-q', '--detach', base)
    rollback = cli('sync', '--line', 'main', code=3)
    assert rollback['state'] == 'blocked' and rollback['issue']['code'] == 'history_rewritten'
    assert cli('status', '--line', 'main')['unsafeHead'] == new
    git('checkout', '-q', 'main')
    text = cli('check', machine=False, code=3).stdout
    assert b'unsafe head' in text and b'No speculative tests ran' in text
    assert cli('settings', 'set', '--cold-hours', '12', '--rev', '0')['state'] == 'done'
    assert cli('settings', 'set', '--cold-hours', '4', '--rev', '0', code=4)['code'] == 'stale'
    assert cli('settings')['coldHours'] == 12
    secret = 'private hint 雪🩸'
    saved = cli('hint', '--stdin', stdin=secret.encode())
    assert saved['state'] == 'done' and cli('settings')['hasHint']
    events = cli('watch', '--after', '0', '--once')
    sequence = [event['seq'] for event in events['items']]
    assert sequence == list(range(1, len(sequence) + 1))
    assert 'head.unsafe' in {event['type'] for event in events['items']}
    assert secret not in json.dumps([events, cli('settings'), cli('status')], ensure_ascii=False)
    assert cli('hint', '--clear')['state'] == 'done'
    assert not cli('settings')['hasHint']
    assert not cli('watch', '--once')['items']
    bad_hint = cli('hint', '--stdin', stdin=b'private-secret-\xff', machine=False, code=2)
    assert b'private-secret' not in bad_hint.stdout + bad_hint.stderr
    assert not cli('settings')['hasHint']
    for grant in (['--allow-run', '--allow-run'], ['--allow-attach=1'], ['--repo', '--allow-run']):
        assert cli('mcp', '--factory', *grant, machine=False, code=2).stderr
    assert cli('mcp', '--factory', '--allow-unknown', machine=False, code=2).stderr
    def rpc(index, method, params):
        return json.dumps(dict(jsonrpc='2.0', id=index, method=method, params=params)).encode() + b'\n'

    requests = (
        b'\xff\n' + rpc(1, 'tools/list', {}) +
        rpc(2, 'tools/call', {'name': 'ci_status', 'arguments': {}}) +
        rpc(3, 'tools/call', {'name': 'ci_sync', 'arguments': {'rev': 3, 'key': 'no'}})
    )
    result = cli('mcp', '--factory', machine=False, stdin=requests)
    assert not result.stderr
    failure, listing, read, write = map(json.loads, result.stdout.splitlines())
    assert failure['error']['code'] == -32700
    tools = {tool['name'] for tool in listing['result']['tools']}
    assert 'ci_status' in tools and 'ci_sync' not in tools
    assert new in json.dumps(read) and read['id'] == 2 and write['id'] == 3
    assert 'error' in write or write.get('result', {}).get('isError')
    assert cli('op', '--key', 'no', code=3)['code'] == 'missing'
    assert cli('detach')['state'] == 'done'
    assert cli('sync', code=3)['code'] == 'missing'
    assert cli('status')['phase'] == 'detached'
    assert cli('attach', '--history', '1')['oid'] == new
    assert not (repo / 'test-ran').exists() and not list(state.glob('git-*'))
    for path in state.rglob('*.sqlite'):
        with sqlite3.connect(path.as_uri() + '?mode=ro', uri=True) as connection:
            assert connection.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
    assert git('status', '--porcelain') == ''

    # Reopen local storage with the row shape emitted by LocalStore.measured.
    # A failed observation is visible even though this host has no verifier.
    db = state / 'l2.sqlite'
    assert db.is_file()
    now = cli('inspect')
    proof = dict(id='fixture', oid=new, epoch=now['epoch'], plan='a' * 64,
                 verifiedAt='1970-01-01T00:00:00.001Z', cold=True,
                 counts=dict(required=1, passedFresh=0, reused=0, failed=1, incomplete=0))
    failed = dict(oid=new, proof=proof, complete=False, at=1, rows=[
        dict(unit=now['checks']['items'][0]['unit'], status='failed', attempt='a', tries=['fail'], failure='mismatch'),
    ])
    with sqlite3.connect(db) as connection:
        scope = connection.execute('SELECT repo,line FROM l2_factory_line').fetchone()
        connection.execute('INSERT INTO l2_factory_measurement VALUES (?,?,?,?,?,?)',
                           (*scope, proof['id'], new, 1, json.dumps(failed)))
    result = cli('inspect')
    assert result['verification'] == 'failed' and result['proof'] is None
    check = result['checks']['items'][0]
    assert check['status'] == 'failed' and check['attempts'][0]['status'] == 'fail'
    assert result['counts'] == proof['counts'] and cli('status')['safeHead'] is None
    with sqlite3.connect(db) as connection:
        connection.execute('UPDATE l2_factory_measurement SET oid=?', (base,))
    assert b'Invalid factory state' in cli('inspect', code=4, machine=False).stderr
    assert git('status', '--porcelain') == '' and not (repo / 'test-ran').exists()

    # The reference local host reports line and revision issues separately.
    # Keep this checkout independent of the earlier package test obligation.
    repo = root / 'workflows'
    repo.mkdir()
    env['SMITHERS_CI_STATE_DIR'] = str(root / 'workflow-state')
    git('init', '-q', '--initial-branch=main')
    workflow = repo / '.github' / 'workflows' / 'ci.yml'
    workflow.parent.mkdir(parents=True)
    workflow.write_text('on: release\njobs:\n  check:\n    steps:\n      - run: touch test-ran\n')
    release = commit('release only')
    assert cli('attach', '--history', '1')['oid'] == release
    empty = cli('status')
    assert empty['phase'] == 'blocked' and empty['blockers'][0]['code'] == 'no_checks'
    assert cli('inspect')['counts']['required'] == 0

    workflow.write_text("""on: push
jobs:
  check:
    runs-on: ubuntu-latest
    strategy:
      matrix:
        version: [1, "1"]
    steps:
      - run: touch test-ran
        working-directory: ${{ runner.temp }}
  e2e:
    runs-on: ubuntu-latest
    steps:
      - uses: example/unsupported@v1
  matrix:
    runs-on: ubuntu-latest
    strategy:
      matrix:
        os: ${{ fromJSON(inputs.os) }}
    steps:
      - run: touch test-ran
""")
    tip = commit('required checks')
    assert cli('sync')['oid'] == tip
    status = cli('status')
    assert status['phase'] == 'blocked' and status['safeHead'] is None, status['blockers']
    assert len(status['blockers']) == 3
    issues = {i["message"]: i["remedy"] for i in status["blockers"]}
    assert issues == {"expression": "Write the value out in the workflow.",
                      "matrix": "Install what the check needs.",
                      "unsupported_action:example/unsupported": "Replace example/unsupported with a run step."}
    assert all(i["code"] == "blocked_check" for i in status["blockers"])
    output = cli("status", machine=False).stdout.decode()
    assert "Blocked       unsupported_action:example/unsupported Replace example/unsupported with a run step." in output
    revised = cli('inspect', '--limit', '2')
    assert revised['counts']['required'] == revised['counts']['incomplete'] == 4
    assert revised['verification'] == 'not_requested' and revised['proof'] is None
    blocked = cli('check', '--unsafe', code=3)
    assert blocked['status']['safeHead'] is None and blocked['revision']['counts']['incomplete'] == 4
    assert revised["blockers"] == status["blockers"] and revised["checks"]["next"] == "o2"
    assert blocked["status"]["blockers"] == status["blockers"]
    more = cli('inspect', '--after', revised['checks']['next'])
    items = revised['checks']['items'] + more['checks']['items']
    assert len({row['id'] for row in items}) == 4
    assert sorted(row['reason'] for row in items) == [
        'expression', 'expression', 'matrix', 'unsupported_action:example/unsupported',
    ]
    assert all(row['status'] == 'blocked' and row['evidence'] == 'none' and not row['attempts'] for row in items)
    assert not (repo / 'test-ran').exists() and git('status', '--porcelain') == ''
print('Local factory restart, history, checkout preservation, hints, settings, events and read-only MCP passed.')
