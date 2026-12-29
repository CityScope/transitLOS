"""What other headways would give a country: its level of service, transit share, vehicles and money under the three scenarios of the city maps, in every area of the ranking.

    scenarios.compute(spec, out, fit, curve, cells)     # data/scenarios/: factors.parquet (of every line), sections.parquet (change by section) and vehicles.parquet (by section)
    scenarios.add_to_map(spec, out)                      # the scenarios of the areas of its ranking

``dial``: every line runs twice as often (``scenarios.goals.DEFAULT_HEADWAY_X``). ``goal``: the cheapest increases of frequency that bring every inhabited cell to the level of service goal of its degree of
urbanization. ``share``: the same for its transit share goal. The search is one for the whole country, so a line that serves several units has one frequency. The scoring is the national fit.
"""
from __future__ import annotations

from typing import Iterable

import gzip
import json
import logging
from pathlib import Path
from typing import Dict

import numpy as np
import pandas as pd
import polars as pl
import shapely

from geohierarchy.h3_vector import cell_centres, cell_ids

from ..scenarios import goals as G
from ..scenarios import headway as hw
from ..scenarios.line_people import line_shares
from ..scoring import params as sp
from . import scenario_grid
from . import share_model as M
from .spec import CountrySpec

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from typing import Union

log = logging.getLogger(__name__)
SCENARIOS = ("dial", "goal", "share")
SPEEDS = ((5, 150, 15), (5, 150, 18), (10, 150, 40))   # usable speeds (km/h) of bus, tram and rail, and the usual one (access.city_net)


def folder(spec: CountrySpec) -> Path:
    """Folder of the scenario files."""
    return spec.data / "scenarios"


def _unzip(f: Path, kind: type) -> np.ndarray:
    return np.frombuffer(gzip.decompress(f.read_bytes()), kind)


def lines_of(web: Path) -> tuple:
    """The lines of the map's editor (``routes.json``) and the departures of every station, as :class:`access.headway_core.HeadwayNet` takes them."""
    info = json.loads(gzip.decompress((web / "routes" / "routes.json.gz").read_bytes()))
    kinds = (("dist", np.float32), ("tm", np.float32), ("t", np.uint16), ("route", np.uint16), ("sec", np.uint8), ("rank", np.uint8), ("part", np.uint8))
    cols, stations = {k: [] for k, _ in kinds}, []
    for key, tile in info["tiles"].items():
        raw, n, at = gzip.decompress((web / "routes" / f"dep_{key}.bin.gz").read_bytes()), tile["n"], 0
        for k, kind in kinds:
            cols[k].append(np.frombuffer(raw, kind, n, at))
            at += n * np.dtype(kind).itemsize
        stations.append(np.repeat(tile["s"], np.diff(tile["o"])))
    station = np.concatenate(stations)
    order = np.argsort(station, kind="stable")
    n = len(_unzip(web / "stop_lonlat.bin.gz", np.float32)) // 2
    return info["routes"], {**{k: np.concatenate(v)[order] for k, v in cols.items()}, "off": np.r_[0, np.cumsum(np.bincount(station, minlength=n))]}, info["window"][1] - info["window"][0]


def fleet(routes: list) -> np.ndarray:
    """Vehicles every line runs with today (``scenarios.headway.vehicles``: length, usual speed and headway of the line); 0 = unknown."""
    out = np.zeros(len(routes))
    for i, r in enumerate(routes):
        lo, hi, usual = SPEEDS[r["mode"]]
        if r.get("km") and r.get("th"):
            out[i] = hw.vehicles(1000 * r["km"], min(r["tv"], hi) if r.get("tv") and r["tv"] >= lo else usual, r["th"])
    return out


