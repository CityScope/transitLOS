# Keeping city maps small

Every transitLOS city map (and so every study built on it) applies the same size rules. They are defaults, not options to set per study.

| Rule | Where | Effect |
|---|---|---|
| Tile zoom cap 16 | `fancymaps.map.layer_options.MAX_NATIVE_TILE_ZOOM` (env `FANCYMAPS_MAX_NATIVE_TILE_ZOOM`) | Tiles are written up to zoom 16; MapLibre stretches the last tile at higher zoom. |
| Lean tile columns | `transitlos.map.build.census_attrs.lean_fields` | Census and H3 tiles (except the grid the statistics use) keep the simplified census, plus the 10 columns most correlated with level of service and the 10 most correlated with density that are not already kept. |
| Per-polygon popup files | `results/census_attrs/<level>/<bucket>.json` | All other columns are fetched by the popup on click, for levels at global level `section` or coarser. Block-tier levels have none; their popup shows the next coarser level. |
| Circles from the hexagon tiles | `HierarchyMap.symbol_source_group` (geohierarchy), `circle_symbols_js.js` | The circles view has no tile set: each circle is an SDF icon at the centre of the hexagon, drawn from the hexagon tiles. The page keeps using `circle-*` paint; a small client shim maps it to icon size, colour and opacity. The size and opacity drop-downs offer the columns the hexagon tiles carry. |
| Grouped buildings at low zoom | `fancymaps.tiles.buildings.write_building_tiles` | `buildings_lo.pmtiles` holds one box per H3 cell for zooms 12-13. |
| Census zoom bands | `studytools.pipeline.checkpoints` | Census levels are ordered coarse to fine so each level gets its own band. |

The complete column set is kept only for the statistics grid.
