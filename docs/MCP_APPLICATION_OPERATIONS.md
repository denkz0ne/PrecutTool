# Local MCP application operations

The project-management grant exposes source reassignments, hash-verified relinking and an allowlisted catalog of application actions. Enable it from Settings → AI & MCP Integration and restart before reconnecting. Existing read, Editor, Preview, and Developer permissions retain their original scope.

- `move_project_sources` takes the destination project ID and a list of video IDs with their expected existing projects. The transaction changes ownership on the original video rows. Events, clips, tags, notes, match links and recording times follow the same IDs. The source files are managed separately. Results are ordered by recording time.
- `relink_source` checks the size and SHA-256 of a missing source at the new path and keeps its ID. It can be used after moving files. It does not import or transfer ownership.
- `list_app_operations` lists operations for projects, scans, settings, detection, clips, renders and VEGAS. `run_app_operation` uses each operation's existing desktop API validation. It accepts known operation names only. Important destructive actions require the same explicit intent as desktop dialogs. The actual VEGAS launch is still done by PrecutTool.
- A source referenced by a current project assembly cannot be moved while that draft still points to it. Remove those references and retry. Existing export history stays with the original project.
- Host-only operations such as copying the MCP credential, picking a file, and restarting the app to restore a database remain desktop operations. Raw video streaming is not an MCP operation.

This change covers application API operations plus transfers and relinking. Actual desktop host operations, parity acceptance in the installed application, and owner validation for issue #41 are tracked separately.
