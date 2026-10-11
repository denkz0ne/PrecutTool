# Review flags and global playback

User-approved direction for issue #20: Lightroom-inspired icon flags, with short labels/tooltips, in one action strip between preview and timeline. Mouse and configurable keyboard shortcuts. Space plays/pauses globally outside text entry; plain Space never selects a focused list item. Ctrl+Space and Shift+Space toggle the focused item's batch selection.

Preserve source media, owner database, project identity, clip ranges/tags/notes, detector proposals, X/C boundary commands, history and reversible Used handling. No owner profile changes during development. Existing states retain meaning; add rejected as an additive clip decision supported by validation and reconnect normalization, excluded from automatic chosen export. No schema columns or destructive migration. Older versions do not recognize rejected; local backup/restore remains available. Existing export history remains durable regardless of flag changes.

Pick=P (selected), reject=Shift+X (rejected), clear=U (draft), Maybe=M (candidate). Used displays a picked flag plus an exported indicator, and can be reclassified explicitly. Source reviewed/unreviewed is a separate action in the same strip. No automatic advance; Previous/Next are explicit. Do not auto-save unsaved inspector edits as a side effect of changing flags: update only clip state through the API.

Verify flags persist across reconnect, export exclusion, no metadata loss, previous/next, responsive/scale layout, Space on row/button/checkbox across workspaces, modifier selection, text entry, key repeat and shortcut capture. Build local Windows release after source/native acceptance, independent review and CI.

Schema version 3 protects the new decision: upgrade snapshots existing databases into adjacent backups; old applications refuse the newer version. Restore the snapshot with the newer app before any downgrade.
