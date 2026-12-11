# Versioned controlled-terminology cache

Place approved AGROVOC or FAOTERM JSON snapshots in this directory. Each file
may be a list of records or an object containing a `records` list. Recommended
fields are `source`, `identifier`, `preferred_label`, `alternative_labels`,
`language`, and `snapshot_version`.

The runtime never treats these records as policy evidence. If no approved
snapshot is installed, the service still supplies same-document occurrences;
material ambiguity must remain unresolved rather than guessed.
