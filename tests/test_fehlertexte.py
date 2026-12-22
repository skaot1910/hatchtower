"""Answers of panel and Wings in plain words: a sentence that says what is wrong, the technical part in brackets."""
import httpx

from hatchtower import ptero


def error(status, detail="", source="Pterodactyl"):
    body = {"errors": [{"code": "ValidationException", "detail": detail}]} if detail else {}
    response = httpx.Response(status, json=body, request=httpx.Request("POST", "http://panel/api/application/servers"))
    return str(ptero.response_error(response, source))


def test_saetze_je_status():
    assert error(401).startswith("Pterodactyl nimmt den API-Key nicht (mehr) an")
    assert error(403, "This IP address (1.2.3.4) does not have permission").startswith("Der API-Key darf von der Adresse")
    assert error(409, "Server is still completing install").startswith("Der Server wird gerade installiert")
    assert error(429).startswith("Zu viele Anfragen")
    assert error(502).startswith("Pterodactyl ist gerade nicht erreichbar")
    assert error(418) == "Pterodactyl antwortet mit HTTP 418"          # nothing more to say than the code


def test_pruefmeldungen_uebersetzt():
    text = error(422, "The Server Jar File variable format is invalid.")
    assert text.startswith("Pterodactyl hat die Angaben abgelehnt: „Server Jar File“ hat nicht das erwartete Format.")
    assert text.endswith("(Pterodactyl antwortet mit HTTP 422: The Server Jar File variable format is invalid.)")
    assert "höchstens 20 Zeichen" in error(422, "The Minecraft Version variable may not be greater than 20 characters.")
    assert error(422, "Something new").startswith("Pterodactyl hat die Angaben abgelehnt. (")
