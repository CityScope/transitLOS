;
  if (Object.prototype.hasOwnProperty.call(__FIELD_LABEL_OVERRIDES, name)) return __FIELD_LABEL_OVERRIDES[name];
  var words = (String(name).replace(/_/g, ' ').match(/[A-Z]+(?=[A-Z][a-z])|[A-Z]?[a-z]+|[A-Z]+|\d+/g)) || [];
  if (!words.length) return name;
  var last = words[words.length - 1].toLowerCase();
  if (words.length > 1 && last === 'households') {
    return 'Households with ' + words.slice(0, -1).map(function(w) { return w.toLowerCase(); }).join(' ');
  }
  if (words.length > 1 && last === 'population') {
    var head = words.slice(0, -1).map(function(w) { return w.toLowerCase(); }).join(' ');
    return head.charAt(0).toUpperCase() + head.slice(1) + ' population';
  }
  if (words.length > 1 && ['mean', 'median', 'avg', 'average'].indexOf(last) >= 0) words = [words[words.length - 1]].concat(words.slice(0, -1));
  var joined = words.map(function(w) { return w.toLowerCase(); }).join(' ');
  return joined.charAt(0).toUpperCase() + joined.slice(1);
}
var __GLOBAL_TWINS = __PY_0__;
function __fieldLabel(key) {
  var base = (window.__PY_FIELD_LABELS && window.__PY_FIELD_LABELS[key]) || __humanizeFieldName(__stripSourcePrefix(key)), loc = __GLOBAL_TWINS[key];
  if (/^(population_(over|under)estimation_vs_census|worldpop_(over|under)estimation_share)$/.test(key)) return base;
  return (base + __fieldUnitSuffix(key)).replace(/\bJobs\b/g, 'Workplaces').replace(/\bjobs\b/g, 'workplaces');
}
function __fieldLabelsFor(fields) {
  var labels = {};
  fields.forEach(function(f) { labels[f] = __fieldLabel(f); });
  var counts = {};
  Object.keys(labels).forEach(function(f) { var l = labels[f]; counts[l] = (counts[l] || 0) + 1; });
  var out = {};
  fields.forEach(function(f) { out[f] = (counts[labels[f]] > 1) ? (labels[f] + ' \u00b7 ' + __sourceLabel(f)) : labels[f]; });
  var again = {};
  Object.keys(out).forEach(function(f) { again[out[f]] = (again[out[f]] || 0) + 1; });
  Object.keys(out).forEach(function(f) { if (again[out[f]] > 1) out[f] += ' (' + (__GLOBAL_TWINS[f] ? 'global name' : f.replace(/_/g, ' ')) + ')'; });
  return out;
}
function __shapePopupRow(label, value, strong) {
  return '<tr><td style="font-weight:600;color:#555;padding:2px 8px 2px 0;white-space:nowrap;">' + label +
    '</td><td style="padding:2px 0;text-align:right;">' +
    (strong ? '<b>' + value + '</b>' : value) + '</td></tr>';
}
function __popupPopulationValue(properties) {
  var candidates = ['population', 'acs5_population', 'acs3_population', 'acs1_population',
    'dhc_population', 'inegi_population', 'ine_population', 'ine_cl_population', 'cbs_population',
    'eustat_population', 'statcan_population', 'moi_population', 'estadisticaad_population',
    'destatis_population', 'ba_population', 'worldpop_population'];
  for (var i = 0; i < candidates.length; i++) {
    if (properties[candidates[i]] != null) return properties[candidates[i]];
  }
  return null;
}
  var __ABS_TO_REL = __PY_1__;
function __shapePopupHtml(properties) {
  var skip = {geometry: 1, h3_cell: 1, geo_id: 1, GEOID: 1, geoid: 1, level_of_service: 1, population: 1,
    acs5_population: 1, acs3_population: 1, acs1_population: 1, dhc_population: 1,
    inegi_population: 1, ine_population: 1, ine_cl_population: 1,
    cbs_population: 1, eustat_population: 1, statcan_population: 1, moi_population: 1,
    estadisticaad_population: 1, destatis_population: 1, ba_population: 1, worldpop_population: 1};
  var head = '<table style="border-collapse:collapse;width:100%;">' +
    __shapePopupRow('Level of service', __shapePopupNum(properties.level_of_service), true) +
    __shapePopupRow('Population', __shapePopupNum(__popupPopulationValue(properties)), true) +
    '</table>';
  var consumedRelative = {};
  Object.keys(__ABS_TO_REL).forEach(function(absKey) {
    var relKey = __ABS_TO_REL[absKey];
    if (properties[absKey] != null && properties[relKey] != null) consumedRelative[relKey] = true;
  });
  var rows = '', n = 0;
  Object.keys(properties).forEach(function(k) {
    if (skip[k] || k.charAt(0) === '_' || consumedRelative[k]) return;
    n++;
    var relKey = __ABS_TO_REL[k];
    var valueHtml = __shapePopupNum(properties[k], k);
    if (relKey && properties[relKey] != null) {
      valueHtml += ' <span style="color:#888;">(' + __shapePopupNum(properties[relKey], relKey) + ')</span>';
    }
    rows += __shapePopupRow(__fieldLabel(k), valueHtml, false);
  });
  if (!n) return '<div style="font:12px sans-serif;"><div style="font-weight:700;margin-bottom:4px;">Level</div>' + head + '</div>';
  var uid = 'p' + Math.random().toString(36).slice(2);
  var tid = '__shapePopupTable_' + uid, bid = '__shapePopupToggle_' + uid;
  var toggle = '<button id="' + bid + '" type="button" title="Show all ' + n + ' census variables" ' +
    'style="font-size:14px;line-height:1;border:1px solid #e5e8eb;border-radius:4px;background:#f7f8f9;' +
    'cursor:pointer;padding:2px 6px;margin-left:6px;" ' +
    'onclick="var w=document.getElementById(\'' + tid + '\');' +
    'var open=w.style.display!==\'none\';w.style.display=open?\'none\':\'\';' +
    'this.title=(open?\'Show\':\'Hide\')+\' all ' + n + ' census variables\';">\ud83d\udcca ' + n + '</button>';
  return '<div style="font:12px sans-serif;max-width:560px;">' +
    '<div style="font-weight:700;margin-bottom:4px;display:flex;align-items:center;">Level' + toggle + '</div>' + head +
    '<div id="' + tid + '" style="display:none;margin-top:6px;">' +
    '<div style="max-height:220px;overflow-y:auto;border:1px solid #e5e8eb;border-radius:4px;padding:2px 6px;">' +
    '<table style="border-collapse:collapse;width:100%;">' + rows + '</table></div></div></div>';
}