def people(spec: CountrySpec, fit: dict, used: np.ndarray) -> tuple:
    """``(cells, stations, walk)``: ``id, code, pop, smod`` of every cell of the country, its stations (numbers of the map's pack ``used``, -1 = none) and the walk's factor to each."""
    p, total = M.params(fit), len(pd.read_parquet(spec.scoring / "stations.parquet", columns=["lat"]))
    number = np.full(total + 1, -1, np.int32)      # the last one is that of no station (-1)
    number[used] = np.arange(len(used))
    cells, st, wk, most = [], [], [], spec.config().K
    for f in sorted((Path(spec.root) / spec.units_folder).glob("*/scoring/fit_cells_national.parquet")):
        code = f.parents[1].name
        c = pl.scan_parquet(f).select("h3", "pop").join(pl.scan_parquet(spec.downloads(code) / "h3_res11.parquet").select(h3=pl.col("h3_cell").cast(pl.String), smod=pl.col("urbanization_smod").cast(pl.Float64)).unique("h3"), on="h3", how="left", maintain_order="left")
        t = c.join(pl.scan_parquet(f.with_name("cell_stops.parquet")).with_columns(pl.col("h3").cast(pl.String)), on="h3", how="left", maintain_order="left").collect()
        k = sum(x.startswith("stop_") for x in t.columns)
        s = t.select(pl.col(f"stop_{i}").fill_null(-1) for i in range(k)).to_numpy()
        d = t.select(pl.col(f"dist_{i}").fill_null(65535) for i in range(k)).to_numpy().astype(float)
        more = ((0, 0), (0, most - k))      # a unit with few stations lists fewer
        st.append(np.pad(number[s], more, constant_values=-1))
        wk.append(np.pad(np.where((s >= 0) & (d <= M.WALK_MAX), sp.walk_decay(d, 1.0, 0, p), 0).astype(np.float32), more))
        cells.append(t.select("h3", "pop", pl.col("smod").fill_nan(0).fill_null(0).cast(pl.Int32), code=pl.lit(code)))
    c = pl.concat(cells)
    return c.with_columns(pl.Series("id", cell_ids(c["h3"]))).drop("h3"), np.concatenate(st), np.concatenate(wk)


def share_goal(level: np.ndarray, share: np.ndarray, wanted: np.ndarray, curve: dict) -> np.ndarray:
    """The level of service (0-1) each cell needs for a transit share: along the country's line from level of service to share, moved to pass through the cell's own share today."""
    from ..scoring.share_link import score_for_share, share_of

    logit = lambda x: np.log(np.clip(x, 1e-6, 1 - 1e-6) / (1 - np.clip(x, 1e-6, 1 - 1e-6)))   # noqa: E731
    lift = logit(share) - logit(share_of(100 * np.maximum(level, 0.01), curve))      # a cell without service stands at the foot of the line
    return np.where(share >= wanted, 0.0, np.maximum(score_for_share(wanted, curve, lift) / 100, level))


class Network:
    """The country's lines, people and scoring, ready to be asked what other headways give."""

    def __init__(self, spec: CountrySpec, out: Union[str, Path], fit: dict, curve: dict, table: Union[str, Path]) -> None:
        """
        Args:
            spec: The country.
            out: Folder of its map (after its editor and scoring packs).
            fit: The national fit.
            curve: ``{slope, base}``: its line from level of service to transit share (``share_model.score_cells``).
            table: Path of ``cells.parquet`` (:mod:`.fit_data`).
        """
        from ..access.headway_core import HeadwayNet
        from ..map.ranking_tab import iso_code
        from .editor import pack_stations
        from .tables import section_of

        web = Path(out) / spec.web
        self.routes, departures, window = lines_of(web)
        cells, self.stations, walk = people(spec, fit, pack_stations(spec, web))
        self.net = HeadwayNet(departures, window, M.params(fit), self.stations, [r["st"] for r in self.routes], walk=walk, clip=[spec.speed_clip[m] for m in range(3)])
        log.info(f"{len(self.routes)} lines, {len(departures['t']) / 1e6:.1f} M departures, {len(cells) / 1e6:.1f} M cells")
        self.stops, self.curve = len(departures["off"]) - 1, curve
        ids, self.pop = cells["id"].to_numpy(), cells["pop"].to_numpy()
        hexagons = M.modifiers(fit, table, ids)
        self.share = lambda s: M.share(fit, "fit", ids, s.astype(float), self.pop, *hexagons)
        self.mode, self.vehicles = np.array([r["mode"] for r in self.routes]), fleet(self.routes)
        self.price = self.vehicles * np.array([hw.price(iso_code(spec.country), m) for m in range(3)])[self.mode]
        self.base = self.net.cells(self.net.values(np.ones(len(self.routes))))
        self.share0, self.lived = self.share(self.base), self.pop > 0
        self.cls = np.where(self.lived, np.minimum(G.classify(cells["smod"].to_numpy()), len(G.CLASSES)), len(G.CLASSES))      # the last one has no goal
        lat, lon = cell_centres(ids[self.lived])
        points, code, self.section = shapely.points(lon, lat), cells["code"].to_numpy()[self.lived], np.full(int(self.lived.sum()), None, object)
        for c in np.unique(code):
            self.section[code == c] = section_of(spec, c, points[code == c])

    def goal(self, kind: str, wanted: object) -> np.ndarray:
        """The level of service (0-1) every cell needs for the goals ``wanted`` (%) of the classes, 0 = no goal. ``kind``: ``goal`` (level of service) or ``share`` (transit share)."""
        v = np.array([*wanted, 0.0])[self.cls] / 100
        return v if kind == "goal" else np.where(v > 0, share_goal(self.base, self.share0, v, self.curve), 0.0)

    def faster(self, x: float) -> np.ndarray:
        """The headway factor of every line when all run at ``x`` times their headway."""
        return np.where(self.vehicles > 0, x, 1.0)

    def level(self, factors: np.ndarray) -> np.ndarray:
        """Level of service of every cell with headways multiplied by ``factors``."""
        return self.net.cells(self.net.values(factors))

    def change(self, level: np.ndarray) -> tuple:
        """What a level of service adds to every cell: points of level of service and of transit share."""
        return 100 * (level - self.base), 100 * (self.share(level) - self.share0)


