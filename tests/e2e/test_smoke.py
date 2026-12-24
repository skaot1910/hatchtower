"""Smoke tests through a real browser: the paths a user takes every day must work end to end."""
from __future__ import annotations

import re
import secrets
import zipfile

import pytest
from conftest import login

playwright_api = pytest.importorskip("playwright.sync_api")
expect = playwright_api.expect


def no_errors(page) -> None:
    assert not page.errors, page.errors


def test_overview_lists_servers(owner, target):
    owner.goto("/")
    expect(owner.locator(f"[data-power-for='{target.server}']").first).to_be_visible()
    if target.local:
        expect(owner.get_by_text("Valheim E2E").first).to_be_visible()
        expect(owner.get_by_text("Minecraft E2E").first).to_be_visible()
    no_errors(owner)


def test_server_page_and_console(owner, target):
    owner.goto(f"/servers/{target.server}#konsole")
    expect(owner.locator("#console-state")).not_to_have_text(re.compile("verbinde|connecting"), timeout=15000)
    if target.local:
        expect(owner.locator("#console")).to_contain_text("[E2E] Server ready", timeout=15000)
        owner.fill("#console-cmd input[name=command]", "say hallo")
        owner.press("#console-cmd input[name=command]", "Enter")
        expect(owner.locator("#console")).to_contain_text("> say hallo", timeout=10000)
    no_errors(owner)


def test_power_stop_and_start(owner, target):
    if not target.power:
        pytest.skip("starting and stopping is only allowed with E2E_POWER=1")
    owner.goto(f"/servers/{target.server}")
    box = owner.locator(f".power[data-power-for='{target.server}']").first
    was_running = box.get_attribute("data-state") in ("running", "starting")
    # Wait for the final state: a real game server ignores "stop" while it is still starting
    steps = [("stop", "offline"), ("start", "running")]
    for i, (signal, state) in enumerate(steps if was_running else steps[::-1]):
        if i:
            owner.wait_for_timeout(5500)            # Hatchtower allows one power action per server every 5 s
        box.locator(f"[data-power={signal}]").click()
        expect(box).to_have_attribute("data-state", state, timeout=180000)
    no_errors(owner)


def test_files_upload_edit_download_delete(owner, target, tmp_path):
    name = f"e2e-{secrets.token_hex(3)}.txt"
    src = tmp_path / name
    src.write_text("erste Zeile\n")
    owner.goto(f"/servers/{target.server}/files")
    owner.set_input_files("input[type=file][name=files]", str(src))
    owner.click("form[action*='/files/upload'] button[type=submit]")
    row = owner.locator(f"tr:has(input[name=names][value='{name}'])")
    expect(row).to_be_visible(timeout=20000)

    row.locator("a.chip[href*='/files/edit']").click()
    owner.fill("textarea[name=content]", "geändert von E2E\n")
    owner.click("#editor-form button[type=submit]")
    owner.wait_for_load_state()
    owner.goto(f"/servers/{target.server}/files/edit?file=/{name}")
    expect(owner.locator("textarea[name=content]")).to_have_value("geändert von E2E\n")

    owner.goto(f"/servers/{target.server}/files")
    row.locator("input[type=checkbox][name=names]").check()
    with owner.expect_download() as info:
        owner.click("#zip-form [data-zip]")
    path = tmp_path / "auswahl.zip"
    info.value.save_as(path)
    with zipfile.ZipFile(path) as zf:
        assert zf.read(name).decode() == "geändert von E2E\n"

    for leftover in (name, name + ".bak"):            # saving in the editor keeps the old version as .bak
        owner.goto(f"/servers/{target.server}/files")
        doomed = owner.locator(f"tr:has(input[name=names][value='{leftover}'])")
        doomed.locator("form[action*='/files/delete'] button[type=submit]").click()
        expect(doomed).to_have_count(0, timeout=20000)
    no_errors(owner)


def test_simple_view_for_friend(browser, target):
    if not target.friend:
        pytest.skip("needs the friend account of the local setup")
    page = login(browser, target, *target.friend)
    try:
        page.goto("/view/simple")
        page.goto("/")
        expect(page.get_by_text("Valheim E2E").first).to_be_visible()
        expect(page.get_by_text("Minecraft E2E")).to_have_count(0)          # no permission for this one
        expect(page.get_by_text("geheim123").first).to_be_visible()          # join password from the startup variables
        expect(page.locator("[data-power=stop]")).to_have_count(0)          # may start and restart, not stop
        no_errors(page)
        response = page.goto("/admin/users")
        assert response.status == 403 or "/admin/users" not in page.url
    finally:
        page.context.close()


