"""Units written after the names of the map columns."""
import pytest

from transitlos.map.build.fields import field_unit_suffix


@pytest.mark.parametrize("name, unit", [("transit_share", " (%)"), ("poverty_rate", " (%)"), ("immigration_total", ""), ("education_doctorate", ""), ("population_density", " (pop/km²)"), ("headway_minutes", " (min)")])
def test_unit(name, unit):
    assert field_unit_suffix(name) == unit
