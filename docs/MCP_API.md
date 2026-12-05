# Local MCP for PrecutTool

PrecutTool exposes its local application through a Streamable HTTP MCP endpoint. The server uses the same validated application routes, records, queue, layout services, assembly services, SQLite database and desktop maintenance bridge as the GUI.

## Connect

In **Settings → AI & MCP Integration**, enable full-control local MCP. The status shows the exact loopback endpoint. Use **Copy connection with token** to copy a client configuration for the current endpoint. Use the exact endpoint shown by the running app. The configured local port may differ between installations.

The endpoint requires the private bearer token from that connection. Clients should send JSON requests with `Accept: application/json, text/event-stream`. The client performs the MCP initialize handshake, lists tools and calls tools using their published schemas. Do not copy the token into source control, support logs or an untrusted client.

A client configuration has this shape.

```json
{
  "mcpServers": {
    "precuttool": {
      "url": "http://127.0.0.1:8765/agent/mcp",
      "headers": {
        "Authorization": "Bearer <private token copied from PrecutTool>"
      }
    }
  }
}
```

Use the endpoint and token shown by the running app because the port can be changed in local configuration. Disabling MCP stops the endpoint. Rotating the token invalidates clients using the old token.

## Access model

MCP is disabled until enabled in PrecutTool settings. Once enabled, the authenticated local connection has full PrecutTool control. There are no partial per-operation scopes or repeated confirmation prompts. An explicit tool call authorizes its requested application operation. This includes editing and removing application records, project changes, database writes and desktop maintenance.

MCP listens on loopback. The server does not upload media or project data. A separately selected AI client may process data according to its own configuration, so verify how that client handles returned images and text.

## Capability map

| PrecutTool capability | MCP tools |
| --- | --- |
| Discover version and full-control status | `get_capabilities` |
| Browse projects, sources, clips, events and queue state | `list_projects`, `list_sources`, `list_clips`, `list_source_events`, `get_detection_queue_status` |
| Edit clips and detection jobs | `trim_clip`, `set_clip_review_flag`, `queue_detection`, `cancel_detection` |
| Move registered sources between projects or relink a moved file | `move_project_sources`, `relink_source` |
| Read and edit layout presets and export assembly drafts | `list_layout_presets`, `read_layout_revision`, `create_layout_preset`, `update_layout_preset`, `read_assembly`, `save_assembly` |
| Preview a real source frame | `preview_source_frame`, which returns MCP image content |
| Inspect or run any registered application operation | `list_app_operations`, `run_app_operation` |
| Call any registered PrecutTool API route with its normal request validation | `call_application_api` |
| Read processing profile and diagnostics | `get_processing_profile`, `get_processing_diagnostics` |
| Update validated processing preferences for the next job | `update_processing_profile` |
| Inspect active database and managed backups | `list_database_files` |
| Query the active database, a managed backup or an explicit local SQLite file | `query_database` |
| Execute one write or schema statement against an explicit local SQLite file | `execute_database_sql` |
| Apply a transaction containing up to 100 parameterized statements | `execute_database_batch` |
| Restore a backup, clear temporary cache, reveal an item or restart the app | `restore_database_backup`, `clear_temporary_cache`, `reveal_library_item`, `restart_application` |
| Read bounded application-log ranges | `list_application_logs`, `read_application_log` |

The exact input schemas and available operations are returned by `tools/list` and `list_app_operations`. Use stable IDs from the list/read tools. Paginated tools return `next_after_id` where more records are available.

## Application routes and outputs

`call_application_api` accepts a method, a path beginning with `/api/`, and optional JSON query and payload objects. It only dispatches routes registered by PrecutTool and uses the same validation and database-backed handlers as the GUI. Desktop-only actions use the typed host tools above. Large binary API results should use `output_path`; overwriting an existing file requires `overwrite=true`.

`run_app_operation` uses names and parameter schemas published by `list_app_operations`. It is useful for common project, review, export, settings and library actions. New registered API routes are also available through `call_application_api`.

`preview_source_frame` returns the requested source frame as JPEG image content, with time in source seconds. It only reads a registered source. It does not create an image from unregistered paths.

## Database operations

`query_database` accepts one read-only SQLite query and returns column names, bounded rows and a truncation flag. Omit the path to use PrecutTool's active database, or supply an explicit path to any existing local SQLite file the app process can access.

`execute_database_sql` executes one write or schema statement. `execute_database_batch` runs up to 100 parameterized statements in a single transaction. Both default to the active PrecutTool database and accept an explicit path to an existing local SQLite file. PrecutTool creates a verified backup before writing, then checks SQLite integrity and foreign-key consistency. Failed statements or checks roll the transaction back. Transaction-control statements, `ATTACH`, `DETACH`, `VACUUM`, direct PRAGMAs and unsafe file-loading SQL functions are rejected. Use application operations for normal Precut data edits because they also update derived state and notifications.

## Jobs, conflicts and recovery

Detection and export remain owned by the application job managers. Queueing detection returns the application job result. Use `get_detection_queue_status` and the detection API routes to inspect progress, pause, resume or cancel work. Layout revisions and clip trims use expected revisions or expected bounds, so stale edits return a conflict rather than silently replacing newer work.

Database restore uses the desktop snapshot, rollback and health-check workflow. A failed restore leaves its recovery snapshot available. Cache cleanup does not remove source media or project records. Restart asks the desktop shell to restart the app and backend.

## Troubleshooting

- If the endpoint is disabled, enable MCP in **Settings → AI & MCP Integration**.
- If authentication fails, copy a fresh connection from the app. A token rotation invalidates the previous token.
- If the server cannot bind, check that the configured review host is a loopback address and that the configured port is available.
- If a tool reports a revision conflict, reread the affected project, clip, layout or assembly and retry against the returned revision.
- If a source is missing, use the app's registered source listing and relink it to the moved file. Relinking preserves the video ID and its associated clips and events.