def compute(spec: CountrySpec, out: Union[str, Path], fit: dict, curve: dict, table: object) -> pd.DataFrame:
    """Solves the scenarios with the departures of the map ``out`` and writes them to ``data/scenarios``, with the tables of :mod:`.scenario_grid`. Arguments: those of :class:`Network`."""
    work = folder(spec)
    work.mkdir(parents=True, exist_ok=True)
    n = Network(spec, out, fit, curve, table)
    pop, veh, mode, lived, section = n.pop, n.vehicles, n.mode, n.lived, n.section
    goals = {"goal": n.goal("goal", G.default_goals()), "share": n.goal("share", G.default_shares())}
    factors, result = {"dial": n.faster(G.DEFAULT_HEADWAY_X)}, {}
    levels = {"dial": n.level(factors["dial"])}
    for name, goal in goals.items():
        factors[name], levels[name], steps = n.net.search(goal, n.price)
        log.info(f"{name}: {steps} steps, {(factors[name] < 1).sum()} lines run more often, {pop[levels[name] < goal - 1e-6].sum() / pop[goal > 0].sum():.1%} of the people with a goal stay below it")
    for name in SCENARIOS:
        result[f"{name}_dlos"], result[f"{name}_dsh"] = n.change(levels[name])
        log.info(f"{name}: level of service {100 * np.average(n.base, weights=pop):.1f} -> {100 * np.average(levels[name], weights=pop):.1f}, transit share "
                 f"{np.average(n.share0, weights=pop):.2%} {np.average(result[f'{name}_dsh'], weights=pop):+.2f} points, vehicles {veh.sum():.0f} x{(veh / factors[name]).sum() / veh.sum():.2f}")
    lines = [r["st"] for r in n.routes]
    pd.DataFrame({"line": [r["id"] for r in n.routes], "mode": mode, "vehicles": veh, **factors}).to_parquet(work / "factors.parquet")
    # by census section: people and what they gain
    names = [f"{k}_{x}" for k in SCENARIOS for x in ("dlos", "dsh")]
    t = pd.DataFrame({"section": section, "pop": pop[lived], **{k: result[k][lived] * pop[lived] for k in names}}).dropna(subset=["section"]).groupby("section", as_index=False).sum()
    t.to_parquet(work / "sections.parquet")
    # by census section: its part of the vehicles of every line, by the people the line serves
    lines_by_section(n.stations[lived], lines, pop[lived], section).with_columns(mode=pl.col("line").replace_strict(dict(enumerate(mode.tolist())), return_dtype=pl.Int64)).write_parquet(work / "line_sections.parquet")
    split_vehicles(work)
    st = n.stations[lived].ravel()
    np.save(work / "stop_people.npy", np.bincount(st[st >= 0], np.repeat(pop[lived], n.stations.shape[1])[st >= 0], minlength=n.stops))
    scenario_grid.solve(n, work)
    return t


