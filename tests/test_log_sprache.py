"""Log lines stay in one language (German, the source text), whatever language the UI shows."""
from __future__ import annotations

import logging

import httpx

from hatchtower import db, i18n, ptero


def test_fehler_haben_einen_unuebersetzten_logtext():
    token = i18n._current.set("en")
    try:
        exc = ptero.unreachable(httpx.ConnectError("refused"))
        assert str(exc) == "Pterodactyl cannot be reached"               # the kind of error is for the log only
        assert exc.log_text == "Pterodactyl ist nicht erreichbar (ConnectError)"
        assert str(ptero.unreachable(httpx.ReadTimeout("slow"), wings=True)) == "Wings does not answer in time"
        response = httpx.Response(404, json={"errors": [{"detail": "gone"}]},
                                  request=httpx.Request("GET", "http://panel/api"))
        exc = ptero.response_error(response, "Wings")
        assert str(exc).endswith("(Wings responds with HTTP 404: gone)") and exc.status == 404
        assert exc.log_text.startswith("Das gibt es in Wings nicht (mehr)")
        assert exc.log_text.endswith("(Wings antwortet mit HTTP 404: gone)")
        assert ptero.PteroError("Text").log_text == "Text"
    finally:
        i18n._current.reset(token)


def test_download_fehler_im_log_auf_deutsch(world, monkeypatch, caplog):
    async def down(url, range_header=None):
        raise ptero.unreachable(httpx.ConnectError("refused"), wings=True)
    monkeypatch.setattr(world.ptero, "wings_stream", down)
    uid = world.user("lader", grants={"srv-a": {"sftp.download"}})
    with db.connect() as con:
        con.execute("UPDATE users SET language = 'en' WHERE id = ?", (uid,))
    c = world.client(uid)
    with caplog.at_level(logging.WARNING):
        r = c.get("/servers/srv-a/files/download", params={"file": "/a.txt"})
    assert r.status_code == 502 and "Wings cannot be reached" in r.text
    assert "Wings ist nicht erreichbar" in caplog.text and "cannot be reached" not in caplog.text