@pytest.mark.parametrize("path", ["/admin/users", "/admin/users/1", "/admin/groups", "/admin/automation",
                                  "/admin/automation/history", "/admin/backups", "/admin/backups/new",
                                  "/admin/backups/stored", "/admin/audit", "/admin/system", "/admin/updates",
                                  "/admin/appearance", "/admin/connection", "/account", "/notifications",
                                  "/admin/servers/new", "/admin/servers/new?expert=1", "/glossar",
                                  "/setup?step=friends", "/admin/eggs"])
def test_admin_pages_render(owner, path):
    response = owner.goto(path)
    assert response.status == 200, f"{path}: HTTP {response.status}"
    no_errors(owner)


def test_guided_create_form(owner):
    """Pick a game, fill in the name: the form keeps working in the browser (nothing is created)."""
    owner.goto("/admin/servers/new")
    tiles = owner.locator("#game-grid [data-game]")
    if tiles.count() == 0:
        pytest.skip("no admin key on this instance")
    owner.fill("#game-search", "zzzz-kein-spiel")
    expect(owner.locator("#game-none")).to_be_visible()
    owner.fill("#game-search", "")
    tiles.first.locator("a").first.click()
    owner.fill("[data-name-source]", "E2E Testwelt")
    target = owner.locator("[data-name-target]")
    if target.count():
        expect(target.first).to_have_value(re.compile("E2E Testwelt"))
    owner.locator("details.advanced > summary").click()
    expect(owner.locator("select[name=allocation]")).to_be_visible()
    no_errors(owner)


def test_refused_form_keeps_its_entries(owner, target):
    """A red message instead of a green one, and nothing has to be typed again."""
    if not target.local:
        pytest.skip("changes settings")
    owner.goto("/admin/network")
    owner.fill("input[name=public_host]", "http://not a host")
    owner.locator("form:has(input[name=public_host]) button[type=submit]").click()
    expect(owner.locator("[data-flash-error]")).to_be_visible()
    expect(owner.locator("input[name=public_host]")).to_have_value("http://not a host")
    owner.goto("/admin/network")                                     # only for the one page after the error
    expect(owner.locator("input[name=public_host]")).not_to_have_value("http://not a host")
    no_errors(owner)


def test_server_tabs_lead_to_files_backups_and_schedules(owner, target):
    owner.goto(f"/servers/{target.server}")
    tabs = owner.locator(".server-tabs")
    tabs.locator("a[data-tab-link=konsole]").click()
    expect(owner.locator("#konsole")).to_be_visible()
    for part in ("/files", f"/admin/automation?server={target.server}&from=server",
                 f"/admin/backups/stored?server={target.server}&from=server"):
        owner.goto(f"/servers/{target.server}")
        tabs.locator(f"a[href$='{part}']").click()
        owner.locator(f"a.backlink[href='/servers/{target.server}']").click()
        expect(owner.locator("#server-detail")).to_be_visible()
    no_errors(owner)


def test_settings_are_one_page_and_links_open_folded_sections(owner, target):
    owner.goto(f"/servers/{target.server}/settings")
    expect(owner.locator("input[name=ingame_name]")).to_be_visible()
    if owner.locator("#ports").count() == 0:
        pytest.skip("no admin key on this instance")
    expect(owner.locator("#ports form")).to_be_hidden()
    owner.locator(".section-links a[href='#ports']").click()
    expect(owner.locator("#ports form")).to_be_visible()
    owner.goto(f"/servers/{target.server}/admin#start")              # former address, used in older links
    expect(owner.locator("#start form").first).to_be_visible()
    no_errors(owner)


def test_copy_button_works_with_the_keyboard(owner, target):
    owner.goto(f"/servers/{target.server}")
    owner.locator("[data-copy-button]:visible").first.focus()
    owner.keyboard.press("Enter")
    expect(owner.locator(".toast.ok")).to_be_visible()
    no_errors(owner)
