"""Account-free cluster setup; repeated invocations reuse or resume the same cluster."""

from santa_line_infra.ephemeral import main

if __name__ == "__main__":
    raise SystemExit(main())
