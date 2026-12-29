/* headway_core.c -- the level of service of a city or a whole country when the headways of its lines change (loaded by access/headway_core.py with ctypes).
 *
 *  station_values  the best stop score of every station (of each mode when the walk depends on the mode or the score) with the headway of each line multiplied by a factor, from its departures: the
 *                  options of transit/retime.py (candidates of the re-timed departures: per feed group, mode tier and lowest speed in 5 km/h steps), all of them or the ones retime.select_profiles keeps
 *  cell_values     the best station x walk of every cell
 *  goal_search     the search of the scenarios: the line that brings the cells nearest their goals per cost runs more often, step by step
 */
#include "search_core.c"

typedef struct { double t; float dist, tm, spd; uint8_t dir, rank, part; } Dep;

typedef struct {
    int S, R, C, K;
    const int64_t *off; const float *t; const uint16_t *route; const uint8_t *sec, *rank, *part; const float *dist, *tm;      /* departures: by station, line, direction, time */
    double T; const double *sp; const double *lo, *hi;                                                            /* window (s), scoring, speed range of every mode */
    const int32_t *cst; const float *walk; const uint16_t *cd;                                                    /* K stations of every cell (-1 = none), and the walk's factor or its metres */
    double eps, ref; int cap, M;                                                                                  /* log1p scale (eps 0 = none), limit of 1, values of a station (1, or one per mode) */
    int P; const double *keep, *cfg;                                                                              /* options kept of a station (0 = all), the scoring and the limits that choose them */
    const double *tab;                                                                                            /* the walk's factor by mode and metres, when it does not depend on the score */
} Net;

static int by_time(const void *a, const void *b) { double x = ((const Dep *)a)->t, y = ((const Dep *)b)->t; return (x > y) - (x < y); }

static double headway_of(double first, double last, double sq, double T) { double e = first + (T - last); return (sq + e * e) / T / 60.0; }

typedef struct { Dep *d; int cap; double *h, *v; float *hf, *vf; int *m, room; } Buf;

static void put(Buf *b, int *n, Dep x) {
    if (*n == b->cap) { b->cap = b->cap ? 2 * b->cap : 4096; b->d = realloc(b->d, b->cap * sizeof(Dep)); }
    b->d[(*n)++] = x;
}

static void free_buf(Buf *b) { free(b->d); free(b->h); free(b->v); free(b->hf); free(b->vf); free(b->m); }

