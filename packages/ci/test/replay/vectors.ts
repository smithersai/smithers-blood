// Pure offline comparisons. Transcript commands are only strings.
import { constants } from "node:os"
import * as F from "./Failures.ts"
import * as S from "./Secrets.ts"

const compare = (name, supplied) => {
  const input = {
    diagnostics: [], messages: [], tails: [], printed: [], values: [], fields: [], documents: [],
    numbers: [], minutes: [], signals: [], runs: [], names: [], linux: process.platform === "linux",
    ...supplied
  }
  const expected = {
    diagnostics: input.diagnostics.map(F.reasonOf),
    messages: input.messages.map(x => [F.firstLine(F.readable(x)), F.errorLine(F.readable(x)), F.commandLine(x)]),
    tails: input.tails.map(([body, limit]) => F.diagnosticTail(body, limit)),
    printed: input.printed.map(F.printedFailure),
    numbers: input.numbers.map(x => [F.printedLimitOf(x), F.plannerExit(x)]),
    minutes: input.minutes.map(F.noProgress),
    signals: input.signals.map(F.signalExit),
    values: input.values.map(x => [S.scrub(x), S.hasSecretValue(x)]),
    fields: input.fields.map(([key, x]) => [S.isSecretName(key), S.isLiteralSecret(key, x)]),
    documents: input.documents.map(S.scrub),
    marks: [], failures: [], reuse: [], stopped: [], summaries: [], notices: []
  }
  const labels = new Map(input.names)
  const history = new Map()
  const baselines = []
  for (const record of input.runs) {
    const rows = record.results
    for (const row of rows) {
      expected.marks.push([F.failureMark(row), F.failedAsBefore(history, row), F.madeNoProgress(row)])
    }
    F.remember(history, rows)
    const failures = F.failuresOf(rows, labels)
    if (failures.length) expected.notices.push([
      F.sentenceOf(failures[0]), F.noJobPassed(record.commit ?? "", failures[0], "bbbbbbbb")
    ])
    expected.failures.push(failures)
    expected.reuse.push(F.notReusedOf(rows, labels))
    expected.stopped.push(F.stoppedResults(rows, [], 25, "stopped"))
    baselines.push(record)
    expected.summaries.push(F.nothingPassed(baselines, labels))
  }
  return { name, input, expected }
}

