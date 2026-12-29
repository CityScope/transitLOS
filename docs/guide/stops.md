# Stops and cache

## Stop speed

| Argument | Default | Meaning |
|---|---|---|
| `speed_method` | `"straight"` | straight-line distance, or `"shape"` (along the route) |
| `window_min` | `15` | minutes on each side of the stop |
| `window_direction` | `"both"` | sides of the stop used |

Computed by `Feed.get_window_distances` of pyGTFSHandler.

## Cache

Nothing is written to the current folder. Pass `cache_dir=` to keep street networks, or set the root shared by all the packages: `geohierarchy.set_cache_root(path)` or `PTLOS_CACHE_DIR` (default: a temporary folder).
