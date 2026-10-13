# VEGAS occurrence markers

New VEGAS exports omit occurrence markers whose base event type is exactly
`kill` or `death`, compared without regard to letter case. These project markers
do not move with subsequent edits to VEGAS media events.

Filtering applies both when generating `event_markers` in the export JSON and
when converting JSON into the bridge TSV. The latter also protects new VEGAS
exports created from older JSON that still contains these occurrence markers.
The JSON input to the bridge is read without modification.

The base `type` (or legacy `event_type`) controls filtering. Labels and tags do
not: a Kill labeled `Kill + Headshot` is omitted, while a separate Headshot is
retained. Headshot, First Blood and all other distinct event types retain their
labels, source timestamps and mapped timeline timestamps. This is an exact type
filter; types merely containing the word kill are unaffected.

Clip regions, clip timing, overlap, slow motion, categories and export selection
remain unchanged. The complete `kills` event list in export JSON, the review
database and all markers displayed inside PrecutTool are retained. No migration,
cleanup or modification of previously created `.veg` projects is performed.

Regression coverage: export filtering and preserved database events, source-FPS
slow-motion mapping for retained markers, legacy bridge filtering, independent
labels, preserved clip rows and unchanged original JSON/project fixture bytes.
