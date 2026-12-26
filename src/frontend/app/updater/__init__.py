"""
app/updater — online updates from GitHub Releases, with no Qt in here.

One update has two halves, looked for and installed together:

  program   a release tagged v<version>: the program-only installer, checked
            against the release's SHA256SUMS, then run (visibly) to upgrade
            this install in place (program.py)
  data      the data_manifest.json of that release, or of data published on
            its own since (tag data-<version>): every data pack file with its
            sha256 and the commit holding them; only the files that differ
            from this install are downloaded, verified, and applied through
            app/updates.py (backups, undo) (data.py)

With a new program the data waits for it, and is applied at its first start
(pending.py). Without one it is applied in the running mod.

Where they live (repo, tag prefix, asset names) is configuration (sources.py):
app_data/update_sources.json, overridable in config.ini [Updates]. The data
files are fetched from wherever the data manifest says (repo + commit +
prefix).

Nothing here rewrites the program's own files or runs anything hidden: see
program.py for why that matters (antivirus heuristics).
"""
