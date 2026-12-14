# v0.5.0 release checklist

The release packages the public MCP preview and offline report installation
verification shipped to `master` in #157 (`55b94b5`). The version preparation
starts from the corresponding `develop` tree at `4573417`.

## Candidate checks

- Run Ruff, the offline test suite and the GitHub CI and package installation
  workflows on the preparation and promotion PRs.
- Build the candidate wheel and sdist. Install the wheel in a clean core
  environment and the sdist with the reporting extras, then run
  `scripts/check_installed_package.py` in each environment.
- Verify the `tuik-mcp-public` entry point with local readiness and MCP
  initialization. The public HTTP integration tests use recorded fixtures.
- First deployment evidence for #157 records four public tools and three rows
  from a verified official CSV. Release packaging uses local and fixture-backed
  application checks.

## Promote and publish

1. Merge the preparation PR into `develop` after review and CI.
2. Merge the reviewed `develop` → `master` promotion with a merge commit.
3. Create and push an annotated `v0.5.0` tag on the exact `master` merge SHA.
4. Build the wheel and sdist from a clean checkout of that tag. Verify their
   installed package versions and write `SHA256SUMS`.
5. Publish the [release notes](releases/v0.5.0.md), wheel, sdist, checksums and
   package verification record on GitHub.
6. Check the Render Deploys page for the promoted `master` commit. Render
   redeploys the service from `master` after CI passes.
