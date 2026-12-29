// Scores of every cell of a pack under one scoring, with the page's own scoring code (frontend/score.js): the baked scores are exactly what the page computes.
//   node bake_los.js <web folder of the area> <params.json> <out.bin>     (out: float32 [cells])
const fs = require('fs'), zlib = require('zlib'), path = require('path');
require(path.join(__dirname, 'frontend', 'score.js'));
const dir = process.argv[2], params = JSON.parse(fs.readFileSync(process.argv[3], 'utf8'));
const read = (n, T) => {
  const f = path.join(dir, n); const b = fs.existsSync(f) ? fs.readFileSync(f) : zlib.gunzipSync(fs.readFileSync(f + '.gz'));
  return new T(b.buffer.slice(b.byteOffset, b.byteOffset + b.byteLength));
};
const meta = JSON.parse(fs.readFileSync(path.join(dir, 'meta.json'), 'utf8'));
const md = read('stop_mode.bin', Int8Array), hh = read('stop_h.bin', Float32Array), vv = read('stop_v.bin', Float32Array), np = read('stop_np.bin', Int32Array);
const cst = read('cell_station.bin', Int32Array), cd = read('cell_dist.bin', Uint16Array);
const S = Scoring.prepare(params), ss = new Float32Array(meta.S * meta.P), los = new Float32Array(meta.nc);
Scoring.stopScores(S, md, hh, vv, meta.S * meta.P, ss);
Scoring.cellScores(S, cst, cd, meta.nc, meta.K, meta.P, np, md, ss, los, null);
fs.writeFileSync(process.argv[4], Buffer.from(los.buffer));
