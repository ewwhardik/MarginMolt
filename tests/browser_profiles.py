"""Run the five live presets and inspect both downloads. Requires Playwright and Chrome."""
import argparse
import json
from pathlib import Path

import jsonschema

from playwright.sync_api import sync_playwright


def download(page, button):
    with page.expect_download(timeout=10000) as pending:
        page.locator(button).click()
    return json.loads(pending.value.path().read_text(encoding="utf-8"))


def check_site(browser, url):
    context = browser.new_context(accept_downloads=True, reduced_motion="reduce")
    page = context.new_page()
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    try:
        page.goto(url, wait_until="domcontentloaded")
        for profile in ("scholarly", "software", "clinical", "regulatory", "rag"):
            page.locator('button[data-view="workspace"]').first.click()
            page.locator("#domain-profile").select_option(profile)
            page.locator("#profile-example").click()
            old = page.evaluate("ui.state?.run")
            page.locator("#start").click()
            page.wait_for_function(
                "old => ui.state?.run !== old && ['complete','error'].includes(ui.state?.status)",
                arg=old, timeout=180000,
            )
            state = page.evaluate("ui.state")
            assert state["status"] == "complete", state["stage"]
            unresolved = state["report"]["unresolved"]
            findings = state["findings"]
            assert findings or unresolved, f"{profile} produced neither evidence nor an unresolved record"
            page.locator('button[data-view="evidence"]').first.click()
            if page.locator("#vex-export").is_enabled():
                vex = download(page, "#vex-export")
                schema = json.loads((Path(__file__).parent / "fixtures/openvex-0.2.0.schema.json").read_text())
                jsonschema.validate(vex, schema, format_checker=jsonschema.Draft202012Validator.FORMAT_CHECKER)
            elif profile == "software":
                assert any("lodash" in row["doi"] for row in unresolved)
            if profile == "rag":
                manifest = download(page, "#rag-export")
                assert manifest["safe_chunk_ids"] == ["local"], manifest
                held = set(manifest["quarantined_chunk_ids"] + manifest["unresolved_chunk_ids"])
                assert held == {"claim", "sdk", "trial"}, manifest
            print(json.dumps({"site": url, "profile": profile, "findings": len(findings),
                              "risks": sorted({f["risk"] for f in findings}),
                              "unresolved": [i["reason"] for i in unresolved]}), flush=True)
        assert not errors, errors
    finally:
        context.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sites", nargs="+")
    args = parser.parse_args()
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="chrome")
        for site in args.sites:
            check_site(browser, site)
        browser.close()