def lines_by_section(stations: np.ndarray, lines: list, pop: np.ndarray, section: np.ndarray) -> pl.DataFrame:
    """``line, section, part``: the part of the people of every line who live in each census section (``scenarios.line_people``). ``stations`` and ``pop`` of the inhabited cells, ``section`` None = outside."""
    known = pd.notna(section)
    names, at = np.unique(section[known].astype(str), return_inverse=True)
    m = line_shares(stations[known], lines, pop[known], at, len(names)).tocoo()
    return pl.DataFrame({"line": m.row.astype(np.int64), "section": names[m.col], "part": m.data})


def split_vehicles(work: Path) -> None:
    """``vehicles.parquet``: vehicles running today and those each scenario adds, by census section and mode."""
    f = pl.read_parquet(work / "factors.parquet").with_row_index("i").with_columns(pl.col("i").cast(pl.Int64))
    moved = pl.read_parquet(work / "line_sections.parquet").join(f.select("i", "vehicles", *SCENARIOS), left_on="line", right_on="i")
    v = moved.with_columns(today=pl.col("vehicles") * pl.col("part")).with_columns((pl.col("today") * (1 / pl.col(n) - 1)).alias(n) for n in SCENARIOS)
    v.group_by("section", "mode").agg(pl.col("today", *SCENARIOS).sum()).sort("section", "mode").write_parquet(work / "vehicles.parquet")


def money_of_places(spec: CountrySpec) -> Dict[str, dict]:
    """``{municipality: {mode: {cost: million USD at PPP}}}`` (``costs.network.network_costs``) of the network today."""
    from ..costs.area_costs import YEAR_FACTOR
    from ..costs.network import ModeService, network_costs
    from ..map.ranking_tab import iso_code
    from .network_costs import folder as costs_folder

    table, align = pd.read_parquet(costs_folder(spec) / "network.parquet"), json.loads((costs_folder(spec) / "alignment.json").read_text(encoding="utf-8"))
    k, out = YEAR_FACTOR["weekday"], {}
    for (gid, group), g in table[table["mode"].notna()].groupby(["GEOID", "group"]):
        own = align.get(str(group), {})
        s = {r.mode: ModeService(vehicle_km=r.vehicle_km * k, vehicle_hours=r.vehicle_hours * k, route_km=r.route_km, stops=r.stops, vehicles=r.vehicles, alignment=own.get(r.mode, {}).get("line"),
                                 station_alignment=own.get(r.mode, {}).get("stations")) for r in g.itertuples()}
        out[str(gid)] = network_costs(s, iso_code(spec.country))
    return out


