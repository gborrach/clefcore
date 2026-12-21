# Changelog

## 0.1.0a2

- Add compatibility fixtures from the first published alpha.
- Retain explicit incoming and outgoing excerpt ties in imports and project history.
- Preserve shorter untied chord members in spare voices and diagnose contradictory durations.
- Preserve nested repeat playback order and close unambiguous ending stops without a number.
- Reduce generated invisible rests through compact binary grouping and stable primary voices across staves.
- Improve package description links and badges.

### Alpha limitations

Review import diagnostics for mixed-duration chords with contradictory durations,
ties, tuplets or no spare voice. Repeat expansion follows supported explicit
navigation and may need manual review when restart marks or alternate endings are
ambiguous. Generated invisible rests can fill gaps required by voice continuity.
Project files, commands and APIs may evolve during the alpha series.

## 0.1.0a1

First alpha for Python 3.10 through 3.15. The project format, Python
API and commands may change during the alpha series. Keep original scores and
back up projects before upgrading.

### Highlights

- Create and edit scores through the CLI, Python API or local MCP server.
- Validate edits as atomic batches and inspect, tag and restore project versions.
- Import MusicXML, compressed MusicXML and MIDI. Review import diagnostics
  before editing scores that use unsupported notation.
- Export MusicXML, MIDI, Humdrum `**kern` and lossless Clefcore text.
- Install optional extras separately for rendering, additional import formats,
  performance alignment and matching.
- Preview and apply selected score repairs, including overlapping hairpins.
- Merge edits to a common base, invert batches, join independent scores and
  overlay parts on a shared timeline.
- Preserve custom beams, instrument changes, additive meters and movement
  boundaries in supported MusicXML packages.
- Reuse validation results for repeated musical sections.

### Alpha limitations

Review imported scores for differences in absolute timing, repeat expansion,
invisible rests and ties at excerpt boundaries. Structural changes to the part
set or bar grid require manual reconciliation before a three-way merge.
