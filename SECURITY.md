# Security

## Report privately

Use **Security → Report a vulnerability** on GitHub when available. Otherwise,
request a private contact channel from the maintainer through GitHub
without describing the vulnerability publicly.
Keep vulnerabilities, private scores and credentials out of issues and discussions.

Include the Clefcore and Python versions, operating system, affected command,
impact and a minimal synthetic example. During the alpha series, fixes target
the latest development revision. Older snapshots have no separate patch branch.

## Offline use and trust boundaries

With Python and the core wheel installed, creating, editing, validating and
exporting scores work locally without a network connection. To install from
a local wheel, run `python -m pip install --no-index --no-deps path/to/file.whl`
with the actual wheel path. Prepare any optional dependencies separately.

Use a restricted working directory for untrusted files. A project may retain
earlier versions of deleted material. Review exports before sharing them.
The local MCP server can access files with the permissions of its process.
Use trusted clients and restrict access to the intended project directory.
Optical recognition runs a separate executable. Check its origin, permissions
and network behaviour before giving it a score.
