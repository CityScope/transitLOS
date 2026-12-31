function __isPercentField(key) {
  var k = String(key || '').toLowerCase();
  return /(share|rate|ratio|pct|percent)$/.test(k);
}
function __fieldUnitSuffix(key) {
  var k = String(key || '').toLowerCase();
  if (k === 'workplaces_density') return ' (workplaces/km\u00b2)';
  if (k.indexOf('density') >= 0) return ' (pop/km\u00b2)';
  if (__isPercentField(key)) return ' (%)';
  if (k.indexOf('kmh') >= 0 || k.indexOf('km_h') >= 0) return ' (km/h)';
  if (k.indexOf('minutes') >= 0) return ' (min)';
  return '';
}
function __shapePopupNum(v, key) {
  if (v == null || v === '' || isNaN(v)) return String(v == null ? '-' : v);
  if (key && __isPercentField(key)) return (Number(v) * 100).toFixed(1) + '%';
  var own = window.__columnText ? window.__columnText(key, v) : null;
  if (own != null) return own;
  return window.__fmtLegendNum ? window.__fmtLegendNum(Number(v)) : String(v);
}
var __SOURCE_PREFIXES = ['acs5_','acs3_','acs1_','dhc_','lodes_wac_','lodes_rac_',
  'inegi_','ine_cl_','ine_','cbs_','eustat_','statcan_','moi_','estadisticaad_','ushs_','usrc_',
  'worldpop_','destatis_','ba_'];
function __stripSourcePrefix(key) {
  var k = String(key || '');
  for (var i = 0; i < __SOURCE_PREFIXES.length; i++) {
    if (k.indexOf(__SOURCE_PREFIXES[i]) === 0) return k.slice(__SOURCE_PREFIXES[i].length);
  }
  return k;
}
var __SOURCE_NAMES = {'acs5_':'ACS 5-year','acs3_':'ACS 3-year','acs1_':'ACS 1-year','dhc_':'Decennial census','lodes_wac_':'LODES workplace',
  'lodes_rac_':'LODES residence','inegi_':'INEGI','ine_cl_':'INE Chile','ine_':'INE','cbs_':'CBS','eustat_':'Eustat','statcan_':'StatCan',
  'moi_':'MOI','estadisticaad_':'Estadistica AD','usrc_':'US Religion Census','worldpop_':'WorldPop','destatis_':'Destatis','ba_':'BA'};
function __sourceLabel(key) {
  var k = String(key || '');
  for (var i = 0; i < __SOURCE_PREFIXES.length; i++) {
    if (k.indexOf(__SOURCE_PREFIXES[i]) === 0) return __SOURCE_NAMES[__SOURCE_PREFIXES[i]] || __SOURCE_PREFIXES[i];
  }
  return 'derived';
}
function __humanizeFieldName(name) {
  var __FIELD_LABEL_OVERRIDES = 