/* values of station s (M of them) */
static void station_value(const Net *N, int s, const double *factor, Buf *buf, double *out) {
    int n = 0, no = 0;
    for (int m = 0; m < N->M; m++) out[m] = 0.0;
    for (int64_t i = N->off[s]; i < N->off[s + 1];) {
        int64_t j = i; int r = N->route[i], sc = N->sec[i];
        while (j < N->off[s + 1] && N->route[j] == r && N->sec[j] == sc) j++;
        double f = factor[r];
        Dep x = {0}; x.dir = sc != 0; x.rank = N->rank[i]; x.part = N->part[i];
        if (f == 1.0) {
            for (int64_t k = i; k < j; k++) {
                x.t = N->t[k]; x.dist = N->dist[k]; x.tm = N->tm[k]; x.rank = N->rank[k]; x.part = N->part[k];
                x.spd = isfinite(x.dist) && isfinite(x.tm) && x.tm > 0 ? x.dist / x.tm * 3.6f : NAN;
                put(buf, &n, x);
            }
        } else {
            double sq = 0, sd = 0, st = 0, anchor = N->t[i]; int nd = 0, nt = 0;
            for (int64_t k = i; k < j; k++) {
                if (k > i) { double g = (double)N->t[k] - N->t[k - 1]; sq += g * g; }
                if (fabs(N->t[k] - N->T / 2) < fabs(anchor - N->T / 2)) anchor = N->t[k];
                if (isfinite(N->dist[k])) { sd += N->dist[k]; nd++; }
                if (isfinite(N->tm[k]) && N->tm[k] > 0) { st += N->tm[k]; nt++; }
            }
            double step = headway_of(N->t[i], N->t[j - 1], sq, N->T) * f * 60.0;
            x.dist = nd ? sd / nd : NAN; x.tm = nt ? st / nt : NAN; x.spd = nd && nt ? x.dist / x.tm * 3.6f : NAN;
            if (step > 0) {
                for (double q = anchor; q >= -1e-9; q -= step) { x.t = q; put(buf, &n, x); }
                for (double q = anchor + step; q <= N->T + 1e-9; q += step) { x.t = q; put(buf, &n, x); }
            }
        }
        i = j;
    }
    if (!n) return;
    Dep *d = buf->d;
    qsort(d, n, sizeof(Dep), by_time);
    uint8_t seen[256] = {0};
    for (int a = 0; a < n; a++) {
        int part = d[a].part;
        if (seen[part]) continue;
        seen[part] = 1;
        for (int mode = 0; mode < 3; mode++) {
            double top = -1; int any = 0;
            for (int i = a; i < n; i++) if (d[i].part == part && d[i].rank >= mode) { any = 1; if (isfinite(d[i].spd) && d[i].spd > top) top = d[i].spd; }
            if (!any) continue;
            int cuts = top > 0 ? (int)floor(top / 5.0) : 0, before = -1;
            for (int k = 0; k <= cuts; k++) {
                double cut = 5.0 * k, first[2], last[2], sq[2] = {0, 0}, sd = 0, st = 0; int c[2] = {0, 0}, good = 0;
                for (int i = a; i < n; i++) {
                    const Dep *x = d + i;
                    if (x->part != part || x->rank < mode || (isfinite(x->spd) && x->spd < cut)) continue;
                    int q = x->dir;
                    if (c[q]++) { double g = x->t - last[q]; sq[q] += g * g; } else first[q] = x->t;
                    last[q] = x->t;
                    if (isfinite(x->spd)) { good = 1; sd += x->dist; st += x->tm; }
                }
                if (c[0] + c[1] == before) continue;
                before = c[0] + c[1];
                if (!before) break;
                if (!good) continue;
                double h = 1e30;
                for (int q = 0; q < 2; q++) if (c[q]) { double z = headway_of(first[q], last[q], sq[q], N->T); if (z < h) h = z; }
                double v = sd / st * 3.6;
                v = v < N->lo[mode] ? N->lo[mode] : v > N->hi[mode] ? N->hi[mode] : v;
                if (N->P) {
                    if (no == buf->room) {
                        int z = buf->room = buf->room ? 2 * buf->room : 256;
                        buf->h = realloc(buf->h, z * sizeof(double)); buf->v = realloc(buf->v, z * sizeof(double)); buf->hf = realloc(buf->hf, z * sizeof(float));
                        buf->vf = realloc(buf->vf, z * sizeof(float)); buf->m = realloc(buf->m, z * sizeof(int));
                    }
                    buf->m[no] = mode; buf->hf[no] = buf->h[no] = h; buf->vf[no] = buf->v[no] = v; no++;
                    continue;
                }
                double val = stop_score_raw(mode, h, v, N->sp); int m = N->M > 1 ? mode : 0;
                if (N->cap && val > 1) val = 1;
                if (val > out[m]) out[m] = val;
            }
        }
    }
    if (no) {
        int pick[N->P], dropped, c = select_profiles_one(no, buf->m, buf->hf, buf->vf, N->P, N->keep, N->cfg, pick, &dropped);
        for (int j = 0; j < c; j++) {
            int i = pick[j], m = N->M > 1 ? buf->m[i] : 0; double val = stop_score_raw(buf->m[i], buf->h[i], buf->v[i], N->sp);
            if (N->cap && val > 1) val = 1;
            if (val > out[m]) out[m] = val;
        }
    }
}

