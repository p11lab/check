# p11lab/check

Run `pkcs11-check` against a prepared PKCS #11 module, and compare the resulting reports in GitHub Actions. The checker evaluates the evidence and writes the verdict. The Actions install the checker, pass its inputs, and publish its reports.

This implementation is in local review. Use a checker built from the companion `pkcs11-check` branch with `ci` and `pkcs11-check-report compare` available. In the workflows below, replace `<reviewed-ref>` with a commit that contains these Actions. Keep one checker build and test corpus across the jobs of a matrix.

## Check one build

Build the module and prepare a disposable test token before calling the Action. Keep the token's storage separate from the report directory. The default target is slot position `0`.

```yaml
- uses: p11lab/check@<reviewed-ref>
  with:
    checker: installed
    module: build/libsofthsm2.so
    id: linux-openssl
    pin: ${{ secrets.TEST_PIN }}
    marker: smoke
```

`checker: installed` is the current default. It uses the caller's `pkcs11-check` and `pkcs11-check-report` on `PATH` and supports a prepared offline runner. You can also set `checker` to an exact package version or a local wheel. The wrapper uses Bash and `jq`.

`fail-on-findings: auto` gates confirmed changes against a usable `baseline` and shows ordinary failures for review without one. `true` also gates unaccepted test failures. Set `require-baseline: 'true'` when absence of comparable evidence must fail CI. `since` adds a comparison for reading. A report contains `ci.json`, `summary.md`, `page.md`, and the available original evidence. The Action exposes `result`, `incomplete`, `regressions`, `report-dir`, and `artifact-url`. Use `summary: 'false'` to suppress the GitHub job summary while retaining the artifact.

## Provide baselines and vectors

`baseline` and `since` accept an explicit report directory or a reference such as `base`, `branch:main`, `tag:v2.7.0`, or `release:3.5.x`. `base` uses the PR event's base SHA. To select releases or resolve named branches, check out their history and tags before building.

```yaml
- uses: actions/checkout@v6
  with:
    fetch-depth: 0
    persist-credentials: false
```

For automatic lookup, a trusted producer can set `cache-baseline: 'true'` with a pinned checker and the same variant and `cache-fingerprint` as the consumer. Set the fingerprint to an immutable checker identity when using a locally installed checker or a development wheel. Use `cache-namespace` to separate execution recipes. GitHub cache visibility depends on the producer ref. For a release report outside that scope, download the exact release asset in the caller workflow and pass its directory explicitly. [GitHub cache access rules](https://docs.github.com/en/actions/reference/workflows-and-actions/dependency-caching#restrictions-for-accessing-a-cache)

Use `fetch-data: all` to acquire the checker's pinned vectors. The Action tries the exact KAT cache, verifies a restored snapshot with the checker, and fetches into a fresh directory when verification fails. Trusted pushes can save verified snapshots. For a prepared offline runner, set `data-dir` and leave acquisition off. The caller can verify that directory with `pkcs11-check fetch-data --verify-snapshot --data-dir "$KAT_DIR" all`.

## Use independent workers

The [Linux SoftHSM2 preparation example](examples/prepare-softhsm.sh) creates separate stores and verifies the module sees each token. Run it from a caller-owned preparation step with a new directory and `TEST_PIN` in its environment.

```bash
dir=$(mktemp -d "$RUNNER_TEMP/p11lab-tokens.XXXXXXXX")
config=$(bash ./ci/prepare-softhsm.sh build/libsofthsm2.so "$dir" 3)
printf 'config=%s\n' "$config" >> "$GITHUB_OUTPUT"
```

Then use `worker-config: ${{ steps.tokens.outputs.config }}` and `workers: '3'`. `profile: full` measures the first worker's selected slot after a complete test run. Clean up the temporary stores on a persistent runner once execution finishes. For separate PINs, pass the environment variables named in the worker file. To scope those variables to the checker process, call `pkcs11-check ci` from a separate shell step after setup.

## Compare a workflow matrix

Give each test job a stable `id` and distinct `artifact-name`. Set `summary: 'false'` there and give the final job the same expected list that generated the matrix. Use `fail-fast: false` to retain reports from the other builds.

```yaml
compare:
  name: PKCS #11 / Compare
  needs: [plan, test]
  if: ${{ always() }}
  runs-on: ubuntu-latest
  steps:
    - uses: p11lab/check/compare@<reviewed-ref>
      with:
        checker: pkcs11-check==<released-version>
        artifacts: pkcs11-*
        expected: ${{ needs.plan.outputs.builds }}
        jobs-result: ${{ needs.test.result }}
```

For saved directories, set `reports` to a newline-separated list instead of `artifacts`. Two reports are peers unless you supply a `baseline`. The same comparison works offline with `pkcs11-check-report compare --output-dir comparison report-a report-b`. Keep the expected matrix job required if it is your PR gate.

The [delivery plan](docs/superpowers/plans/2026-12-31-check-action.md) records the checker dependency, policy decisions, and remaining qualification steps.
