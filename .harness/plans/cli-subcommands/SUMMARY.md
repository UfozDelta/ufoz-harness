What: subcommand forms land|status|lint|relock-only <slug>, pending, stats; old --flag forms stay as aliases.
Files: .harness/runner/cli.py (SUBCOMMANDS, normalize_argv, epilog); .harness/hooks/git_guard.py, .pi/extensions/deny-match.ts (block land subcommand) + their tests; tests/test_cli_subcommands.py; agent docs; README.md, docs/FLOWS.md, docs/flows.html, docs/session-flows.html, packages/ufoz-harness/README.md, kit_readme.md.
Wiring: main() calls normalize_argv(argv) before parse_args; a leading subcommand becomes --<name>, rest passes through.
BUILD: pass (no build script)