const step = (stderr, stdout = "", exitCode = 1) => ({ stderr, stdout, exitCode })
const heading = "error: evaluation aborted with the following error message: '"
const color = x => "\x1b[31m" + x + "\x1b[0m"
const diagnostics = [
  step(""), step("silent", "silent-ish"), step("stderr error", "stdout failed"),
  step("\n× build failed\n╰─▶ cannot locate\n    example\nhelp: ignored"),
  step("  × top\n  ├─▶ failed to load\n  │ target\n  ╰─▶ failed: lower"),
  step("TypeError: invalid\n    at fn (a.js:1) {\ncode: 'ERR_OTHER'\n}"),
  step("TypeError: invalid\n    at fn (a.js:1) {\n" + "code: 'ERR_OTHER'\n".repeat(60)),
  step("old\n" + "x".repeat(64000)), step("x".repeat(63999)), step("w\n" + "🩸".repeat(31996) + "\nerror"),
  step("progress\n".repeat(9200) + "error: at end"), step("earlier error", "error: partial\rnew output"),
]
for (const line of [
  "sh: compiler: not found", "script: line 2: compiler: command not found", "compiler: command not found",
  "zsh:1: command not found: compiler", "env: ‘compiler’: No such file or directory",
  "/usr/bin/env: 'compiler': No such file or directory", "env: 'sub/file': No such file or directory",
  "sh: ./compiler: not found", "shell: command not found: ./compiler"
]) for (const exit of [1, 127]) diagnostics.push(step("previous\n" + line + "\n", "", exit))
for (const cause of ["", "\n  expected newer input", "\r\n\tTOKEN=synthetic", "\nsmithers-ci: stopped", "\n'"]) {
  diagnostics.push(step(heading + cause + "\n'", "other"))
  diagnostics.push(step(heading + cause + "\n'", "error: later"))
}
const summaries = [
  "Script sample handling the check event returned with error code 2",
  "make: *** [demo:1: target] Error 1", "make[4]: *** [demo] Error 127", "===> Hook for unit-check failed!"
]
for (const line of summaries) for (const prefix of ["", "fatal: missing target\n", "smithers-ci: hold\nfatal: later\n"]) {
  diagnostics.push(step(prefix + line))
}
const footers = [
  "[=====>] 54%", "21 warnings, 4 failed, 11 total", "Compiling foo", "Downloaded artifact", "⠇ resolving",
  "⎯⎯⎯[2/8]⎯", " Test Files  1 failed | 3 passed (4)", "Tests  1 failed | 1 expected fail (2)",
  "Errors  2 errors", "Type Errors  no errors", "Duration  123.4ms (12ms import)",
  "Start at  1:23:45", "❯ example.ts (2 tests | 1 failed | 1 todo) 3.8ms",
  "== 2 failed, 4 passed in 0.09s ==", "Receiving objects: 70%\rReceiving objects: 90%",
  "Progress: resolved 1, downloaded 2, done", "npm error Lifecycle script test failed with error:",
  "npm ERR! code 9", "error Command failed with exit code 1.", "error: script \"demo\" exited with code -1",
  "ERR_PNPM_RECURSIVE_EXEC_FIRST_FAIL synthetic", "[ELIFECYCLE] command failed", "yarn run v1.2.3",
  "$ echo this failed", "> Error: echoed", "File \"error.py\", line 3, in main", "at project.error()",
  "Tests failed: 1 failed (1)", "Errors  2 errors here", "50% missing", "error: 12 failed",
]
for (const prefix of ["", "ordinary text", "TypeError: x", "smithers-ci: blocked"]) {
  for (const footer of footers) diagnostics.push(step(prefix, color(footer)))
}
for (const script of ["preinstall", "install", "postinstall", "prepare"]) {
  for (const middle of [": Done", "$ run", ": Failed", ": extra note", ": missing dependency"]) {
    diagnostics.push(step(". " + script + ": first error\n. " + script + middle + "\n. " + script + ": Failed"))
  }
}
const messages = [
  "tiny\ndouble", "雪".repeat(198) + "🩸suffix", "n".repeat(199) + "🩸", "x".repeat(3950) + " TOKEN=synthetic",
  "\n\u0600a\u061c\u200d\u202e\u2068b\ufeff", "\x9b31merror: x\x9b0m", "\t\rOK", "smithers-ci: hold\nfatal: later",
  ...["could not", "couldn't", "panicked", "not found", "can't", "failed", "e0124", "ERR_TEST", "npm error 401 not found",
    "cannot", "TypeError", "InvalidStateException", "fatal", "no such", "timed out", "unable", "abort",
    "failed_value", "error_log", "exceptions", "err!", "E12345"].map(x => "text\n" + x + " something\nmore")
]
const tails = []
for (const text of ["old\nnew", "left\n雪🩸\nright", "TOKEN=synthetic\nmessage\nstatus", "a\n\x1b[32merror\x1b[0m\nb\u202e"]) {
  for (let limit = 1; limit <= text.length + 1; limit++) tails.push([text, limit])
}
const printed = ["fallback\ntext", "{\"_tag\":\"other\"}"]
for (const code of [127, -1, 0, 1, 2, 137]) {
  for (const stderr of ["", "error: actual\nnoise", "sh: compiler: not found", "the tool was terminated by SIGTERM", "TOKEN=synthetic"]) {
    const command = "compile sample"
    printed.push(JSON.stringify({_tag:"smithers-build/ExecError",argv:["sh","-c",command],exitCode:code,stderr,stdout:"",cwd:"."}) + "\nother")
    printed.push("command failed (exit " + code + "): /bin/sh -c " + command + "\n" + stderr)
  }
}
for (const cmd of ["a", "sh -c 'one\ntwo'", "echo \"a\nb\" \\\nc", "sh -c 'open", "a\nb\nc\nsh -c 'one\ntwo'"]) {
  printed.push("command failed (exit 2): /bin/sh -c " + cmd + "\nfailed here\nnoise")
}
for (const before of ["", "# runs 'here'.\n", "ignored\n".repeat(12)]) {
  const command = "command failed (exit 7): sh -c " + before +
    "bash -e -c 'echo earlier\n__smithers_ci_step() {\n}\n__smithers_ci_step '\\''echo abc\nexit 7'\\'''"
  printed.push(command, command + "\nthe widget broke", command.slice(0,-5) + "\nstill command")
}

