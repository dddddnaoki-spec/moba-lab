"""Run with Python Playwright and Chromium installed.

CHROMIUM=/usr/bin/chromium python tests/regression.py
CHROMIUM=/usr/bin/chromium python tests/regression.py --baseline
CHROMIUM=/usr/bin/chromium python tests/regression.py --reproduce-review /path/to/pre-fix-files
"""
import io
import json
import os
from pathlib import Path
import ssl
import socket
import subprocess
import sys
import tempfile
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
BASELINE = "6fa736e25e660fa65fe783a0f53489327b66686a"
BUILD_KEY = "moba-lab-v1"
ITEM_KEY = "moba-lab-item-catalog-v1"
PAGES_PATH = "/moba-lab/"


class AppHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=ROOT, **kwargs)

    def log_message(self, *_):
        pass

    def translate_path(self, path):
        if path.startswith(PAGES_PATH):
            path = path[len(PAGES_PATH) - 1:]
        return super().translate_path(path)

    def send_head(self):
        # Browser offline emulation may not reach Service Worker network requests.
        # Also disconnect the test origin so any cache miss really fails.
        if self.server.offline:
            self.close_connection = True
            try:
                self.connection.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            return None
        path = self.path.split("?")[0]
        if path.startswith(PAGES_PATH):
            path = path[len(PAGES_PATH) - 1:]
        if path == "/" and path not in self.server.overrides:
            path = "/index.html"
        if path in self.server.overrides:
            content = self.server.overrides[path]
            self.send_response(200)
            self.send_header("Content-Type", self.guess_type(path))
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            return io.BytesIO(content)
        return super().send_head()


def old_release():
    return {
        "/" + name: subprocess.check_output(["git", "show", f"{BASELINE}:{name}"], cwd=ROOT)
        for name in ("index.html", "sw.js", "manifest.webmanifest")
    }


def nav(page, tab):
    page.locator(f'[data-tab="{tab}"]').click()


def ready(page, url):
    page.goto(url)
    page.wait_for_function("storageReady && navigator.serviceWorker.controller")


def build(page, name="A", hero="ハカート", item=None, game="ml"):
    nav(page, "add")
    page.select_option("#game", game)
    page.fill("#hero", hero)
    page.fill("#name", name)
    if item:
        page.fill("#item1", item)
    page.locator("#buildForm button[type=submit]").click()


def upload(page, obj):
    nav(page, "backup")
    page.locator("#importFile").set_input_files({
        "name": "test.json", "mimeType": "application/json", "buffer": json.dumps(obj).encode()
    })
    page.locator("#importData").click()
    expect(page.locator("#importData")).to_be_enabled()


def download(page):
    nav(page, "backup")
    with page.expect_download() as event:
        page.locator("#exportData").click()
    return json.loads(event.value.path().read_text())


def expect_message(page, text):
    expect(page.locator("#backupMessage")).to_contain_text(text, use_inner_text=False)


def stored(page, key):
    return page.evaluate("(key) => localStorage.getItem(key)", key)


def add_match(page, build_id, result="win"):
    nav(page, "matches")
    page.select_option("#matchBuild", build_id)
    page.select_option("#matchResult", result)
    page.locator("#matchForm button[type=submit]").click()


def edit_match(page, result, target=None):
    page.locator("#matchList").get_by_role("button", name="修正", exact=True).first.click()
    page.select_option("#matchResult", result)
    if target is not None:
        page.select_option("#matchBuild", target)
    page.locator("#matchForm button[type=submit]").click()


def new_page(browser, **options):
    context = browser.new_context(ignore_https_errors=True, accept_downloads=True, **options)
    page = context.new_page()
    page.on("dialog", lambda dialog: dialog.accept())
    return context, page


def baseline(browser, server, url):
    server.overrides = old_release()
    context, page = new_page(browser)
    ready(page, url)
    build(page, item="絶望の刃")
    build_id = page.evaluate("data[0].id")
    add_match(page, build_id)
    edit_match(page, "loss")
    assert page.evaluate("[data[0].wins, matchWins(data[0])]") == [1, 0]
    nav(page, "stats")
    page.select_option("#calcBuild", build_id)
    page.locator("#itemCatalogList").get_by_role("button", name="削除").first.click()
    expect(page.locator("#calcSummary")).to_contain_text("腐食の大鎌")
    page.evaluate("localStorage.setItem('moba-lab-v1', '{')")
    with page.expect_event("pageerror"):
        page.reload()
    expect(page.locator("#storageStatus")).to_contain_text("確認しています")
    context.close()
    print("BASELINE reproduced stale wins, shifted equipment and startup error")


