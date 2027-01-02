# p11lab/check

Tests a PKCS #11 module in GitHub Actions with
[pkcs11-check](https://github.com/mingulov/pkcs11-check). The page of the run shows what broke,
what got worse since an earlier version, and how to repeat it.

```yaml
# One module, one disposable token.
name: PKCS11
on:
  push:
    branches: [main]
  pull_request:
permissions:
  contents: read

jobs:
  check:
    runs-on: ubuntu-latest
    timeout-minutes: 60
    env:
      SOFTHSM2_CONF: ${{ github.workspace }}/softhsm2.conf
    steps:
      - uses: actions/checkout@v7
      - name: Build the module
        run: make # your build, here it makes build/libsofthsm2.so
      - name: Make a token that can be thrown away
        run: |
          mkdir tokens
          echo "directories.tokendir = $PWD/tokens" > softhsm2.conf
          softhsm2-util --module build/libsofthsm2.so --init-token --free \
            --label test --pin 1234 --so-pin 5678
      - uses: p11lab/check@v1
        with:
          module: build/libsofthsm2.so
          pin: "1234"
```

Your job builds the module and makes the token; the action does the rest. The tests write to the
token and delete from it, so use one that you can lose. Linux, macOS and Windows work.

## Inputs

Only `module` is needed.

| Input | Meaning |
|---|---|
| `module` | Path of the PKCS #11 module |
| `pin`, `so-pin` | PINs for the checker. Empty keeps `P11TEST_PIN` and `P11TEST_SO_PIN` of your job |
| `slot` or `uri` | Which token: its position among the slots with a token, or its URI |
| `worker-config`, `workers` | Several tokens that share the tests, see below |
| `marker`, `match` | Which tests: a marker such as `smoke`, a name pattern. Empty runs all |
| `skip-slow`, `destructive` | `true` leaves out slow tests, or adds those that can spoil a token |
| `timeout`, `time-factor` | Seconds for one test, and a factor for all limits on slow tokens |
| `interface` | Version of the PKCS #11 interface |
| `profile` | `full` also measures what each mechanism does |
| `fetch-data`, `data-dir` | Known-answer vectors: `all` or names such as `wycheproof cctv`, or your own folder |
| `fail-on-findings` | What makes the step red: `auto` (default), `true` or `false`, see "What the results mean" |
| `report-only` | `true`: the step is green when the run is complete, whatever it found. For jobs that only collect |
| `known-failures` | List of reviewed failures and deviations, which are then no news. Each report has a `known-failures.toml` to start from |
| `baseline`, `since` | Earlier reports to compare with, see below |
| `require-baseline`, `save-baseline` | `true` fails without a usable baseline; `auto`, `true` or `false` for saving |
| `id` | Name of this build. Empty: the job and its matrix values |
| `sha`, `ref-kind` | Commit of the module and its kind (`head`, `merge`), if it is not the checkout |
| `crypto-backend`, `backend-family`, `build` | Facts about the build that the checker cannot see |
| `summary` | `folded` (default), `full` or `false` for the page of the run |
| `artifact-name` | Name of the report. Empty: `pkcs11-check-` and the id |
| `checker` | Version, wheel or folder of pkcs11-check. Default: the newest 0.x from 0.5.2. `installed`: the one on `PATH`, for runners without a network |

Settings of the checker that have no input can be set with `env` on the job or the step. For example,
with `P11TEST_WATCH_READS: "false"` a read beside the data of a call is no finding. Use it if another
program on your runner reads the memory of the tests, and such findings make no sense. Writes are
still found.

## What the results mean

- **passed**: the module did what the standard says.
- **failed**: the module did something wrong.
- **deviation** (`xfailed` in the outputs): the module differs from the standard in a milder way. For
  example, it offers a mechanism and then refuses it with a clean error. Nobody expects that, and
  it is not OK: look at it.
- **skipped**: not tested, for example because the module does not offer it.

| `fail-on-findings` | `auto` | `true` | `false` |
|---|---|---|---|
| Passed in the baseline, and now a failure, a deviation or skipped | red | red | warning |
| Another failure, new or old, or without a baseline | warning | red | warning |
| Another deviation, new or old, or without a baseline | warning | warning | warning |
| A failed test that neither the list of `known-failures`, if you give one, nor the baseline has | red | red | warning |
| A failure or deviation in that list | green | green | green |
| A crash, a hang, a lost token or an incomplete run | red | red | red |

A warning is a green step with `review` = `true`. GitHub shows the heading beside the run, and the
page says what to look at. The page has the causes of the failures and of the deviations, because
many tests can show one fault.

With `report-only: "true"` the action only collects: the step is green when the run is complete, also
with failures and crashes. An incomplete run and an error stay red. The output `result` still says
`fail`. Use it for the builds of a matrix, and let `p11lab/check/compare` decide or show.

## The page of one build

One step with `uses: p11lab/check` makes a whole page. It shows, from top to bottom:

- the module, its crypto library, the result, and the numbers: mechanisms, functions, calls, tests
- what the module can do, one line for each family such as AES or RSA
- crashes and failures, the worst first, each with a command that repeats it
- deviations from the standard, by kind, with what each kind means
- each mechanism with its key sizes and operations, if `profile` is on
- why tests did not run

With a `baseline`, its numbers stand below those of the build, and what got worse or is new comes
first. For a page that only shows a build and does not judge it, set `report-only: "true"`.

After 10 crashes in one test file, the rest of that file is left out and the run is incomplete. To
run everything, set `P11TEST_MAX_CRASHES_PER_FILE: "0"` in the `env` of the step.

The `known-failures.toml` of a report has the failed tests only. A deviation that you have looked at
and accept can be added
[in the same form](https://github.com/mingulov/pkcs11-check/blob/main/docs/ci.md#failures-and-deviations).

**Without a baseline, `auto` is green although tests fail**: nobody knows yet whether that is new.
To make it red, either

- set `fail-on-findings: "true"`: each failed test is red;
- or give a list of `known-failures`: each failed test that is not in it, and not in the baseline
  either, is red;
- or set a `baseline`: what got worse is red. With `require-baseline: "true"`, a missing one is too.

**A new version of the checker makes the baseline useless for a while.** The action takes the newest
checker, and reports of two versions are not compared, because the tests and their verdicts differ.
Until your branch has a report of the new version, `auto` is green with `REVIEW` and `NOT COMPARED`,
also if your module got worse. A crash or an incomplete run is red all the same. To be strict there
too, use `known-failures`, which works with each version, or `require-baseline: "true"`, or keep one
version with `checker: pkcs11-check==0.5.2` and raise it yourself.

## Outputs

`result` (`pass`, `fail`, `error`), `headline`, `review` (`true`: green, but look at it),
`incomplete`, `regressions`, the numbers of tests
`passed`, `failed`, `crashed`, `timeout`, `skipped`, `xfailed`, `error` and `total`,
`baseline-status`, `since-status`, `report-dir` and `artifact-url`. `xfailed` is the number of
deviations.

The report is uploaded after a failure too, and after a job that was cancelled or ran out of time.
Such a run is `fail` or, if no test had ended yet, `error`, and it is `incomplete`. If it had no
time for its page, the next step makes it. For that, set `timeout-minutes` on the job: with a limit
on the step of the action itself, GitHub leaves no time to upload.

## Baselines

`baseline` decides, `since` is only for reading. Both take the same values:

| Value | Earlier version |
|---|---|
| `base` | Base of the pull request or merge queue, or the commit before the push |
| `branch:NAME`, `tag:NAME` | That branch or tag |
| `release`, `release:3.5.x` | The highest tag `vX.Y.Z`, or the highest of a line. For a tag under test: the one before it |
| a folder | A report that you fetched. Write `./release` for a folder with the name of a keyword |

```yaml
      - uses: actions/checkout@v7
        with:
          fetch-depth: 0 # for branch:, tag: and release
      - uses: p11lab/check@v1
        with:
          module: build/libsofthsm2.so
          baseline: base
```

- A push to the default branch and a tag save their report in the cache of the repository. For
  other branches, set `save-baseline: "true"`.
- Only the report of exactly that commit is used. If there is none, the page says NOT COMPARED and
  why. The reasons are a commit that was not checked, other settings, another version of the
  checker, or a cache that GitHub has removed, usually after 7 days without use.
- A report is found again by `id`, matrix values and the choice of tests. Without an `id`, also by
  workflow file, module path and slot. Give an `id` if the module path changes with each run.
- A cache of a tag is not visible to other branches. To compare with a release for longer, attach
  its report to the release: [release.yml](examples/release.yml).

## Several tokens, several builds

- **Workers** share the tests of one run, each with its own token.
  [workers.yml](examples/workers.yml) makes three SoftHSM2 stores with
  [prepare-softhsm.sh](examples/prepare-softhsm.sh). One token that two workers share gives wrong
  results.
- **A matrix** runs all tests for each build. `p11lab/check/compare` then makes one page:
  [matrix.yml](examples/matrix.yml).
- **A release and your branch**, both built in the same run:
  [against-release.yml](examples/against-release.yml).

The page has one column for each build, in the order of `expected` or of `reports`. With two builds,
put the older one first: the page begins with what passed there and does not pass with the other one.
It only shows differences. With `report-only: "true"` it is green as soon as all reports are there
and complete. If worse results have to make the job red, give `baseline` instead, as below. Both
reports then need the same `id`.

```yaml
      - uses: p11lab/check/compare@v1
        with:
          artifacts: pkcs11-check-*
          expected: ${{ needs.plan.outputs.builds }}
          jobs-result: ${{ needs.test.result }}
```

`actions/cache` does not save anything in a job that becomes red. A library that takes long to
build needs `actions/cache/restore`, and `actions/cache/save` before the check, as in the example.

`compare` takes the `artifacts` of this run, or `reports` with one folder in each line. `expected`
is a JSON list of ids: a missing one fails. So does a `jobs-result` that is not `success`. If all
reports are there and one of them is red, that explains a failed job, and the page is complete. Instead
of these two, a single report can have `baseline`, `since` and `require-baseline`, with the folders
of earlier reports. `known-failures`, `fail-on-findings`, `report-only`, `summary`, `artifact-name`
and `checker` work as above, and so do `result`, `headline`, `review`, `incomplete`, `regressions`,
`report-dir` and `artifact-url`.

If a workflow calls the same reusable workflow twice, give each call its own `id`.

## A module with its own OpenSSL

A process has only one `libcrypto.so.3`. If the Python of the checker has loaded that of the
system, a module that was built with another OpenSSL 3 gets it too, and its `RPATH` does not help.
The action therefore installs the checker with a Python that has its OpenSSL inside. With
`checker: installed` it is the Python that you chose: the page warns if it took the place of the
library of the module, and the run is then incomplete. On Windows, also the Python of the action
comes with `libcrypto-3-x64.dll` (`libcrypto-3-arm64.dll` on ARM), so give a library of the module
another name or link it statically.
[More](https://github.com/mingulov/pkcs11-check/blob/main/docs/ci.md#a-module-with-its-own-openssl).

## Trust and limits

- The module runs in your job with the rights of your job. Do not give secrets to a job that
  builds code of strangers; pull requests from forks get none, and then run without a PIN.
- The PIN goes to the checker as an environment variable, never as an argument or into a file.
  GitHub hides it in the log only if it is a secret.
- The action needs no permissions beyond `contents: read`. It uses `bash`, `git` and what every
  runner has; the checker is installed with [uv](https://docs.astral.sh/uv/), away from your Python.
- Reports have the names and versions of module and token. Everybody who can read the repository
  can download them.

## From pkcs11-check-action v1

| Before | Now |
|---|---|
| `marker` was `smoke` | Empty: all tests. Set `marker: smoke` for the short run |
| `pin` was `1234` | Empty. Set it |
| `baseline: branch` | `baseline: base` |
| `release:<glob>` | `release:X.Y.x` or `tag:NAME` |
| `version` | `checker: pkcs11-check==0.5.2` |
| `args` | `timeout`, `time-factor`, `skip-slow`, `destructive`, `interface`. For all others, call `pkcs11-check ci` in a step of your own |
| `profile: false` or `quick` | `off` or `full` |
| `attach`, earlier reports from releases and artifacts | [release.yml](examples/release.yml) |
| `rollup`, `compare` | `p11lab/check/compare` |
| shards | Workers, or a matrix over `marker` |
| A failed test that the baseline does not have was red | It is shown for review. `fail-on-findings: "true"` makes it red |

The framework lists [all differences in the result](https://github.com/mingulov/pkcs11-check/blob/main/docs/ci.md#changes-from-pkcs11-check-action-v1).

## License

[MIT](LICENSE-MIT) or [Apache 2.0](LICENSE-APACHE), as you like.
