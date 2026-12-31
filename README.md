# p11lab/check

GitHub Actions for running `pkcs11-check` against a prepared PKCS #11 module and comparing the resulting reports.

The planned entry points are `p11lab/check` for a test run and `p11lab/check/compare` for saved reports or a workflow matrix. The caller builds the module and prepares disposable tokens. The checker owns the evidence, reports, and CI decision. The Actions install the checker, obtain and publish artifacts, and surface its decision in GitHub.

This checkout contains the [delivery plan](docs/superpowers/plans/2026-12-31-check-action.md). It records the upstream dependencies, the decisions to settle before fixing the interface, and the acceptance cases for both Actions.