def workflows(browser, server, url):
    context, page = new_page(browser, viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    ready(page, url)
    assert "2.2" in page.title()
    assert page.evaluate("getComputedStyle(document.documentElement).getPropertyValue('--panel').trim()") == "#fff"
    assert page.evaluate("getComputedStyle(document.querySelector('header')).backgroundImage") != "none"
    assert page.evaluate("getComputedStyle(document.querySelector('#home')).animationName") == "aqua-enter"
    page.emulate_media(reduced_motion="reduce")
    assert page.evaluate("getComputedStyle(document.querySelector('#home')).animationName") == "none"
    page.emulate_media(reduced_motion="no-preference")
    expect(page.locator("#countBuild")).to_have_text("0")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    build(page, name="A <em> & \"'", game="ml")
    build(page, name="B", hero="ラックス", game="wr")
    build(page, name="C", hero="李白", game="hok")
    a, b, c = page.evaluate("data.map(build => build.id)")
    page.select_option("#gameFilter", "hok")
    expect(page.locator("#list .item")).to_have_count(1)
    page.locator("#list").get_by_role("button", name="編集", exact=True).click()
    page.fill("#games", "8")
    page.fill("#wins", "5")
    page.locator("#buildForm button[type=submit]").click()
    expect(page.locator("#countGames")).to_have_text("8")
    add_match(page, c)
    expect(page.locator("#countGames")).to_have_text("1")
    nav(page, "builds")
    page.locator("#list").get_by_role("button", name="削除").click()
    assert page.evaluate("(id) => !data.some(build => build.id === id)", c)
    page.select_option("#gameFilter", "ml")
    page.locator("#list").get_by_role("button", name="改良版を作成").click()
    assert page.evaluate("data[2].parentId === data[0].id && data[2].researchId === data[0].researchId && data[2].versionNo === 2")
    add_match(page, a)
    edit_match(page, "loss")
    assert page.evaluate("[data[0].games,data[0].wins]") == [1, 0]
    edit_match(page, "win")
    assert page.evaluate("[data[0].games,data[0].wins]") == [1, 1]

    nav(page, "builds")
    page.locator("#list").get_by_role("button", name="編集", exact=True).last.click()
    page.fill("#item1", "絶望の刃")
    page.locator("#buildForm button[type=submit]").click()
    nav(page, "matches")
    page.locator("#matchList").get_by_role("button", name="試合詳細を見る").click()
    expect(page.locator("#detailContent")).to_contain_text("装備なし")
    expect(page.locator("#detailContent")).not_to_contain_text("絶望の刃")
    nav(page, "matches")
    edit_match(page, "win", b)
    assert page.evaluate("[data[0].games,data[0].wins,data[1].games,data[1].wins,data[1].matches[0].buildSnapshot.items]") == [0, 0, 1, 1, []]
    page.locator("#matchList").get_by_role("button", name="削除").click()
    assert page.evaluate("[data[1].games,data[1].wins,data[1].matches.length]") == [0, 0, 0]

    nav(page, "stats")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.select_option("#calcBuild", a)
    expect(page.locator("#calcSummary")).to_contain_text("絶望の刃")
    page.locator("#itemCatalogList").get_by_role("button", name="削除").first.click()
    expect(page.locator("#calcSummary")).to_contain_text("絶望の刃")
    page.locator("#itemCatalogList .item").filter(has_text="絶望の刃").get_by_role("button", name="削除").click()
    expect(page.locator("#calcSummary")).to_contain_text("選択装備 0/6")

    payload = download(page)
    assert payload["formatVersion"] == 3
    assert payload["data"]["builds"][0]["name"] == "A <em> & \"'"
    stored_before = stored(page, BUILD_KEY)
    invalid_matches = [
        {"id": "m", "result": "draw"}, {"id": "m", "result": "win", "date": "2026-02-31"},
        {"id": "m", "result": "win", "kills": -1}, {"id": "m", "result": "win", "buildSnapshot": {"items": 5}},
        {"id": "", "result": "win"}, {"id": "m", "result": "win", "assists": True},
    ]
    for match in invalid_matches:
        invalid = {**payload["data"]["builds"][0], "matches": [match]}
        upload(page, [invalid])
        expect_message(page, "変更していません")
        assert stored(page, BUILD_KEY) == stored_before

    unusual_id = 'build\' "<&>\r\n'
    match_id = 'match\' "<&>'
    legacy = {"id": unusual_id, "hero": "<b> &", "name": "旧形式", "lane": "ローム", "status": "研究中",
              "games": 1, "wins": 1, "items": "現在の装備", "notes": "<img alt='literal'>",
              "matches": [{"id": match_id, "result": "win"}]}
    for old_format in ([legacy], {"formatVersion": 1, "builds": [legacy]}, {"formatVersion": 2, "builds": [legacy, {**legacy, "id": "other", "matches": []}]}):
        upload(page, old_format)
        expect_message(page, "復元しました")
        assert page.evaluate("itemCatalog.length") == len(payload["data"]["itemCatalog"])
        assert page.evaluate("new Set(data.map(build => build.researchId)).size === data.length")
    nav(page, "builds")
    page.select_option("#gameFilter", "all")
    page.locator("#list .item").filter(has_text="旧形式").last.get_by_role("button", name="詳細・バージョン").click()
    expect(page.locator("#detailContent")).to_contain_text("研究バージョン比較（1版）")
    assert page.locator("#detailContent img").count() == 0
    page.locator("#detailContent").get_by_role("button", name="試合詳細を見る").click()
    expect(page.locator("#detailContent")).to_contain_text("装備情報の記録なし")
    expect(page.locator("#detailContent")).not_to_contain_text("現在の装備")
    assert page.locator("[onclick]").count() == 0

    upload(page, payload)
    expect_message(page, "復元しました")
    assert download(page)["data"] == payload["data"]
    # Simulate the second write failing, followed by a successful rollback.
    page.evaluate("""() => {
        const original = Storage.prototype.setItem;
        Storage.prototype.setItem = function (key, value) {
            if (key === 'moba-lab-item-catalog-v1') throw Error('simulated quota');
            return original.call(this, key, value);
        };
    }""")
    previous = [stored(page, key) for key in (BUILD_KEY, ITEM_KEY)]
    upload(page, {**payload, "data": {"builds": [], "itemCatalog": []}})
    expect_message(page, "変更していません")
    assert [stored(page, key) for key in (BUILD_KEY, ITEM_KEY)] == previous
    page.reload()
    page.wait_for_function("storageReady")
    # A post-commit rendering error must not be reported as loss or rejection of data.
    page.evaluate("() => { render = () => { throw Error('simulated rendering failure') }; }")
    upload(page, {**payload, "data": {**payload["data"], "builds": payload["data"]["builds"][:1]}})
    expect_message(page, "保存済み")
    assert len(json.loads(stored(page, BUILD_KEY))) == 1
    page.reload()
    page.wait_for_function("storageReady && data.length === 1")
    upload(page, payload)
    expect_message(page, "復元しました")

    server.offline = True
    context.set_offline(True)
    page.reload()
    page.wait_for_function("storageReady && navigator.serviceWorker.controller")
    expect(page.locator("#networkStatus")).to_contain_text("オフライン")
    assert page.evaluate("fetch('./uncached-data.json').then(() => false, () => true)")
    page.goto(url + "?offline-navigation")
    page.wait_for_function("storageReady")
    add_match(page, a)
    page.reload()
    page.wait_for_function("storageReady && data[0].matches.length === 1")
    assert errors == [], errors
    context.close()
    server.offline = False
    print("PASS build/match CRUD, counters, versions, catalog, safe input, backups, mobile width, offline")


def recovery(browser, url):
    context, page = new_page(browser)
    ready(page, url)
    build(page)
    page.evaluate("idbQueue")
    old_builds = stored(page, BUILD_KEY)
    page.evaluate("localStorage.setItem('moba-lab-v1','{'); localStorage.setItem('moba-lab-item-catalog-v1','[]')")
    page.reload()
    page.wait_for_function("storageReady")
    assert stored(page, BUILD_KEY) == old_builds
    assert stored(page, ITEM_KEY) == "[]"
    expect(page.locator("#storageStatus")).to_contain_text("復旧")
    page.reload()
    page.wait_for_function("storageReady")
    assert page.evaluate("itemCatalog.length") == 0
    context.close()

    context, page = new_page(browser)
    await_init = "localStorage.setItem('moba-lab-v1', '{'); localStorage.setItem('moba-lab-item-catalog-v1', '{}')"
    page.goto(url)
    page.wait_for_function("storageReady")
    page.evaluate("""() => {
        idb.close();
        return new Promise(resolve => {indexedDB.deleteDatabase('moba-lab-db-v1').onsuccess = resolve});
    }""")
    page.evaluate(await_init)
    page.reload()
    page.wait_for_function("storageReady")
    expect(page.locator("#storageWarning")).to_contain_text("破損")
    assert stored(page, BUILD_KEY) == "{" and stored(page, ITEM_KEY) == "{}"
    upload(page, {"formatVersion": 2, "builds": []})
    expect_message(page, "完全バックアップ")
    assert stored(page, BUILD_KEY) == "{" and stored(page, ITEM_KEY) == "{}"
    upload(page, {"app": "MOBA LAB", "formatVersion": 3, "data": {"builds": [], "itemCatalog": []}})
    expect_message(page, "復元しました")
    expect(page.locator("#storageWarning")).to_be_hidden()
    assert stored(page, BUILD_KEY) == "[]" and stored(page, ITEM_KEY) == "[]"
    context.close()
    print("PASS IndexedDB recovery, empty catalog, no-copy preservation, explicit restore")


def wait_for_activation(worker):
    worker.evaluate("""() => new Promise((resolve, reject) => {
        const timeout = setTimeout(() => reject(Error('Worker did not activate')), 10000);
        const check = () => {
            if (self.registration.waiting || self.registration.active?.state !== 'activated') {
                setTimeout(check, 25);
            } else {
                clearTimeout(timeout);
                resolve();
            }
        };
        check();
    })""")


def upgrade(browser, server, url):
    server.overrides = old_release()
    context, page = new_page(browser)
    ready(page, url)
    build(page, item="絶望の刃")
    build_id = page.evaluate("data[0].id")
    add_match(page, build_id)
    page.evaluate("idbQueue")
    before = download(page)["data"]
    server.overrides = {}
    page.evaluate("navigator.serviceWorker.ready.then(reg => reg.update())")
    page.wait_for_function("navigator.serviceWorker.getRegistration().then(reg => !!reg.waiting)")
    waiting_worker = context.service_workers[-1]
    page.close()
    wait_for_activation(waiting_worker)
    page = context.new_page()
    page.on("dialog", lambda dialog: dialog.accept())
    page.goto(url)
    page.wait_for_function("navigator.serviceWorker.controller && storageReady")
    if "2.2" not in page.title():
        page.reload()
        page.wait_for_function("storageReady && document.title.includes('2.2')")
    assert download(page)["data"] == before
    assert page.evaluate("caches.keys()") == ["moba-lab-shell-v2-2-r1"]
    server.overrides = {"/" + name: (ROOT / name).read_bytes().replace(b"v2-2-r1", b"v2-2-test-next")
                        for name in ("sw.js", "index.html")}
    page.locator("#checkUpdate").click()
    expect(page.locator("#checkUpdate")).to_have_text("更新を適用")
    with page.expect_navigation():
        page.locator("#checkUpdate").click()
    page.wait_for_function("storageReady && navigator.serviceWorker.controller")
    assert download(page)["data"] == before
    context.close()
    print("PASS same-origin 1.7 -> 2.2 data preservation and waiting/activation UI")


def save_item(page, name):
    nav(page, "stats")
    page.fill("#newItemName", name)
    page.locator("#saveItemData").click()


def storage_failures(browser, url, reproduce=False):
    context, page = new_page(browser)
    ready(page, url)
    build(page, name="first")
    page.evaluate("""() => {
        const original = Storage.prototype.setItem;
        Storage.prototype.setItem = function(key, value) {
            if (key === 'moba-lab-v1') {
                Storage.prototype.setItem = original;
                throw new DOMException('test capacity', 'QuotaExceededError');
            }
            return original.call(this, key, value);
        };
    }""")
    build(page, name="only in IndexedDB")
    save_item(page, "second write")
    page.evaluate("idbQueue")
    assert page.evaluate("readIDBSnapshot().then(snapshot => snapshot.builds.length)") == 2
    page.reload()
    page.wait_for_function("storageReady")
    expected = 1 if reproduce else 2
    assert page.evaluate("data.length") == expected
    assert page.evaluate("readIDBSnapshot().then(snapshot => snapshot.builds.length)") == expected
    if not reproduce:
        # Fail the next IndexedDB transaction, then fail localStorage for the next collection.
        page.evaluate("""() => {
            const original = writeIDBSnapshot;
            writeIDBSnapshot = () => {
                writeIDBSnapshot = original;
                return Promise.reject(new DOMException('test IndexedDB capacity', 'QuotaExceededError'));
            };
        }""")
        save_item(page, "only in localStorage")
        assert page.evaluate("idbQueue") is False
        page.evaluate("""() => {
            const original = Storage.prototype.setItem;
            const originalMirror = writeIDBSnapshot;
            Storage.prototype.setItem = function(key, value) {
                if (key === 'moba-lab-item-catalog-v1') throw new DOMException('test capacity', 'QuotaExceededError');
                return original.call(this, key, value);
            };
            writeIDBSnapshot = () => {
                writeIDBSnapshot = originalMirror;
                return Promise.reject(new DOMException('test IndexedDB capacity', 'QuotaExceededError'));
            };
        }""")
        save_item(page, "neither storage")
        assert page.evaluate("idbQueue") is False
        page.reload()
        page.wait_for_function("storageReady")
        assert page.evaluate("data.length") == 2
        assert page.evaluate("itemCatalog.some(item => item.name === 'only in localStorage')")
        assert not page.evaluate("itemCatalog.some(item => item.name === 'neither storage')")
        # Lose the second restore write and the rollback of the first write.
        committed = download(page)
        page.evaluate("""() => {
            const original = Storage.prototype.setItem;
            let wroteBuilds = false;
            Storage.prototype.setItem = function(key, value) {
                if (key === 'moba-lab-item-catalog-v1' || (key === 'moba-lab-v1' && wroteBuilds)) {
                    throw new DOMException('test partial restore', 'QuotaExceededError');
                }
                if (key === 'moba-lab-v1') wroteBuilds = true;
                return original.call(this, key, value);
            };
        }""")
        upload(page, {**committed, "data": {"builds": [], "itemCatalog": []}})
        expect_message(page, "可能性があります")
        page.reload()
        page.wait_for_function("storageReady")
        expect(page.locator("#storageWarning")).to_contain_text("中断された")
        assert page.evaluate("readIDBSnapshot().then(snapshot => snapshot.builds.length)") == 2
        assert stored(page, BUILD_KEY) == "[]"
        upload(page, committed)
        expect_message(page, "復元しました")
        assert download(page)["data"] == committed["data"]
        # Old-format copies may disagree at the same revision. Neither may be overwritten.
        page.evaluate("""async () => {
            const mirror = await readIDBSnapshot();
            delete mirror.revisions;
            await writeIDBSnapshot(mirror);
            localStorage.setItem('moba-lab-storage-meta-v1', String(mirror.updatedAt));
            localStorage.setItem('moba-lab-v1', '[]');
        }""")
        page.reload()
        page.wait_for_function("storageReady")
        expect(page.locator("#storageWarning")).to_contain_text("判定できません")
        assert stored(page, BUILD_KEY) == "[]"
        assert page.evaluate("readIDBSnapshot().then(snapshot => snapshot.builds.length)") == 2
    context.close()
    print("PASS storage failures and restart" if not reproduce else "REPRO mirrored build lost")


def legacy_roundtrip(browser, server, url, reproduce=False):
    current = server.overrides
    server.overrides = old_release()
    context, page = new_page(browser)
    ready(page, url)
    build(page)
    add_match(page, page.evaluate("data[0].id"))
    edit_match(page, "loss")
    page.locator("#matchList").get_by_role("button", name="削除").click()
    backup = download(page)
    first = backup["data"]["builds"][0]
    assert (first["games"], first["wins"]) == (0, 1)
    context.close()

    server.overrides = current
    context, page = new_page(browser)
    ready(page, url)
    upload(page, backup)
    expect_message(page, "変更していません" if reproduce else "戦績に不整合")
    if not reproduce:
        expect(page.locator("#legacyStatsNotice")).to_be_visible()
        exported = download(page)
        assert exported["data"] == backup["data"]
        upload(page, exported)
        expect_message(page, "戦績に不整合")
        invalid = {**exported, "data": {**exported["data"], "builds": [{**first, "wins": -1}]}}
        upload(page, invalid)
        expect_message(page, "変更していません")
        assert download(page)["data"] == backup["data"]
    context.close()
    print("PASS actual legacy backup round trip" if not reproduce else "REPRO legacy backup rejected")


def attribution(browser, url, reproduce=False):
    context, page = new_page(browser)
    ready(page, url)
    build(page, name="original", item="絶望の刃")
    build(page, name="same title")
    build(page, name="other title", game="wr")
    a, b, c = page.evaluate("data.map(build => build.id)")
    add_match(page, a)
    edit_match(page, "win", b)
    nav(page, "stats")
    expect(page.locator("#buildRateChart")).to_contain_text("original" if reproduce else "same title")
    nav(page, "matches")
    edit_match(page, "win", c)
    nav(page, "stats")
    page.select_option("#analyticsGame", "wr")
    expect(page.locator("#analyticsGames")).to_have_text("0" if reproduce else "1")
    if not reproduce:
        expect(page.locator("#buildRateChart")).to_contain_text("other title")
        nav(page, "matches")
        page.locator("#matchList").get_by_role("button", name="試合詳細を見る").click()
        expect(page.locator("#detailContent h2")).to_contain_text("original")
        expect(page.locator("#detailContent")).to_contain_text("絶望の刃")
        expect(page.locator("#detailContent")).to_contain_text("現在の紐付け先：ハカート｜other title")
    context.close()
    print("PASS current attribution and historical details" if not reproduce else "REPRO stale analytical attribution")


def wait_for_update_from_old_ui(page):
    nav(page, "backup")
    page.evaluate("""async () => {
        const registration = await navigator.serviceWorker.ready;
        window.updateOutcome = new Promise(resolve => {
            const finish = state => {
                clearTimeout(timeout);
                clearInterval(checkWaiting);
                resolve(state);
            };
            const timeout = setTimeout(() => finish('no update event'), 8000);
            const checkWaiting = setInterval(() => {
                if (registration.waiting) finish('installed');
            }, 25);
            registration.addEventListener('updatefound', () => {
                const worker = registration.installing;
                const check = () => {
                    if (['installed', 'redundant', 'activated'].includes(worker.state)) finish(worker.state);
                };
                worker.addEventListener('statechange', check);
                check();
            }, {once: true});
        });
    }""")
    page.locator("#checkUpdate").click()
    return page.evaluate("window.updateOutcome")


def pages_upgrade(browser, server, url, before_fix=None):
    url = url.replace("/index.html", PAGES_PATH + "index.html")
    old = old_release()
    server.overrides = old
    context, page = new_page(browser)
    ready(page, url)
    assert page.evaluate("navigator.serviceWorker.ready.then(reg => reg.scope)") == url.removesuffix("index.html")
    build(page, name="saved before update")
    page.evaluate("idbQueue")
    before = download(page)["data"]
    second = context.new_page()
    second.on("dialog", lambda dialog: dialog.accept())
    ready(second, url)

    current_worker = (before_fix or ROOT) / "sw.js"
    # Serve the old root response with the new worker and the current explicit index.
    server.overrides = {"/sw.js": current_worker.read_bytes(), "/": old["/index.html"],
                        "/index.html": (ROOT / "index.html").read_bytes()}
    outcome = wait_for_update_from_old_ui(page)
    if before_fix:
        assert outcome == "installed"
        page.wait_for_function("""async () => {
            const newCache = await caches.open('moba-lab-shell-v1-7-1');
            const root = await newCache.match('./');
            return root && !(await root.text()).includes('ver.1.7.1');
        }""")
        context.close()
        print("REPRO old root HTML admitted to the replacement cache")
        return

    assert outcome == "redundant", outcome
    assert page.evaluate("caches.keys()") == ["moba-lab-shell-v1-7"]
    fresh, fresh_page = new_page(browser)
    fresh_page.goto(url)
    fresh_page.wait_for_function("storageReady")
    nav(fresh_page, "backup")
    expect(fresh_page.locator("#pwaStatus")).to_contain_text("取得に失敗")
    assert not fresh_page.evaluate("Boolean(navigator.serviceWorker.controller)")
    fresh.close()
    server.offline = True
    context.set_offline(True)
    second.reload()
    second.wait_for_function("storageReady")
    assert "ver.1.7 -" in second.title()
    assert download(second)["data"] == before
    context.set_offline(False)
    server.offline = False

    server.overrides = {"/sw.js": current_worker.read_bytes(), "/index.html": (ROOT / "index.html").read_bytes(),
                        "/monitor.txt": b"activation monitor"}
    monitor = context.new_page()
    monitor.goto(url.replace(PAGES_PATH + "index.html", "/monitor.txt"))
    assert not monitor.evaluate("Boolean(navigator.serviceWorker.controller)")
    outcome = wait_for_update_from_old_ui(page)
    assert outcome == "installed", (outcome, page.locator("#pwaStatus").text_content())
    page.wait_for_function("navigator.serviceWorker.getRegistration().then(reg => !!reg.waiting)")
    page.close()
    assert "ver.1.7 -" in second.title()
    assert second.evaluate("navigator.serviceWorker.getRegistration().then(reg => !!reg.waiting)")
    second.close()
    monitor.wait_for_function("caches.keys().then(keys => !keys.includes('moba-lab-shell-v1-7'))")
    monitor.close()

    page = context.new_page()
    page.on("dialog", lambda dialog: dialog.accept())
    page.goto(url)
    if "2.2" not in page.title():
        page.reload()
    page.wait_for_function("storageReady && navigator.serviceWorker.controller && document.title.includes('2.2')")
    assert download(page)["data"] == before
    assert page.evaluate("caches.keys()") == ["moba-lab-shell-v2-2-r1"]
    server.offline = True
    context.set_offline(True)
    page.goto(url.removesuffix("index.html"))
    page.wait_for_function("storageReady && document.title.includes('2.2')")
    assert download(page)["data"] == before
    context.close()
    server.offline = False
    print("PASS Pages subpath, mixed-release rejection, old UI, waiting tab, offline restart")



def research_analytics(browser, server, url):
    context, page = new_page(browser, viewport={"width": 360, "height": 800}, is_mobile=True, has_touch=True)
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    ready(page, url)
    nav(page, "compare")
    expect(page.locator("#compareResult")).to_contain_text("選択してください")
    base = {"hero": "ノーラン", "name": "時空循環 <img>", "lane": "ジャングル", "status": "研究中",
            "game": "ml", "items": "タフブーツ\\nカースヘルム", "notes": "研究メモ", "games": 3, "wins": 1,
            "id": "a", "researchId": "a", "versionNo": 1,
            "matches": [
                {"id": "m3", "date": "2026-12-04", "result": "win", "kills": 3, "deaths": 2, "assists": 9},
                {"id": "m1", "date": "2026-12-03", "recordedAt": "2026-12-03T10:00:00Z", "result": "loss", "kills": 1, "deaths": 8, "assists": 3},
                {"id": "m2", "date": "2026-12-03", "recordedAt": "2026-12-03T11:00:00Z", "result": "loss", "kills": 3, "deaths": 5, "assists": 10}
            ]}
    second = {**base, "id": "b", "versionNo": 2, "parentId": "a", "items": "タフブーツ\\n別装備", "games": 1, "wins": 1,
              "matches": [{"id": "m4", "result": "win", "kills": 0}]}
    empty = {**base, "id": "c", "researchId": "c", "game": "wr", "hero": "ラックス", "versionNo": 1, "games": 0, "wins": 0, "matches": []}
    legacy = {**base, "id": "d", "researchId": "d", "game": "hok", "hero": "李白", "versionNo": 1, "games": 5, "wins": 2, "matches": []}
    upload(page, [base, second, empty, legacy])
    expect_message(page, "復元しました")
    page.evaluate("idbQueue")
    before = download(page)["data"]
    raw = stored(page, BUILD_KEY)
    raw_items = stored(page, ITEM_KEY)
    nav(page, "builds")
    page.locator("#list .item").filter(has_text="時空循環").last.get_by_role("button", name="詳細・バージョン").click()
    expect(page.locator("#researchGraphs svg")).to_have_count(2)
    assert page.evaluate("researchRecords(data.find(x=>x.id==='a')).map(m=>m.id)") == ["m1", "m2", "m3"]
    assert page.evaluate("researchSeries(researchRecords(data.find(x=>x.id==='a')),'rate').map(Math.round)") == [0, 0, 33]
    expect(page.locator("#researchGraphs")).to_contain_text("5.0")
    expect(page.locator("#researchGraphs")).to_contain_text("7.3")
    expect(page.locator("#researchGraphs")).to_contain_text("100%")
    page.locator("#researchGraphs summary").click()
    expect(page.locator(".research-table tbody tr")).to_have_count(3)
    expect(page.locator(".research-table tbody tr").last).to_contain_text("33%")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.locator(".version-box").last.get_by_role("button", name="この版を見る").click()
    assert page.evaluate("researchMean(data.find(x=>x.id==='b').matches,'deaths')") == "—"
    assert page.evaluate("researchMean(data.find(x=>x.id==='b').matches,'kills')") == "0.0"
    nav(page, "compare")
    page.select_option("#compareA", "a")
    page.select_option("#compareB", "b")
    expect(page.locator("#compareResult")).to_contain_text("同じゲーム・ヒーロー")
    expect(page.locator("#compareResult")).to_contain_text("33%")
    expect(page.locator("#compareResult")).to_contain_text("100%")
    expect(page.locator("#compareResult .changed")).to_have_count(1)
    assert page.locator("#compareResult img").count() == 0
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.select_option("#compareB", "c")
    expect(page.locator("#compareResult")).to_contain_text("参考情報")
    page.select_option("#compareGame", "hok")
    expect(page.locator("#compareA option")).to_have_count(2)
    page.select_option("#compareA", "d")
    page.select_option("#compareB", "d")
    expect(page.locator("#compareResult")).to_contain_text("40%")
    expect(page.locator("#compareResult")).to_contain_text("同じビルド")
    nav(page, "builds")
    page.select_option("#gameFilter", "hok")
    page.locator("#list").get_by_role("button", name="詳細・バージョン").click()
    expect(page.locator("#researchGraphs")).to_contain_text("個別の試合記録がない")
    expect(page.locator("#researchGraphs")).to_contain_text("40%")
    assert stored(page, BUILD_KEY) == raw
    assert stored(page, ITEM_KEY) == raw_items
    assert download(page)["data"] == before
    context.set_offline(True)
    server.offline = True
    try:
        page.reload()
        page.wait_for_function("storageReady && navigator.serviceWorker.controller")
        nav(page, "compare")
        page.select_option("#compareA", "a")
        page.select_option("#compareB", "b")
        expect(page.locator("#compareResult")).to_contain_text("33%")
        assert not errors, errors
    finally:
        server.offline = False
        context.close()
    print("PASS research charts, chronology, missing values, version comparison, A/B filters, read-only data, mobile and offline")



def upgrade_from_v18(browser, server, url):
    previous = "3b912944d5ab70e80ca71089be5f5885a3c6c0c8"
    server.overrides = {"/" + name: subprocess.check_output(
        ["git", "show", f"{previous}:{name}"], cwd=ROOT)
        for name in ("index.html", "sw.js", "manifest.webmanifest")}
    context, page = new_page(browser)
    try:
        ready(page, url)
        assert "ver.1.8" in page.title()
        build(page, name="existing study", item="フリーディングタイム", hero="ノーラン")
        add_match(page, page.evaluate("data[0].id"))
        save_item(page, "既存の手入力装備")
        page.evaluate("idbQueue")
        before = download(page)["data"]
        server.overrides = {}
        page.locator("#checkUpdate").click()
        expect(page.locator("#checkUpdate")).to_have_text("更新を適用")
        with page.expect_navigation():
            page.locator("#checkUpdate").click()
        page.wait_for_function("storageReady && document.title.includes('2.2')")
        assert download(page)["data"] == before
        nav(page, "equipment")
        expect(page.locator("#equipmentList .item")).to_have_count(12)
        assert page.evaluate("caches.keys()") == ["moba-lab-shell-v2-2-r1"]
    finally:
        context.close()
        server.overrides = {}
    print("PASS direct 1.8 -> 2.2 upgrade preserves builds, matches and old catalog")


def equipment_master(browser, server, url):
    context, page = new_page(browser, viewport={"width": 360, "height": 800}, is_mobile=True, has_touch=True)
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    ready(page, url)
    before = download(page)["data"]
    nav(page, "equipment")
    expect(page.locator("#equipmentStatus")).to_contain_text("登録 12件")
    expect(page.locator("#equipmentStatus")).to_contain_text("対象パッチ：未確認")
    expect(page.locator("#equipmentList .item")).to_have_count(12)
    page.fill("#equipmentSearch", "フリーディングタイム")
    expect(page.locator("#equipmentList .item")).to_have_count(1)
    expect(page.locator("#equipmentList")).to_contain_text("フリーティングタイム")
    expect(page.locator("#equipmentList")).to_contain_text("未確認")
    expect(page.locator("#equipmentList")).to_contain_text("30%")
    page.fill("#equipmentSearch", "FLEETING TIME")
    expect(page.locator("#equipmentList .item")).to_have_count(1)
    page.select_option("#equipmentFilter", "verified")
    expect(page.locator("#equipmentList .item")).to_have_count(0)
    page.select_option("#equipmentFilter", "external")
    expect(page.locator("#equipmentList .item")).to_have_count(1)
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert page.evaluate("""() => {
        for (const change of [
            d => d.game = 'wr',
            d => d.items.push(d.items[0]),
            d => d.items[0].stats.hp = '0',
            d => d.items[0].source = 'javascript:alert(1)'
        ]) {
            const d = structuredClone(equipmentMaster);
            change(d);
            try { normalizeEquipmentMaster(d); return false; } catch(e) {}
        }
        return equipmentMaster.items[0].stats.hp === 0 &&
               equipmentMaster.items[0].stats.adaptive === null;
    }""")
    assert download(page)["data"] == before
    server.offline = True
    context.set_offline(True)
    try:
        page.reload()
        page.wait_for_function("storageReady && navigator.serviceWorker.controller")
        nav(page, "equipment")
        expect(page.locator("#equipmentList .item")).to_have_count(12)
        assert not errors, errors
    finally:
        server.offline = False
        context.close()
    print("PASS equipment master, aliases, provenance, validation, read-only data and offline")



def simulator(browser, server, url):
    context, page = new_page(browser, viewport={"width": 360, "height": 800}, is_mobile=True, has_touch=True)
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    ready(page, url)
    base = {"id": "sim-ml", "hero": "ノーラン", "name": "時空循環", "lane": "ジャングル",
            "status": "研究中", "game": "ml", "games": 0, "wins": 0, "matches": [],
            "items": "\n".join(["タフブーツ", "カースヘルム", "フリーディングタイム",
                                "ブレストプレート", "クイーンズウィング", "守り人の兜"])}
    partial = {**base, "id": "sim-partial", "hero": "ルビー", "items": "タフブーツ\n\n未登録 <img>"}
    other = {**base, "id": "sim-wr", "game": "wr", "hero": "ラックス"}
    upload(page, [base, partial, other])
    expect_message(page, "復元しました")
    page.evaluate("idbQueue")
    before = download(page)["data"]
    raw = stored(page, BUILD_KEY)
    raw_items = stored(page, ITEM_KEY)
    nav(page, "simulator")
    expect(page.locator("#simSlots select")).to_have_count(6)
    expect(page.locator("#simBuild option")).to_have_count(3)
    expect(page.locator("#simTotals .statcell b").first).to_have_text("—")
    page.select_option("#simBuild", "sim-ml")
    page.click("#simLoad")
    assert page.locator("#simItem2").input_value() == "fleeting-time"
    assert page.locator("#simTotals .statcell b").all_text_contents() == ["5150", "20", "38", "35", "60", "—", "10", "11500"]
    expect(page.locator("#simTotals .statcell").nth(4)).to_contain_text("未確認 4枠")
    expect(page.locator("#simEffects")).to_contain_text("30%")
    expect(page.locator("#simNotice")).to_contain_text("対象パッチ：未確認")
    page.select_option("#simItem5", "oracle")
    assert page.locator("#simTotals .statcell b").all_text_contents()[:4] == ["4200", "40", "58", "45"]
    page.select_option("#simItem5", "tough-boots")
    expect(page.locator("#simNotice")).to_contain_text("重複")
    page.select_option("#simBuild", "sim-partial")
    page.click("#simLoad")
    expect(page.locator("#simMissing2")).to_contain_text("未登録 <img>")
    assert page.locator("#simSlots img").count() == 0
    expect(page.locator("#simNotice")).to_contain_text("未照合 1枠")
    expect(page.locator("#simTotals .statcell").first).to_contain_text("未確認 1枠")
    page.click("#simClear")
    expect(page.locator("#simNotice")).to_contain_text("選択 0/6")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert stored(page, BUILD_KEY) == raw
    assert stored(page, ITEM_KEY) == raw_items
    assert download(page)["data"] == before
    server.offline = True
    context.set_offline(True)
    try:
        page.reload()
        page.wait_for_function("storageReady && navigator.serviceWorker.controller")
        nav(page, "simulator")
        expect(page.locator("#simSlots select")).to_have_count(6)
        page.select_option("#simBuild", "sim-ml")
        page.click("#simLoad")
        expect(page.locator("#simTotals .statcell b").last).to_have_text("11500")
        assert not errors, errors
    finally:
        server.offline = False
        context.close()
    print("PASS simulator totals, aliases, unknowns, duplicates, game filtering, read-only and offline")


def upgrade_from_v19(browser, server, url):
    previous = "460d6315975068f1d2e0b477989a165604cda506"
    server.overrides = {"/" + name: subprocess.check_output(
        ["git", "show", f"{previous}:{name}"], cwd=ROOT)
        for name in ("index.html", "sw.js", "manifest.webmanifest", "equipment-ml.json")}
    context, page = new_page(browser)
    try:
        ready(page, url)
        assert "ver.1.9" in page.title()
        build(page, name="existing study", item="フリーディングタイム", hero="ノーラン")
        add_match(page, page.evaluate("data[0].id"))
        save_item(page, "既存の手入力装備")
        page.evaluate("idbQueue")
        before = download(page)["data"]
        server.overrides = {}
        page.locator("#checkUpdate").click()
        expect(page.locator("#checkUpdate")).to_have_text("更新を適用")
        with page.expect_navigation():
            page.locator("#checkUpdate").click()
        page.wait_for_function("storageReady && document.title.includes('2.2')")
        assert download(page)["data"] == before
        nav(page, "simulator")
        expect(page.locator("#simSlots select")).to_have_count(6)
        assert page.evaluate("caches.keys()") == ["moba-lab-shell-v2-2-r1"]
    finally:
        context.close()
        server.overrides = {}
    print("PASS direct 1.9 -> 2.2 upgrade preserves builds, matches and old catalog")



def research_evaluation(browser, server, url):
    context, page = new_page(browser, viewport={"width": 360, "height": 800}, is_mobile=True, has_touch=True)
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    ready(page, url)
    legacy = {"id": "old", "hero": "ノーラン", "name": "旧研究", "lane": "ジャングル", "status": "研究中",
              "game": "ml", "items": "タフブーツ", "games": 1, "wins": 1,
              "matches": [{"id": "old-match", "result": "win", "date": "2026-12-01", "kills": 2}]}
    upload(page, [legacy])
    expect_message(page, "復元しました")
    nav(page, "builds")
    page.locator("#list").get_by_role("button", name="編集", exact=True).click()
    page.fill("#emblem", "アサシン <img> / タレント")
    page.locator("#buildForm button[type=submit]").click()
    nav(page, "matches")
    page.select_option("#matchBuild", "old")
    page.select_option("#matchResult", "loss")
    page.fill("#matchDuration", "15:32")
    page.fill("#matchScore", "8.5")
    page.select_option("#matchAchievement", "4")
    page.locator("#matchForm button[type=submit]").click()
    assert page.evaluate("[data[0].matches[1].durationSeconds,data[0].matches[1].gameScore,data[0].matches[1].achievement]") == [932, 8.5, 4]
    assert page.evaluate("data[0].matches[1].buildSnapshot.emblem") == "アサシン <img> / タレント"
    assert page.evaluate("researchMean(data[0].matches,'achievement')") == "4.0"
    nav(page, "builds")
    page.locator("#list").get_by_role("button", name="詳細・バージョン").click()
    expect(page.locator("#achievementChart")).to_contain_text("平均 4.0 / 5")
    expect(page.locator("#achievementChart")).to_contain_text("評価 1 / 2試合")
    expect(page.locator("#achievementChart svg")).to_have_count(1)
    assert page.locator("#detailContent img").count() == 0
    page.locator("#detailContent").get_by_role("button", name="この版を直接編集").click()
    page.fill("#emblem", "新構成")
    page.locator("#buildForm button[type=submit]").click()
    assert page.evaluate("data[0].matches[1].buildSnapshot.emblem") == "アサシン <img> / タレント"
    nav(page, "matches")
    page.locator("#matchList").get_by_role("button", name="修正", exact=True).first.click()
    assert page.locator("#matchDuration").input_value() == "15:32"
    assert page.locator("#matchScore").input_value() == "8.5"
    assert page.locator("#matchAchievement").input_value() == "4"
    page.fill("#matchDuration", "")
    page.fill("#matchScore", "0")
    page.select_option("#matchAchievement", "")
    page.locator("#matchForm button[type=submit]").click()
    assert page.evaluate("[data[0].matches[1].durationSeconds,data[0].matches[1].gameScore,data[0].matches[1].achievement]") == [None, 0, None]
    assert page.evaluate("researchMean(data[0].matches,'achievement')") == "—"
    assert page.evaluate("researchMean(data[0].matches,'gameScore')") == "0.0"
    assert page.evaluate("data[0].matches[0].achievement === undefined")
    assert page.evaluate("validResearchFields({achievement:6}) === false && validResearchFields({gameScore:-1}) === false && validResearchFields({durationSeconds:NaN}) === false")
    page.evaluate("idbQueue")
    payload = download(page)
    upload(page, payload)
    expect_message(page, "復元しました")
    assert download(page)["data"] == payload["data"]
    server.offline = True
    context.set_offline(True)
    try:
        page.reload()
        page.wait_for_function("storageReady && navigator.serviceWorker.controller")
        nav(page, "builds")
        page.locator("#list").get_by_role("button", name="詳細・バージョン").click()
        expect(page.locator("#achievementChart")).to_contain_text("まだ評価がありません")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert not errors, errors
    finally:
        server.offline = False
        context.close()
    print("PASS research evaluation, optional values, history snapshots, edits, backup and offline")


def upgrade_from_v20(browser, server, url):
    previous = "bf4ee0a0d2c5edd99585f6133e2c9672f0a2ade5"
    server.overrides = {"/" + name: subprocess.check_output(
        ["git", "show", f"{previous}:{name}"], cwd=ROOT)
        for name in ("index.html", "sw.js", "manifest.webmanifest", "equipment-ml.json")}
    context, page = new_page(browser)
    try:
        ready(page, url)
        assert "ver.2.0" in page.title()
        build(page, name="existing study", item="タフブーツ", hero="ノーラン")
        add_match(page, page.evaluate("data[0].id"))
        save_item(page, "既存の手入力装備")
        page.evaluate("idbQueue")
        before = download(page)["data"]
        server.overrides = {}
        page.locator("#checkUpdate").click()
        expect(page.locator("#checkUpdate")).to_have_text("更新を適用")
        with page.expect_navigation():
            page.locator("#checkUpdate").click()
        page.wait_for_function("storageReady && document.title.includes('2.2')")
        assert download(page)["data"] == before
        nav(page, "matches")
        expect(page.locator("#matchAchievement")).to_have_value("")
        assert page.evaluate("caches.keys()") == ["moba-lab-shell-v2-2-r1"]
    finally:
        context.close()
        server.overrides = {}
    print("PASS direct 2.0 -> 2.2 upgrade preserves existing research data")



def ai_export(browser, server, url):
    context, page = new_page(browser, viewport={"width": 360, "height": 800}, is_mobile=True, has_touch=True)
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    ready(page, url)
    base = {"id": "ai-a", "hero": "ノーラン", "name": "時空循環", "lane": "ジャングル",
            "status": "研究中", "game": "ml", "items": "タフブーツ", "emblem": "現在の構成",
            "notes": "研究目的 <img>", "games": 2, "wins": 1,
            "matches": [{"id": "m2", "result": "loss", "date": "2026-12-05", "kills": 0,
                         "deaths": 2, "assists": 5, "durationSeconds": 932, "gameScore": 0,
                         "achievement": 4, "memo": "離脱と再突入",
                         "buildSnapshot": {"game": "ml", "hero": "ノーラン", "items": ["旧装備"], "emblem": "旧構成"}},
                        {"id": "m1", "result": "win", "date": "2026-12-01", "kills": 2}]}
    b = {**base, "id": "ai-b", "name": "改良", "games": 3, "wins": 2, "matches": []}
    c = {**b, "id": "ai-c", "game": "wr"}
    d = {**b, "id": "ai-d", "hero": "ルビー"}
    upload(page, [base, b, c, d])
    expect_message(page, "復元しました")
    page.evaluate("idbQueue")
    before = download(page)["data"]
    raw = stored(page, BUILD_KEY)
    raw_items = stored(page, ITEM_KEY)
    def payload():
        return json.loads(page.locator("#aiOutput").input_value().split("--- 研究データ ---\n", 1)[1])
    nav(page, "aiLab")
    expect(page.locator("#aiCopy")).to_be_disabled()
    page.click("#aiGenerate")
    expect(page.locator("#aiStatus")).to_contain_text("分析対象を選択")
    page.select_option("#aiBuildA", "ai-a")
    page.fill("#aiQuestion", "生存性を分析")
    page.click("#aiGenerate")
    p = payload()
    assert p["schema"] == "moba-lab-ai-export/1" and p["buildCount"] == 1
    assert p["additionalQuestion"] == "生存性を分析"
    r = p["builds"][0]
    assert r["currentEmblem"] == "現在の構成"
    assert r["researchNotes"] == "研究目的 <img>"
    assert [m["matchId"] for m in r["matches"]] == ["m1", "m2"]
    assert r["matches"][0]["historicalBuild"] is None and r["matches"][0]["achievement"] is None
    assert r["matches"][1]["historicalBuild"]["emblem"] == "旧構成"
    assert r["matches"][1]["historicalBuild"]["equipment"] == ["旧装備"]
    assert r["matches"][1]["gameScore"] == 0 and r["matches"][1]["durationSeconds"] == 932
    assert r["averages"]["achievement"] == {"mean": 4, "recordedCount": 1}
    assert r["averages"]["gameScore"] == {"mean": 0, "recordedCount": 1}
    assert r["totals"]["source"] == "individual_match_records"
    assert page.locator("#aiLab img").count() == 0
    output = page.locator("#aiOutput").input_value()
    with page.expect_download() as event:
        page.click("#aiDownload")
    assert event.value.path().read_text(encoding="utf-8") == output
    assert event.value.suggested_filename.endswith(".txt")
    page.evaluate("""() => Object.defineProperty(navigator, 'clipboard', {configurable:true,
        value:{writeText:async value => {window.testCopiedText=value;}}})""")
    page.click("#aiCopy")
    expect(page.locator("#aiStatus")).to_contain_text("コピーしました")
    assert page.evaluate("window.testCopiedText") == output
    page.evaluate("""() => Object.defineProperty(navigator, 'clipboard', {configurable:true,
        value:{writeText:async () => {throw Error('denied');}}})""")
    page.click("#aiCopy")
    expect(page.locator("#aiStatus")).to_contain_text("自動コピーできませんでした")
    page.select_option("#aiMode", "compare")
    expect(page.locator("#aiCopy")).to_be_disabled()
    page.select_option("#aiBuildB", "ai-a")
    page.click("#aiGenerate")
    expect(page.locator("#aiCopy")).to_be_disabled()
    page.select_option("#aiBuildB", "ai-b")
    page.click("#aiGenerate")
    p = payload()
    assert p["comparison"] == {"A": "ai-a", "B": "ai-b", "sameGame": True, "sameHero": True}
    assert p["builds"][1]["totals"]["source"] == "legacy_manual_counters"
    assert p["builds"][1]["totals"]["games"] == 3 and p["builds"][1]["matches"] == []
    page.select_option("#aiMode", "hero")
    page.select_option("#aiHero", page.evaluate("aiHeroKey(data.find(b=>b.id==='ai-a'))"))
    page.click("#aiGenerate")
    assert [b["buildId"] for b in payload()["builds"]] == ["ai-a", "ai-b"]
    page.select_option("#aiMode", "all")
    page.click("#aiGenerate")
    assert payload()["buildCount"] == 4 and payload()["individualMatchCount"] == 2
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert stored(page, BUILD_KEY) == raw and stored(page, ITEM_KEY) == raw_items
    assert download(page)["data"] == before
    server.offline = True
    context.set_offline(True)
    try:
        page.reload()
        page.wait_for_function("storageReady && navigator.serviceWorker.controller")
        nav(page, "aiLab")
        page.select_option("#aiMode", "all")
        page.click("#aiGenerate")
        assert payload()["buildCount"] == 4
        assert not errors, errors
    finally:
        server.offline = False
        context.close()
    print("PASS AI export scopes, chronology, missing values, historical data, copy, TXT, read-only and offline")


def upgrade_from_v21(browser, server, url):
    previous = "77348dbcd57e67ae467ecb9eff5b708f37ae5664"
    server.overrides = {"/" + name: subprocess.check_output(
        ["git", "show", f"{previous}:{name}"], cwd=ROOT)
        for name in ("index.html", "sw.js", "manifest.webmanifest", "equipment-ml.json")}
    context, page = new_page(browser)
    try:
        ready(page, url)
        assert "ver.2.1" in page.title()
        build(page, name="existing study", item="タフブーツ", hero="ノーラン")
        nav(page, "matches")
        page.fill("#matchDuration", "15:32")
        page.fill("#matchScore", "8.5")
        page.select_option("#matchAchievement", "4")
        page.locator("#matchForm button[type=submit]").click()
        save_item(page, "既存の手入力装備")
        page.evaluate("idbQueue")
        before = download(page)["data"]
        server.overrides = {}
        page.locator("#checkUpdate").click()
        expect(page.locator("#checkUpdate")).to_have_text("更新を適用")
        with page.expect_navigation():
            page.locator("#checkUpdate").click()
        page.wait_for_function("storageReady && document.title.includes('2.2')")
        assert download(page)["data"] == before
        nav(page, "aiLab")
        page.select_option("#aiMode", "all")
        page.click("#aiGenerate")
        assert '"achievement": 4' in page.locator("#aiOutput").input_value()
        assert page.evaluate("caches.keys()") == ["moba-lab-shell-v2-2-r1"]
    finally:
        context.close()
        server.overrides = {}
    print("PASS direct 2.1 -> 2.2 upgrade preserves research evaluations and catalog")


def main():
    with tempfile.TemporaryDirectory(prefix="moba-lab-test-") as work:
        cert, key = Path(work) / "cert.pem", Path(work) / "key.pem"
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
                        "-subj", "/CN=localhost", "-keyout", key, "-out", cert],
                       check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        tls.load_cert_chain(cert, key)
        with ThreadingHTTPServer(("127.0.0.1", 0), AppHandler) as server, sync_playwright() as playwright:
            server.overrides = {}
            server.offline = False
            server.socket = tls.wrap_socket(server.socket, server_side=True)
            threading.Thread(target=server.serve_forever, daemon=True).start()
            url = f"https://127.0.0.1:{server.server_port}/index.html"
            try:
                browser = playwright.chromium.launch(executable_path=os.environ.get("CHROMIUM"),
                                                     args=["--ignore-certificate-errors"])
                if "--baseline" in sys.argv:
                    baseline(browser, server, url)
                elif "--reproduce-review" in sys.argv:
                    source = Path(sys.argv[sys.argv.index("--reproduce-review") + 1])
                    server.overrides = {"/"+name: (source/name).read_bytes() for name in ("index.html", "sw.js")}
                    storage_failures(browser, url, reproduce=True)
                    legacy_roundtrip(browser, server, url, reproduce=True)
                    attribution(browser, url, reproduce=True)
                    pages_upgrade(browser, server, url, before_fix=source)
                elif "--pages" in sys.argv:
                    pages_upgrade(browser, server, url)
                else:
                    storage_failures(browser, url)
                    legacy_roundtrip(browser, server, url)
                    attribution(browser, url)
                    workflows(browser, server, url)
                    research_analytics(browser, server, url)
                    equipment_master(browser, server, url)
                    upgrade_from_v18(browser, server, url)
                    simulator(browser, server, url)
                    upgrade_from_v19(browser, server, url)
                    research_evaluation(browser, server, url)
                    upgrade_from_v20(browser, server, url)
                    ai_export(browser, server, url)
                    upgrade_from_v21(browser, server, url)
                    recovery(browser, url)
                    upgrade(browser, server, url)
                    pages_upgrade(browser, server, url)
                browser.close()
            finally:
                server.shutdown()


if __name__ == "__main__":
    main()
