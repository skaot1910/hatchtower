"""System → Allgemein: Prüfung, wohin die Domain zeigt."""
import asyncio

from hatchtower import legal, setup


def test_dns_pruefung(monkeypatch):
    monkeypatch.setattr(setup, "own_addresses", lambda: ["9.9.9.9"])
    hit = asyncio.run(setup.dns_check("9.9.9.9"))
    assert hit["match"] and not hit["error"]
    other = asyncio.run(setup.dns_check("1.1.1.1"))
    assert not other["match"] and not other["behind_nat"]
    monkeypatch.setattr(setup, "own_addresses", lambda: ["192.168.1.20"])
    nat = asyncio.run(setup.dns_check("1.1.1.1"))
    assert nat["behind_nat"] and not nat["match"]
    assert asyncio.run(setup.dns_check("192.168.1.50"))["private"]
    assert asyncio.run(setup.dns_check("gibt-es-nicht.invalid"))["error"]


def test_netzwerkseite_mit_pruefung(world, monkeypatch):
    async def fake(host):
        return {"host": host, "ips": ["9.9.9.9"], "own": ["9.9.9.9"], "error": None, "match": True,
                "behind_nat": False, "private": False}
    monkeypatch.setattr(setup, "dns_check", fake)
    page = world.client(world.ids["olga"]).get("/admin/network", params={"pruefen": "1"}).text
    assert "9.9.9.9" in page


def test_links_im_rechtstext():
    html = str(legal.to_html("Kontakt: https://max@example.com/kontakt oder info@example.com <b>"))
    assert '<a href="https://max@example.com/kontakt" rel="noopener noreferrer">' in html
    assert '<a href="mailto:info@example.com">info@example.com</a>' in html
    assert html.count("<a ") == 2            # no mail link nested inside the web link
    assert "&lt;b&gt;" in html
