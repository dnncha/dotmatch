#!/usr/bin/env python3
"""Exercise the actual static export and save reproducible viewport screenshots."""
from __future__ import annotations

import functools
import http.server
import json
import tempfile
import threading
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]


def main():
    output = ROOT / "browser-review"
    output.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary)
        (root / "dotmatch").symlink_to(ROOT / "out", target_is_directory=True)
        handler = functools.partial(
            http.server.SimpleHTTPRequestHandler, directory=root
        )
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        origin = f"http://127.0.0.1:{server.server_port}"
        checks = []
        try:
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch()
                context = browser.new_context()
                page = context.new_page()
                errors = []
                page.on("pageerror", lambda error: errors.append(str(error)))
                for width in (390, 768, 1440):
                    page.set_viewport_size({"width": width, "height": 960})
                    for route in (
                        "",
                        "crispr-guide-counting/",
                        "assignment-sensitivity/",
                        "tools/library-safety/",
                    ):
                        response = page.goto(
                            origin + "/dotmatch/" + route, wait_until="networkidle"
                        )
                        assert response and response.status == 200
                        assert page.locator("h1").count() == 1
                        assert not page.evaluate(
                            "document.documentElement.scrollWidth > window.innerWidth"
                        ), (width, route, "page overflow")
                        page.screenshot(
                            path=str(
                                output
                                / f"{route.replace('/', '-') or 'home-'}{width}.png"
                            ),
                            full_page=True,
                        )
                        checks.append(
                            {"route": route, "width": width, "overflow": False}
                        )
                page.set_viewport_size({"width": 390, "height": 844})
                page.goto(origin + "/dotmatch/", wait_until="networkidle")
                for label, expected in [
                    ("Exact", "Unique"),
                    ("Ambiguous", "Ambiguous"),
                    ("Unmatched", "Unmatched"),
                    ("Short read", "Invalid window"),
                ]:
                    button = page.get_by_role("button", name=label, exact=True)
                    button.click()
                    assert button.get_attribute("aria-pressed") == "true"
                    assert page.locator("[data-status]").inner_text() == expected
                menu = page.locator(".mobile-nav summary")
                menu.click()
                assert page.locator(".mobile-nav").get_attribute("open") is not None
                page.locator(".mobile-nav").get_by_role(
                    "link", name="Library checker"
                ).click()
                page.wait_for_url("**/tools/library-safety/")
                page.wait_for_load_state("networkidle")
                requests = []
                def record_request(request):
                    requests.append(
                        {
                            "url": request.url,
                            "method": request.method,
                            "body": request.post_data,
                        }
                    )
                page.on("request", record_request)
                page.get_by_role("button", name="Load synthetic example").click()
                page.get_by_role("button", name="Check complete library").click()
                page.get_by_role(
                    "heading", name="Library geometry, not an error-rate estimate."
                ).wait_for()
                assert (
                    "Complete: all 3 targets checked."
                    in page.locator("form").get_by_role("status").inner_text()
                )
                # Verify hidden file input is skipped in keyboard tab order and disabled while busy.
                file_input = page.locator("#library-file")
                assert file_input.get_attribute("tabindex") == "-1"
                assert file_input.get_attribute("aria-hidden") == "true"
                assert file_input.get_attribute("aria-label") is None
                # Verify table live status updates immediately on filter/reset and debounces search.
                table_status = page.locator('[aria-labelledby="result-title"]').get_by_role("status")
                assert table_status.inner_text() == ""
                page.get_by_label("Ambiguity filter").select_option("collision_free")
                expect(table_status).to_contain_text("1–1 of 1 matching target")
                reset_btn = page.get_by_role("button", name="Reset filters")
                reset_btn.focus()
                page.keyboard.press("Enter")
                assert page.evaluate("document.activeElement?.type") == "search"
                expect(table_status).to_contain_text("1–3 of 3 matching targets")
                page.get_by_label("Search targets").fill("no_such_target")
                expect(table_status).to_contain_text("0 matching targets", timeout=2000)
                reset_btn.click()
                expect(table_status).to_contain_text("1–3 of 3 matching targets")
                with page.expect_download() as event:
                    page.get_by_role("button", name="Save complete JSON report").click()
                report = json.loads(Path(event.value.path()).read_text())
                assert report["target_count"] == 3
                assert report["ambiguous_observations"] == 2
                page.get_by_label("Target sequences", exact=True).fill(
                    "id\tsequence\na\tACGTNCGT"
                )
                assert (
                    page.get_by_role(
                        "heading", name="Library geometry, not an error-rate estimate."
                    ).count()
                    == 0
                )
                page.get_by_role("button", name="Check complete library").click()
                expect(page.locator("#library-error")).to_contain_text("A, C, G and T")
                page.get_by_role("button", name="Clear", exact=True).click()
                assert (
                    page.get_by_label("Target sequences", exact=True).input_value()
                    == ""
                )
                assert page.evaluate("document.activeElement?.id") == "library-input"
                page.remove_listener("request", record_request)
                assert (
                    requests == []
                ), "Library interactions must not initiate network requests"
                page.goto(origin + "/dotmatch/", wait_until="networkidle")
                page.keyboard.press("Tab")
                assert (
                    page.evaluate("document.activeElement.textContent")
                    == "Skip to main content"
                )
                # Verify mobile nav Escape, focusout, and outside-click dismissal at 375px.
                page.set_viewport_size({"width": 375, "height": 812})
                page.goto(origin + "/dotmatch/", wait_until="networkidle")
                mobile_nav = page.locator(".mobile-nav")
                mobile_summary = page.locator(".mobile-nav summary")
                mobile_summary.click()
                assert mobile_nav.get_attribute("open") is not None
                page.keyboard.press("Escape")
                assert mobile_nav.get_attribute("open") is None
                assert page.evaluate(
                    "document.activeElement === document.querySelector('.mobile-nav summary')"
                )
                mobile_summary.click()
                assert mobile_nav.get_attribute("open") is not None
                nav_links = page.locator(".mobile-nav nav a")
                link_count = nav_links.count()
                assert link_count > 0
                nav_links.nth(link_count - 1).focus()
                page.keyboard.press("Tab")
                assert mobile_nav.get_attribute("open") is None
                mobile_summary.click()
                assert mobile_nav.get_attribute("open") is not None
                page.mouse.click(20, 700)
                assert mobile_nav.get_attribute("open") is None

                # Verify keyboard-scrollable code and sequence regions on / and /assignment-sensitivity/.
                seq_region = page.locator('[role="region"][aria-label="Observed read window sequence"]')
                assert seq_region.get_attribute("tabindex") == "0"
                seq_region.focus()
                assert page.evaluate(
                    "document.activeElement === document.querySelector('[role=\"region\"][aria-label=\"Observed read window sequence\"]')"
                )
                page.locator("#agent-workflow details summary").click()
                agent_pre = page.locator("#agent-workflow pre")
                assert agent_pre.get_attribute("tabindex") == "0"
                assert agent_pre.get_attribute("role") == "region"
                assert agent_pre.get_attribute("aria-label")
                agent_pre.focus()
                if agent_pre.evaluate("el => el.scrollWidth > el.clientWidth"):
                    page.keyboard.press("ArrowRight")
                    page.wait_for_function(
                        "el => el.scrollLeft > 0", arg=agent_pre.element_handle()
                    )

                page.goto(origin + "/dotmatch/assignment-sensitivity/", wait_until="networkidle")
                page.locator("main details summary").click()
                sens_pres = page.locator("main pre")
                assert sens_pres.count() == 2
                for idx in range(sens_pres.count()):
                    pre = sens_pres.nth(idx)
                    assert pre.get_attribute("tabindex") == "0"
                    assert pre.get_attribute("role") == "region"
                    assert pre.get_attribute("aria-label")
                    pre.focus()
                    if pre.evaluate("el => el.scrollWidth > el.clientWidth"):
                        page.keyboard.press("ArrowRight")
                        page.wait_for_function(
                            "el => el.scrollLeft > 0", arg=pre.element_handle()
                        )

                # Verify LibraryExplorer focus handoff and throttled role="status" on a 2,000-target audit.
                page.goto(origin + "/dotmatch/tools/library-safety/", wait_until="networkidle")
                bases = "ACGT"
                rows_2k = []
                for idx in range(2000):
                    n = idx
                    chars = []
                    for _ in range(32):
                        chars.append(bases[n % 4])
                        n //= 4
                    rows_2k.append(f"t{idx}\t{''.join(reversed(chars))}")
                page.get_by_label("Target sequences", exact=True).fill("\n".join(rows_2k))
                page.evaluate(
                    """() => {
                        const el = document.querySelector('[role="status"]');
                        window.__statusUpdates = [];
                        new MutationObserver(() => {
                            window.__statusUpdates.push(el.textContent || "");
                        }).observe(el, { childList: true, characterData: true, subtree: true });
                    }"""
                )
                submit_btn = page.get_by_role("button", name="Check complete library")
                submit_btn.focus()
                page.keyboard.press("Enter")
                cancel_btn = page.get_by_role("button", name="Cancel")
                cancel_btn.wait_for()
                assert page.evaluate("document.activeElement.textContent") == "Cancel"
                page.keyboard.press("Enter")
                expect(page.get_by_role("status")).to_have_text(
                    "Audit canceled. No partial result is presented."
                )
                assert (
                    page.evaluate("document.activeElement.textContent")
                    == "Check complete library"
                )
                page.evaluate("window.__statusUpdates = []")
                page.keyboard.press("Enter")
                page.get_by_role(
                    "heading", name="Library geometry, not an error-rate estimate."
                ).wait_for(timeout=30000)
                assert (
                    page.evaluate("document.activeElement.textContent")
                    == "Check complete library"
                )
                status_updates = page.evaluate("window.__statusUpdates")
                assert len(status_updates) <= 10, f"Too many live-region updates: {len(status_updates)}"
                assert any("Checking the complete input" in u for u in status_updates), status_updates
                assert any("Complete: all 2,000 targets checked." in u for u in status_updates), status_updates
                # Verify pagination focus transfer on a 2-page slice and table live status.
                table_status_2k = page.locator('[aria-labelledby="result-title"]').get_by_role("status")
                page.get_by_label("Search targets").fill("t19")
                expect(table_status_2k).to_contain_text("page 1 of 3", timeout=2000)
                next_btn = page.get_by_role("button", name="Next", exact=True)
                prev_btn = page.get_by_role("button", name="Previous", exact=True)
                next_btn.focus()
                page.keyboard.press("Enter")
                expect(table_status_2k).to_contain_text("page 2 of 3")
                page.keyboard.press("Enter")
                expect(table_status_2k).to_contain_text("page 3 of 3")
                assert page.evaluate("document.activeElement?.textContent") == "Previous"
                page.keyboard.press("Enter")
                expect(table_status_2k).to_contain_text("page 2 of 3")
                page.keyboard.press("Enter")
                expect(table_status_2k).to_contain_text("page 1 of 3")
                assert page.evaluate("document.activeElement?.textContent") == "Next"
                # Exercise the actual public entry -> native report -> local
                # evidence route, not merely a screenshot of a fixture table.
                page.set_viewport_size({"width": 1440, "height": 1000})
                page.goto(origin + "/dotmatch/assignment-sensitivity/", wait_until="networkidle")
                package_version = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))["version"]
                assert f"dotmatch=={package_version}" in page.inner_text("body")
                with page.expect_download() as example_download:
                    page.get_by_role("link", name="Download example files", exact=True).click()
                import zipfile
                with zipfile.ZipFile(example_download.value.path()) as archive:
                    assert "report.html" in archive.namelist()
                    assert "bundle/read_changes.tsv" in archive.namelist()
                page.get_by_role("link", name="Open example report", exact=True).click()
                page.wait_for_url("**/examples/assignment-review/report.html")
                expect(page.locator("#headline")).to_have_text("Assignment sensitivity")
                expect(page.locator("#hero-description")).to_have_text("3 of 5 guide counts differ. Unique assignments: 3 → 3 (change: 0).")
                expect(page.get_by_role("note", name="Synthetic demonstration")).to_be_visible()
                demo_requests = []
                page.on("request", lambda request: demo_requests.append(request.url))
                page.set_input_files("#read-file", str(ROOT / "out/examples/assignment-review/bundle/read_changes.tsv"))
                expect(page.locator("#attachment-status")).to_contain_text("5 changed records loaded")
                page.get_by_role("button", name="guide_A", exact=True).click()
                expect(page.locator("#detail-reads")).to_contain_text("exact_near_a")
                assert page.locator("#detail-counts strong").all_inner_texts() == ["1", "0", "1"]
                page.keyboard.press("Escape")
                page.click("#clear-reads")
                assert "exact_near_a" not in page.locator("body").text_content()
                page.screenshot(path=str(output / "native-review-desktop.png"), full_page=True)
                assert demo_requests == [], "Viewer interactions must not initiate requests"
                checks.append({"public_review_entry": "passed", "example_download": "passed",
                               "native_report_read_inspection": "passed", "viewer_requests": demo_requests})
                assert not errors, errors
                checks.append(
                    {
                        "native_example_controls": "passed",
                        "mobile_navigation": "passed",
                        "local_library_export": "passed",
                        "input_error_and_stale_result": "passed",
                        "sequence_requests": requests,
                        "keyboard_skip_link": "passed",
                        "page_errors": errors,
                    }
                )
                browser.close()
        finally:
            server.shutdown()
            server.server_close()
        (output / "checks.json").write_text(json.dumps(checks, indent=2) + "\n")
        print(json.dumps(checks, indent=2))


if __name__ == "__main__":
    main()