static double cell_value(const Net *N, int c, const double *V) {
    double b = 0;
    for (int64_t i = (int64_t)c * N->K, e = i + N->K; i < e; i++) {
        int s = N->cst[i];
        if (s < 0) continue;
        for (int m = 0; m < N->M; m++) {
            double q = V[(int64_t)s * N->M + m];
            if (q <= b) continue;      /* no walk makes it better */
            double x = q * (N->walk ? N->walk[i] : N->tab ? N->tab[m * 65536 + N->cd[i]] : walk_decay_c(N->cd[i], q, m, N->sp));
            if (x > b) b = x;
        }
    }
    if (N->eps > 0) b = log1p(b / N->eps) / N->ref;
    return (N->eps > 0 || N->cap) && b > 1.0 ? 1.0 : b;
}

#define ARGS const Net *N
/* The network of the calls below; the arrays stay the caller's. walk NULL: the metres cd and the scoring's walk. */
Net *net_new(int S, int R, int C, int K, const int64_t *off, const float *t, const uint16_t *route, const uint8_t *sec, const uint8_t *rank, const uint8_t *part, const float *dist, const float *tm,
             double T, const double *sp, const double *lo, const double *hi, const int32_t *cst, const float *walk, const uint16_t *cd, double eps, double ref, int cap, int M, int P, const double *keep,
             const double *cfg) {
    double *tab = NULL;
    if (!walk && sp[14] == 0.0) {
        tab = malloc(3 * 65536 * sizeof(double));
        for (int m = 0; m < 3; m++) for (int d = 0; d < 65536; d++) tab[m * 65536 + d] = walk_decay_c(d, 0.0, m, sp);
    }
    Net n = {S, R, C, K, off, t, route, sec, rank, part, dist, tm, T, sp, lo, hi, cst, walk, cd, eps, ref, cap, M, P, keep, cfg, tab};
    Net *out = malloc(sizeof(Net));
    memcpy(out, &n, sizeof(Net));
    return out;
}

void net_free(Net *N) { free((void *)N->tab); free(N); }

/* of the stations with on[s] (NULL = all); the others keep what out holds */
void station_values(ARGS, const double *factor, const uint8_t *on, double *out) {
#pragma omp parallel
    {
        Buf b = {0};
#pragma omp for schedule(dynamic, 64)
        for (int s = 0; s < N->S; s++) if (!on || on[s]) station_value(N, s, factor, &b, out + (int64_t)s * N->M);
        free_buf(&b);
    }
}

void cell_values(ARGS, const double *V, float *out) {
#pragma omp parallel for schedule(static)
    for (int c = 0; c < N->C; c++) out[c] = (float)cell_value(N, c, V);
}

typedef struct { double eff; int r; } Best;

static void sift(Best *h, int n, int i) {
    for (;;) { int l = 2 * i + 1, m = i; if (l < n && h[l].eff > h[m].eff) m = l; if (l + 1 < n && h[l + 1].eff > h[m].eff) m = l + 1; if (m == i) return; Best x = h[i]; h[i] = h[m]; h[m] = x; i = m; }
}

typedef struct { const Net *N; const int64_t *ro, *co; const int32_t *rs, *rc; const double *price; const float *goal; double *V; float *s; double *factor; double most, step; } Search;

