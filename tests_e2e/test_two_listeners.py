"""Two-listener end-to-end check against a running server (Step 10.7.4).

Not part of the default suite. Run against a dev or staging server:

    pip install playwright && python -m playwright install chromium
    SYNCQ_E2E_URL=http://127.0.0.1:8000 python tests_e2e/test_two_listeners.py

Creates two throwaway accounts, a room, queues a playlist, then asserts live re-ranking on a vote,
skip-quorum progress and that both clients play within 0.4 s of each other.
"""

import os
import secrets
import sys

from playwright.sync_api import TimeoutError as PlaywrightTimeout
from playwright.sync_api import sync_playwright

BASE = os.environ.get("SYNCQ_E2E_URL", "http://127.0.0.1:8000")
PASSWORD = "E2E-" + secrets.token_urlsafe(12)


def register(page, name):
    page.goto(f"{BASE}/register")
    page.fill("#f-username", name)
    page.fill("#f-email", f"{name}@example.com")
    page.fill("#f-password", PASSWORD)
    page.click("button[type=submit]")
    page.wait_for_url("**/lobby")


def unlock_audio(page):
    # The "tap to listen" overlay only appears once playback starts and needs a real gesture.
    try:
        page.wait_for_selector("#unlock", state="visible", timeout=10_000)
    except PlaywrightTimeout:
        return
    page.click("#unlock-btn")
    page.wait_for_selector("#unlock", state="hidden")


def drift(page) -> float:
    text = page.text_content("#debug") or ""
    for line in text.splitlines():
        if line.startswith("drift_s:"):
            return float(line.split(":", 1)[1])
    raise AssertionError(f"no drift in debug overlay: {text!r}")


def main() -> int:
    suffix = secrets.token_hex(3)
    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--autoplay-policy=no-user-gesture-required"])
        host, guest = (browser.new_context().new_page() for _ in range(2))
        register(host, f"e2e_host_{suffix}")
        register(guest, f"e2e_guest_{suffix}")

        host.click("#open-create")
        host.fill("#c-name", f"E2E {suffix}")
        host.click("#create-submit")
        host.wait_for_url("**/r/*")
        code = host.url.rstrip("/").split("/")[-1]

        guest.goto(f"{BASE}/r/{code}")
        guest.click("#join-btn")
        for page in (host, guest):
            page.goto(f"{BASE}/r/{code}?debug=1")

        host.fill("#search-input", "lofi chill")
        host.press("#search-input", "Enter")
        host.wait_for_selector("#drawer .track-row", timeout=20_000)
        host.click("#drawer .btn-primary")
        guest.wait_for_selector("#queue .queue-row", timeout=10_000)
        for page in (host, guest):
            unlock_audio(page)

        rows = guest.eval_on_selector_all("#queue .queue-row", "els => els.map(e => e.dataset.id)")
        target = rows[3]
        guest.click(f'#queue .queue-row[data-id="{target}"] .vote-up')
        host.wait_for_function(
            "id => document.querySelector('#queue .queue-row')?.dataset.id === id",
            arg=target,
            timeout=10_000,
        )

        guest.click("#skip-btn")
        host.wait_for_function(
            "() => /Skip votes: 1 \\/ 2 needed/"
            ".test(document.querySelector('#skip-text').textContent)",
            timeout=10_000,
        )

        guest.wait_for_timeout(6000)  # let both drift engines settle
        samples = []
        for _ in range(5):
            guest.wait_for_timeout(1000)
            samples.append(abs(drift(host) - drift(guest)))
        browser.close()
    worst = max(samples)
    print(f"rank change ok, skip quorum ok, worst |driftA - driftB| = {worst:.3f}s")
    return 0 if worst <= 0.4 else 1


if __name__ == "__main__":
    sys.exit(main())
