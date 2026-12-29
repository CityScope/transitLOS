# Installation

Python 3.11 or newer.

```bash
pip install "transitlos @ git+https://github.com/CityScope/transitLOS.git"
```

## Extras

| Extra | For |
|---|---|
| `stats` | `transitlos.stats` |
| `stats-boosting` | boosted benchmark |
| `gpu` | CUDA GPU (CuPy); the CPU is used without it |

```bash
pip install "transitlos[stats] @ git+https://github.com/CityScope/transitLOS.git"
```

## From a clone

```bash
git clone https://github.com/CityScope/transitLOS.git
cd transitLOS
pip install -e .
```

The fits (`transitlos.fit`) also need PyTorch. The C search core needs `gcc`.