/* what one more step of line r brings per cost; the new values of its stations and cells go into v2 and s2 */
static double gain_of(const Search *q, int r, double *factor, double *V, Buf *b, double *v2, float *s2, double *next) {
    double f = factor[r], g = 0; int short_ = 0;
    if (f <= 1.0 / q->most + 1e-9 || q->price[r] <= 0) return 0;
    for (int64_t i = q->co[r]; i < q->co[r + 1] && !short_; i++) short_ = q->goal[q->rc[i]] > q->s[q->rc[i]];
    if (!short_) return 0;
    double f2 = f / q->step; if (f2 < 1.0 / q->most) f2 = 1.0 / q->most;
    int ns = (int)(q->ro[r + 1] - q->ro[r]), M = q->N->M; const int32_t *st = q->rs + q->ro[r]; size_t one = M * sizeof(double);
    double old[ns ? ns * M : 1];
    factor[r] = f2;
    for (int i = 0; i < ns; i++) station_value(q->N, st[i], factor, b, v2 + i * M);
    factor[r] = f;
    for (int i = 0; i < ns; i++) { double *at = V + (int64_t)st[i] * M; memcpy(old + i * M, at, one); memcpy(at, v2 + i * M, one); }
    for (int64_t i = q->co[r]; i < q->co[r + 1]; i++) {
        int c = q->rc[i]; double x = (float)cell_value(q->N, c, V);
        double goal = q->goal[c], a = goal - q->s[c], z = goal - x;      /* all in double: a difference of floats is rounded and would look like a gain */
        s2[i - q->co[r]] = (float)x; g += (a > 0 ? a : 0) - (z > 0 ? z : 0);
    }
    for (int i = 0; i < ns; i++) memcpy(V + (int64_t)st[i] * M, old + i * M, one);
    double cost = q->price[r] * (1 / f2 - 1 / f);
    *next = f2;
    return g > 0 ? 100.0 * g / (cost > 1 ? cost : 1) : 0;
}

/* ro, rs: stations of every line; co, rc: the cells that list them; price: cost of the vehicles a line runs with today; goal: 0-1 per cell (0 = none). factor, s are changed in place. Returns the steps. */
int64_t goal_search(ARGS, const int64_t *ro, const int32_t *rs, const int64_t *co, const int32_t *rc, const double *price, const float *goal, double most, double step, int64_t max_steps,
                    double *factor, double *V, float *s) {
    int R = N->R, M = N->M;
    Search q = {N, ro, co, rs, rc, price, goal, V, s, factor, most, step};
    int64_t ms = 1, mc = 1, steps = 0; int n = 0;
    for (int r = 0; r < R; r++) { if (ro[r + 1] - ro[r] > ms) ms = ro[r + 1] - ro[r]; if (co[r + 1] - co[r] > mc) mc = co[r + 1] - co[r]; }
    Best *h = malloc((R + 1) * sizeof(Best)); double *eff = calloc(R, sizeof(double));
#pragma omp parallel
    {
        Buf b = {0}; double *v2 = malloc(ms * M * sizeof(double)), *vv = malloc((size_t)N->S * M * sizeof(double)), *ff = malloc(R * sizeof(double)), next; float *s2 = malloc(mc * sizeof(float));
        memcpy(vv, V, (size_t)N->S * M * sizeof(double)); memcpy(ff, factor, R * sizeof(double));
#pragma omp for schedule(dynamic, 8)
        for (int r = 0; r < R; r++) eff[r] = gain_of(&q, r, ff, vv, &b, v2, s2, &next);
        free_buf(&b); free(v2); free(vv); free(ff); free(s2);
    }
    for (int r = 0; r < R; r++) if (eff[r] > 0) { h[n].eff = eff[r]; h[n++].r = r; }
    for (int i = n / 2 - 1; i >= 0; i--) sift(h, n, i);
    Buf b = {0}; double *v2 = malloc(ms * M * sizeof(double)), next = 1; float *s2 = malloc(mc * sizeof(float));
    while (n && steps < max_steps) {
        int r = h[0].r; double e = gain_of(&q, r, factor, V, &b, v2, s2, &next), second = 0;
        if (n > 1) second = h[1].eff; if (n > 2 && h[2].eff > second) second = h[2].eff;
        if (e > 0 && e >= second * (1 - 1e-9)) {
            factor[r] = next; steps++;
            for (int64_t i = ro[r]; i < ro[r + 1]; i++) memcpy(V + (int64_t)rs[i] * M, v2 + (i - ro[r]) * M, M * sizeof(double));
            for (int64_t i = co[r]; i < co[r + 1]; i++) s[rc[i]] = s2[i - co[r]];
            e = gain_of(&q, r, factor, V, &b, v2, s2, &next);      /* the line may still be the best one next time */
        }
        if (e > 0) h[0].eff = e; else h[0] = h[--n];
        sift(h, n, 0);
    }
    free(h); free(eff); free_buf(&b); free(v2); free(s2);
    return steps;
}