def add_to_map(spec: CountrySpec, out: Union[str, Path]) -> int:
    """Writes ``stats_chunks/scenarios.json``, read by ``web/frontend/national_scenarios.js``: per level of the ranking and in the order of its rows ``<scenario>_dlos`` (level of service), ``_dsh`` (points of
    transit share), ``_veh`` (vehicles by mode that the scenario adds: the part of every line of the people it serves in the area, so the areas of a level add up to the country), ``net`` (construction, value,
    maintenance and service of the area's network) and ``today`` (its vehicles); ``unit``: the money of one vehicle of each mode (``costs.network.scenario_money``). Returns the areas with a scenario."""
    from ..costs.network import scenario_money
    from .network_costs import _write_json
    from .ranking import area_keys

    chunks, work = Path(out) / "stats_chunks", folder(spec)
    table = json.loads((chunks / "ranking.json").read_text(encoding="utf-8"))
    t, veh = pd.read_parquet(work / "sections.parquet"), pd.read_parquet(work / "vehicles.parquet")
    key, _ = area_keys(spec, chunks, t["section"].astype(str))
    names, columns = [c for c in t.columns if c not in ("section", "pop")], ["today", *SCENARIOS]
    row = pd.Series(np.arange(len(t)), index=t["section"].astype(str))
    by = np.zeros((len(t), 3, 4))
    by[row[veh["section"].astype(str)].to_numpy(), veh["mode"].to_numpy()] = veh[columns].to_numpy()
    costs = money_of_places(spec)
    whole, fleet = _summed(costs, costs), by[:, :, 0].sum(0)
    unit = [[x / n if n > 0 else 0.0 for x in m] for m, n in zip(scenario_money(whole, fleet)["modes"], fleet)]
    net = {g: np.array([scenario_money(_summed(costs, [g]), np.zeros(3))[k] for k in ("build", "value", "maint", "run")]) for g in costs}
    # the network of a municipality, for its districts and sections: by the money of the vehicles that serve them (by people where none does)
    place, weight = key["place"].astype(str), pd.Series(by[:, :, 0] @ np.array(unit)[:, 0], index=t.index)
    total, people_ = weight.groupby(place).transform("sum"), t["pop"].groupby(place).transform("sum")
    part = np.where(total > 0, weight / total.where(total > 0, 1), t["pop"] / people_.where(people_ > 0, 1))
    small = np.stack([net.get(g, np.zeros(4)) for g in place]) * part[:, None]

    done, levels = 0, {}
    for level, rows in table["levels"].items():
        if level not in key:
            continue
        area = key[level]
        s = t[["pop", *names]].groupby(area.to_numpy()).sum()
        mean = dict(zip(s.index.astype(str), (s[names].div(s["pop"], axis=0)).to_numpy()))
        ids = [str(r["state"] if level == "state" else r["id"]) for r in rows]
        c = levels[level] = {n: [round(float(mean[i][k]), 2) if i in mean else None for i in ids] for k, n in enumerate(names)}
        done += sum(i in mean for i in ids)
        known = area.notna().to_numpy()
        code, order = pd.factorize(area[known].astype(str))
        v, own = np.zeros((len(order), 3, 4)), np.zeros((len(order), 4))
        np.add.at(v, code, by[known])
        np.add.at(own, code, small[known])
        at = {g: k for k, g in enumerate(order)}
        k = [at.get(i) for i in ids]
        c["today"] = [None if j is None else [_short(x) for x in v[j, :, 0]] for j in k]
        c["net"] = [None if j is None else [_short(x) for x in (sum((net[g] for g in r["munis"] if g in net), np.zeros(4)) if r.get("munis") else own[j])] for r, j in zip(rows, k)]
        for n, name in enumerate(SCENARIOS, 1):
            c[f"{name}_veh"] = [None if j is None else [_short(x) for x in v[j, :, n]] for j in k]
    scenario_grid.write(work, out, pd.DataFrame({k: v.to_numpy() for k, v in key.items()}, index=t["section"].astype(str)), by[:, :, 0], {level: [str(r["state"] if level == "state" else r["id"]) for r in table["levels"][level]] for level in levels})
    _write_json(chunks / "scenarios.json", {"unit": [[round(x, 6) for x in m] for m in unit], "levels": levels})
    line_places(spec, out, dict(zip(t["section"].astype(str), place)))
    log.info(f"scenarios of {done} areas")
    return done


def _short(x: float) -> Union[int, float]:
    """``x`` with 4 significant digits, as short as JSON allows."""
    v = float(f"{x:.4g}")
    return int(v) if v == int(v) else v


def _summed(costs: Dict[str, dict], parts: Iterable[str]) -> dict:
    total: Dict[str, dict] = {}
    for g in parts:
        for mode, kinds in costs.get(g, {}).items():
            for kind, v in kinds.items():
                if isinstance(v, dict) and v.get("price") is not None:
                    x = total.setdefault(mode, {}).setdefault(kind, {"price": 0.0})
                    x["price"] += v["price"]
    return total


def line_places(spec: CountrySpec, out: Union[str, Path], municipality: Dict[str, str]) -> None:
    """``line_places.json.gz`` next to the stops of the map, for the costs of its editor (``web/frontend/score_costs.js``): ``lines``: per line ``[place, part, place, part ...]`` (numbers of ``places`` in
    ``costs_rates.json``) by the people it serves; ``stops``: people around every stop, which share a line whose stops the reader changes. ``municipality``: that of every census section."""
    web, work = Path(out) / spec.web, folder(spec)
    places = {g: i for i, g in enumerate(json.loads((web / "costs_rates.json").read_text())["places"])}
    d = pd.read_parquet(work / "line_sections.parquet")
    d["place"] = d["section"].map({s: places.get(g) for s, g in municipality.items()})
    d = d.dropna(subset=["place"]).groupby(["line", "place"], as_index=False)["part"].sum()
    lines = [[] for _ in range(len(pd.read_parquet(work / "factors.parquet", columns=["line"])))]
    for i, p, x in zip(d["line"], d["place"].astype(int), d["part"]):
        lines[i] += [p, round(x, 4)]
    text = json.dumps({"lines": lines, "stops": np.load(work / "stop_people.npy").round().astype(int).tolist()}, separators=(",", ":"))
    (web / "line_places.json.gz").write_bytes(gzip.compress(text.encode(), 6, mtime=0))
