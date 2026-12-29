"""Saving a page between two build steps never drops the code a step added."""
from transitlos.map.buildstamp import write_stamped


def test_code_added_at_the_end_survives_later_saves(tmp_path):
    page = tmp_path / "map.html"
    write_stamped(page, "<html><head></head><body><script>\nvar a = 1;\n</script>\n</body></html>")
    for k in range(4):   # every injector writes before the last closing tag, then saves
        html = page.read_text(encoding="utf-8")
        assert html.count("</script>\n</body>") == 1
        write_stamped(page, html.replace("</script>\n</body>", f"\nvar step{k} = {k};\n</script>\n</body>", 1))
    html = page.read_text(encoding="utf-8")
    assert all(f"var step{k} = {k};" in html for k in range(4))
    assert html.count('<script id="i18nBoot">') == 1