const values = []
for (const word of ["API_TOKEN", "SECRET_KEY", "X_PASSWORD", "DB_PASS", "PGPASSWORD", "MYSQL_PWD", "ENCRYPTION_KEY",
  "SECRET_VALUE", "ACCESS_KEY", "SSH_KEY", "DEPLOY_KEY", "credentials", "team_token", "api_key", "TOKEN_FILE",
  "TOKEN_EXPIry", "MAX_TOKENS", "SECRET_NAME", "AUTH", "IGNORED", "token", "APIKEY", "GPG_PASSPHRASE"]) {
  for (const body of ["example", "two words", "'quoted words'", "\"esc\\\"aped\"", "\"multi\nline\"", "$REF", "'$REF'", ""]) {
    values.push("before " + word + "=" + body + "; after")
  }
}
for (const [prefix,n] of [["ghp_",20],["gho_",20],["ghu_",20],["ghs_",20],["ghr_",20],["github_pat_",20],
  ["sk-",20],["sk_live_",10],["rk_test_",10],["xoxb-",10],["AKIA",16],["npm_",30]]) {
  for (const size of [n-1,n,n+4]) values.push(prefix + "Q".repeat(size) + " end")
}
for (const prefix of ["--token ", "--passwd=", "--api-key=", "Authorization: Bearer ", "authorization: Basic ",
  "X-API-KEY: ", "curl example -u user:", "curl --user=name:", "mysql -p", "mysqldump -u fake -p"]) {
  for (const suffix of ["example", "$REF", "\"quoted\"", ""]) values.push("before " + prefix + suffix + " after")
}
values.push("https://user:synthetic@invalid.test/x", "postgres://user:$REF@invalid.test/db",
  "-----BEGIN FAKE PRIVATE KEY-----\nsynthetic\n-----END FAKE PRIVATE KEY-----\nafter",
  "-----BEGIN PRIVATE KEY-----\nunfinished", "curl -x example | curl -u name:example", "credential-free")
const fields = []
for (const key of ["GPG_PASSPHRASE", "NPMTOKEN", "PWD", "PASS", "DB_PASS", "webhook_url", "ALERT_WEBHOOK",
  "API_KEY_FILE", "apiKey", "TOKEN_COUNT", "ssh_key", "other"]) {
  for (const value of ["example", "", "$REF", "$" + "{{ matrix.x }}", "https://invalid.test/path",
    "https://hooks.invalid.test/example", "https://invalid.test/api/webhooks/test", "https://invalid.test/" + "x".repeat(20)]) {
    fields.push([key, value])
  }
}
const documents = [{a:["TOKEN=one",1,null,true],"TOKEN=two":{b:"TOKEN=three"}}, ["public", {}]]
const names = [
  ["a", {step:"build",command:"npm install --silent",after:2,variantOf:"other"}],
  ["b", {step:"test",command:"uv run demo"}],
  ["c", {step:"\n",command:""}]
]
const rows = ["a","b","c","d"].map((label,i) => ({label,key:"k",status:"failed",durationMs:25,
  exitCode:[137,-1,7,0][i],error:"check failed\nmore",fix:"repair",command:"example",
  notStored:i===2?"ignored, with no go.sum to say what it fetches":"it opened a network connection (uv to invalid.test)",
  notReused:"file changed",attempts:[{passed:false,durationMs:12}]}))
const runs = [{results:[],commit:"aaaaaaaa"}, {results:rows,commit:"bbbbbbbb"}]
for (const status of ["skipped","cancelled","failed","ran","hit","failed"]) {
  runs.push({results:rows.map(({notStored, ...row}) => ({...row,status})),commit:"cccccccc"})
}
runs.push({results:[{label:"d",key:"",status:"failed",durationMs:51,error:F.noProgress(0.1)}],commit:"dddddddd"})
console.log(JSON.stringify([
  compare("reasons", {diagnostics, messages, tails}),
  compare("printed", {printed, signals:[...Object.keys(constants.signals), "SIGNOPE"]}),
  compare("privacy", {values, fields, documents}),
  compare("results", {names, runs, numbers:[0,1,31,32,126,127,249,250,999],minutes:[0.05,0.1,1,2,60]})
]))
