
(function() {
  var legendCtl = L.control({position: 'topright'});
  legendCtl.onAdd = function() {
    var div = document.getElementById('mapLegend');
    L.DomEvent.disableClickPropagation(div);
    return div;
  };
  legendCtl.addTo(window["__PY_0__"]);
  L.DomEvent.disableClickPropagation(document.getElementById('mapControls'));
})();
