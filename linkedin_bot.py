import json
import os
import random
import re
import select
import shutil
import socket
import sqlite3
import subprocess
import sys
import traceback
import time
import urllib.parse
from datetime import datetime, timedelta
from pathlib import Path

from selenium import webdriver
from selenium.common.exceptions import InvalidSessionIdException, NoSuchWindowException, TimeoutException, WebDriverException
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.action_chains import ActionChains
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys

from profile_diagnostics import step_line, summarize_profile_links
from profile_qualification import (
    DECISION_QUALIFIED,
    DECISION_REJECTED,
    DECISION_REVIEW,
    evaluate_profile_qualification,
    format_date_diagnostic,
    classify_experience_capture,
)

DEBUG_HOST = "127.0.0.1"
DEBUG_PORT = 9222
DEBUG_ADDRESS = f"{DEBUG_HOST}:{DEBUG_PORT}"
CHROME_PROFILE = Path.home() / "chrome-linkedin-debug"
SENT_LOG_PATH = Path(__file__).resolve().parent / "sent_log.txt"
CRM_DB_PATH = Path(__file__).resolve().parent / "linkedin_leads.db"
DAILY_ACTION_LIMIT = 12
MAX_SEARCH_PAGES = 3
MAX_PROFILES_PER_QUERY = 25
RECENT_ACCEPT_DAYS = 7
FOLLOW_UP_DAYS = 5
CONFIRM_TIMEOUT_SEC = 60
CONNECT_DISABLED_TODAY = False
STOP_RUN = False
CRM_READY = False
SEARCH_SEGMENTS = (
    ("NIT/IIT/BITS alumni", "NIT OR IIT OR BITS software engineer"),
    ("Software Engineer", "software engineer"),
    ("Backend", "backend engineer"),
    ("Fullstack", "fullstack engineer"),
    ("AI/ML", "AI machine learning engineer"),
    ("Data", "data engineer OR data scientist"),
    ("DevOps", "DevOps engineer"),
    ("Product", "product manager technology"),
    ("Operations", "technology operations"),
    ("Founder", "technology founder"),
    ("Startup", "startup technology"),
    ("Tech Lead", "technical lead engineer"),
)
QUALITY_MIN_SCORE = 40
SEGMENT_ROLE_TAGS = {
    "Software Engineer",
    "Product",
    "Operations",
    "Founder",
    "Tech Lead",
}
CONNECT_NOTE = (
    "Hey, came across your profile — solid stuff. "
    "Would love to connect and exchange notes sometime."
)
# Markers to detect which stage WE already sent
STAGE_MARKERS = {
    "opening": (
        "how is life going",
        "how are things going lately",
        "just checking in",
        "life kaisi",
    ),
    "side_gig": (
        "side gigs or entrepreneurial",
        "open to exploring any side",
        "side gig",
        "entrepreneurial projects",
    ),
    "motivation": (
        "extra income",
        "build/own a solid venture",
        "vision to build",
        "own a solid venture",
    ),
    "call_invite": (
        "10-15 min intro chat",
        "wavelengths match",
        "intro chat sometime this week",
    ),
    "soft_exit": (
        "completely understandable, bhai",
        "catch up down the line",
        "focus on your current",
    ),
    "clarification": (
        "assume you're busy",
        "did my previous text make sense",
    ),
    "follow_up": (
        "just bumping this",
        "circling back",
        "gentle bump",
        "jab time mile",
    ),
}
PITCH_MARKERS = (
    "thanks for connecting",
    "how is life going at",
    "how are things going lately",
    "fellow sharp alumni",
    "saw your solid profile",
    "life kaisi",
    "side gigs or entrepreneurial",
    "extra income",
    "10-15 min intro chat",
    "completely understandable, bhai",
    "assume you're busy",
    "did my previous text make sense",
    "just bumping this",
    "circling back",
)
REPLY_MARKERS = (
    "side gigs or entrepreneurial",
    "extra income",
    "10-15 min intro chat",
    "completely understandable, bhai",
    "assume you're busy",
    "just bumping this",
)
TECH_ACK_KEYWORDS = (
    "react", "node", "python", "java", "golang", "go ", "aws", "azure", "gcp",
    "kubernetes", "docker", "backend", "frontend", "fullstack", "full stack",
    "sde", "devops", "ml", "ai ", "data", "salesforce", "android", "ios",
    "flutter", "next.js", "nextjs", "typescript", "javascript", "spring",
    "product", "ops", "operations", "pm ", "program manager", "engineer",
)
CONNECT_XPATHS = [
    "//main//button[.//span[normalize-space()='Connect'] or normalize-space()='Connect']",
    "//button[.//span[normalize-space()='Connect']]",
    "//button[contains(@aria-label, 'Invite') and contains(@aria-label, 'connect')]",
    "//button[contains(@aria-label, 'Connect')]",
    "//div[@role='dialog']//button[.//span[normalize-space()='Connect']]",
]
MESSAGE_XPATHS = [
    "//div[contains(@class,'pvs-profile-actions')]//button[.//span[normalize-space()='Message'] or normalize-space()='Message']",
    "//div[contains(@class,'pvs-profile-actions')]//a[.//span[normalize-space()='Message'] or normalize-space()='Message']",
    "//div[contains(@class,'pv-top-card')]//div[contains(@class,'pvs-profile-actions')]//button[.//span[normalize-space()='Message'] or normalize-space()='Message']",
    "//div[contains(@class,'pv-top-card')]//div[contains(@class,'pvs-profile-actions')]//a[.//span[normalize-space()='Message'] or normalize-space()='Message']",
    "//section[contains(@class,'artdeco-card') and contains(@class,'pv-top-card')]//button[.//span[normalize-space()='Message'] or normalize-space()='Message']",
]
MENU_MESSAGE_XPATHS = [
    "//div[@role='menu']//*[normalize-space()='Message']",
    "//div[contains(@class,'artdeco-dropdown')]//*[normalize-space()='Message']",
]
PENDING_XPATHS = [
    "//main//button[.//span[normalize-space()='Pending'] or normalize-space()='Pending']",
    "//main//button[.//span[normalize-space()='Requested'] or normalize-space()='Requested']",
    "//main//button[contains(., 'Invitation sent')]",
    "//button[contains(@aria-label,'Pending')]",
    "//button[contains(@aria-label,'Invitation sent')]",
]
MORE_XPATHS = [
    "//main//button[.//span[normalize-space()='More'] or contains(@aria-label,'More actions') or contains(@aria-label,'More')]",
    "//div[contains(@class,'pvs-profile-actions')]//button[contains(@aria-label,'More')]",
]
FOLLOW_XPATHS = [
    "//main//button[.//span[normalize-space()='Follow'] or normalize-space()='Follow']",
    "//button[.//span[normalize-space()='Follow'] or normalize-space()='Follow']",
    "//button[contains(@aria-label,'Follow') and not(contains(@aria-label,'Following'))]",
]
OWN_PROFILE_XPATHS = [
    "//a[contains(normalize-space(),'Add profile section')]",
    "//button[contains(normalize-space(),'Add profile section')]",
    "//a[contains(normalize-space(),'Edit profile')]",
    "//button[contains(normalize-space(),'Edit profile')]",
    "//a[contains(@href,'/edit/intro')]",
]
COMPOSE_SELECTORS = [
    "div.msg-form__contenteditable",
    "div.msg-form__msg-content-container div[contenteditable='true']",
    "div[contenteditable='true'][role='textbox']",
    "div.msg-overlay-conversation-bubble div[contenteditable='true']",
    "form.msg-form div[contenteditable='true']",
    "p.msg-form__placeholder",
    "div[aria-label='Write a message…']",
    "div[aria-label='Write a message...']",
]
COMPOSE_XPATHS = [
    "//div[contains(@class,'msg-overlay-conversation-bubble')]//div[@contenteditable='true']",
    "//form[contains(@class,'msg-form')]//div[@contenteditable='true']",
    "//div[@contenteditable='true' and contains(translate(@aria-label,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'write a message')]",
    "//div[@contenteditable='true' and contains(translate(@aria-placeholder,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'write a message')]",
    "//p[contains(@class,'msg-form__placeholder')]",
    "//*[contains(normalize-space(),'Write a message')]",
    "//div[@role='textbox' and @contenteditable='true']",
]
SEND_XPATHS = [
    "//button[contains(@class,'msg-form__send-btn')]",
    "//form[contains(@class,'msg-form')]//button[@type='submit']",
    "//button[@type='submit' and contains(@class,'msg-form')]",
    "//div[contains(@class,'msg-overlay-conversation-bubble')]//button[normalize-space()='Send']",
    "//span[normalize-space()='Send']/ancestor::button[1]",
    "//button[normalize-space()='Send']",
]
MESSAGING_NAV_XPATHS = [
    "//a[contains(@href,'/messaging') and not(contains(@href,'/compose'))]",
    "//*[@id='global-nav']//a[contains(@href,'/messaging')]",
    "//button[contains(@aria-label,'Messaging')]",
]
MESSAGING_SEARCH_XPATHS = [
    "//input[contains(translate(@placeholder,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'search messages')]",
    "//input[contains(@class,'msg-search-form__search-field')]",
    "//input[contains(@class,'msg-overlay-list-bubble-search')]",
    "//aside[contains(@class,'msg')]//input[@type='text' or @type='search']",
    "//div[contains(@class,'msg-overlay-list-bubble')]//input",
]
HISTORY_SELECTORS = [
    ".msg-s-event-listitem__body",
    ".msg-s-event-listitem p",
    "p.msg-s-event-listitem__body",
]
HISTORY_CONTAINER_SELECTORS = [
    ".msg-s-message-list-content",
    "ul.msg-s-message-list-content",
    "div.msg-s-message-list",
    ".msg-overlay-conversation-bubble__content-wrapper",
]
LOGGED_IN_PATHS = (
    "/feed",
    "/mynetwork",
    "/messaging",
    "/notifications",
    "/jobs",
    "/in/",
    "/company/",
    "/search/",
)
LOGGED_OUT_PATHS = ("/login", "/uas/login", "/signup")
LOGIN_SELECTORS = [
    (By.ID, "global-nav"),
    (By.CSS_SELECTOR, "nav.global-nav"),
    (By.CSS_SELECTOR, ".global-nav__me"),
    (By.CSS_SELECTOR, "img.global-nav__me-photo"),
    (By.CSS_SELECTOR, "aside.scaffold-layout__sidebar"),
    (By.CSS_SELECTOR, ".share-box-feed-entry__wrapper"),
    (By.CSS_SELECTOR, "div.feed-identity-module"),
]


def log(msg):
    print(msg, flush=True)


def dry_run_enabled():
    """True only when diagnostics were requested. Outreach clicks stay disabled."""
    if "--dry-run" in sys.argv:
        return True
    return os.environ.get("LINKEDIN_BOT_DRY_RUN", "").strip().lower() in {"1", "true", "yes"}


def step_debug(phase, message, **fields):
    log(step_line(phase, message, **fields))


WORKFLOW_FIELDS = (
    "profile_opened",
    "qualification_result",
    "relationship_evidence",
    "profile_action_found",
    "action_scope",
    "compose_open_result",
    "recipient_verified",
    "draft_verified",
    "confirmation_result",
    "final_outcome",
)
WORKFLOW_STATE = {}


def reset_workflow(url):
    WORKFLOW_STATE.clear()
    WORKFLOW_STATE.update({field: "" for field in WORKFLOW_FIELDS})
    WORKFLOW_STATE["profile_opened"] = "yes"
    WORKFLOW_STATE["url"] = url or ""


def note_workflow(**fields):
    for key, value in fields.items():
        if key in WORKFLOW_FIELDS:
            WORKFLOW_STATE[key] = "" if value is None else str(value)


def profile_outcome(url, outcome, reason):
    if WORKFLOW_STATE.get("profile_opened"):
        WORKFLOW_STATE["final_outcome"] = outcome
        step_debug(
            "workflow",
            "profile",
            url=url or "",
            **{field: WORKFLOW_STATE.get(field, "") for field in WORKFLOW_FIELDS},
        )
    step_debug("profile", "final outcome", url=url or "", outcome=outcome, reason=reason)


def log_exception(phase, url=""):
    exc_type, exc, tb = sys.exc_info()
    frames = traceback.extract_tb(tb) if tb else []
    last = frames[-1] if frames else None
    step_debug(
        phase,
        "exception",
        url=url or "",
        exc_type=getattr(exc_type, "__name__", "Exception"),
        function=getattr(last, "name", ""),
        line=getattr(last, "lineno", ""),
        error=exc,
    )
    log(traceback.format_exc().rstrip())


def _sheet_log(name, url, phase, event, detail):
    try:
        import sheet_sync

        sheet_sync.log_to_sheet(name, url, phase, event, detail)
    except Exception as exc:
        log(f"[sheet] log fallback: {exc}")


def _sheet_sent(url, name, stage, reason=""):
    """Network List only after a real send. Filter rejects must not call this."""
    try:
        import sheet_sync

        lead = crm_get_lead(url) or {}
        try:
            tags = json.loads(lead.get("tags") or "[]")
        except (TypeError, json.JSONDecodeError):
            tags = []
        sheet_sync.record_sent_message(
            name,
            url,
            stage,
            headline=lead.get("headline") or "",
            tags=tags,
            reason=reason,
        )
    except Exception as exc:
        log(f"[sheet] network sync fallback: {exc}")


def debug_port_open():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(1)
        return sock.connect_ex((DEBUG_HOST, DEBUG_PORT)) == 0


def chrome_binary():
    for name in ("google-chrome", "google-chrome-stable", "chromium-browser", "chromium"):
        path = shutil.which(name)
        if path:
            return path
    print("Google Chrome nahi mila. Pehle Chrome install karo.")
    sys.exit(1)


def start_debug_chrome():
    CHROME_PROFILE.mkdir(parents=True, exist_ok=True)
    command = [
        chrome_binary(),
        f"--remote-debugging-port={DEBUG_PORT}",
        f"--user-data-dir={CHROME_PROFILE}",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-blink-features=AutomationControlled",
        "https://www.linkedin.com/feed/",
    ]
    subprocess.Popen(
        command,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    for _ in range(40):
        if debug_port_open():
            return True
        time.sleep(0.5)
    return False


def connect_to_chrome():
    if not debug_port_open():
        print("Chrome debug session nahi mili. Bot alag Chrome window start kar raha hai...")
        if not start_debug_chrome():
            print("Chrome start nahi ho paya on 127.0.0.1:9222")
            sys.exit(1)
        print("Chrome start ho gaya. Pehli baar usi window me LinkedIn login karo.")

    chrome_options = Options()
    chrome_options.add_experimental_option("debuggerAddress", DEBUG_ADDRESS)
    try:
        driver = webdriver.Chrome(options=chrome_options)
        driver.set_page_load_timeout(25)
        return driver
    except WebDriverException as exc:
        print("Chrome se connect nahi ho paya.")
        print(f"Error: {exc}")
        sys.exit(1)


def switch_to_open_window(driver):
    try:
        handles = driver.window_handles
    except WebDriverException:
        return False
    if not handles:
        return False
    try:
        if driver.current_window_handle in handles:
            return True
    except WebDriverException:
        pass
    try:
        driver.switch_to.window(handles[-1])
        return True
    except WebDriverException:
        return False


def current_url_safe(driver):
    try:
        return (driver.current_url or "").lower()
    except (NoSuchWindowException, InvalidSessionIdException, WebDriverException):
        if not switch_to_open_window(driver):
            return ""
        try:
            return (driver.current_url or "").lower()
        except WebDriverException:
            return ""


def is_logged_in(driver):
    url = current_url_safe(driver)
    if any(part in url for part in LOGGED_OUT_PATHS):
        return False
    if "linkedin.com" in url and any(part in url for part in LOGGED_IN_PATHS):
        return True
    for by, value in LOGIN_SELECTORS:
        try:
            if driver.find_elements(by, value):
                return True
        except WebDriverException:
            continue
    return False


def focus_linkedin_session(driver):
    linkedin_handle = None
    try:
        handles = list(driver.window_handles)
    except WebDriverException:
        return False

    for handle in handles:
        try:
            driver.switch_to.window(handle)
            url = current_url_safe(driver)
        except WebDriverException:
            continue
        if "linkedin.com" not in url:
            continue
        linkedin_handle = handle
        if is_logged_in(driver):
            return True

    if linkedin_handle:
        try:
            driver.switch_to.window(linkedin_handle)
        except WebDriverException:
            return False
    return False


def wait_for_linkedin_login(driver):
    print("LinkedIn login check kar rahe hain...")
    print("Login usi Chrome window me karo jo bot ne khola hai, dusre Chrome me nahi.")
    deadline = time.time() + 180
    opened_feed = False

    while time.time() < deadline:
        try:
            if not switch_to_open_window(driver):
                print("Chrome window band ho gayi. Bot wait kar raha hai...")
                time.sleep(2)
                continue

            if focus_linkedin_session(driver):
                print(f"LinkedIn login mil gaya: {current_url_safe(driver)}")
                return

            url = current_url_safe(driver)
            if not opened_feed:
                driver.get("https://www.linkedin.com/feed/")
                opened_feed = True
                time.sleep(3)
                continue

            print(f"Current tab: {url or 'unknown'}")
            print("Usi debug Chrome me LinkedIn login karo. Bot wait kar raha hai...")
            time.sleep(3)
        except (NoSuchWindowException, InvalidSessionIdException, WebDriverException):
            print("Chrome tab change/close ho gaya, dusri open window dhoondh rahe hain...")
            opened_feed = False
            time.sleep(2)

    print("LinkedIn login timeout. Bot wale Chrome me login karke F5 dubara dabao.")
    sys.exit(1)


def safe_get(driver, url):
    """Navigate with a bounded page-load wait; never loop indefinitely."""
    if not switch_to_open_window(driver):
        raise NoSuchWindowException("No Chrome window is open")
    try:
        driver.get(url)
    except TimeoutException:
        # The document may be usable even when third-party resources keep loading.
        try:
            driver.execute_script("window.stop();")
        except WebDriverException:
            raise
        log(f"[recovery] Page-load timeout; stopped remaining loads: {url}")
    deadline = time.time() + 10
    while time.time() < deadline:
        try:
            state = driver.execute_script("return document.readyState")
            if state in ("interactive", "complete"):
                return True
        except WebDriverException:
            break
        time.sleep(0.25)
    log(f"[recovery] Page ready state not confirmed within 10s: {url}")
    return False


def wait_for_displayed_any(driver, selectors, timeout=12, enabled=False):
    """Re-query selectors while waiting; stale elements are never reused."""
    deadline = time.time() + max(0, timeout)
    last_error = ""
    while time.time() < deadline:
        try:
            element = find_displayed(driver, selectors, enabled=enabled)
            if element is not None:
                return element
        except WebDriverException as exc:
            last_error = str(exc)
        time.sleep(0.35)
    if last_error:
        log(f"[recovery] Selector wait ended after transient UI errors: {last_error[:180]}")
    return None


def wait_for_people_search_surface(driver, timeout=15):
    """Wait for a People results surface or an explicit empty-results state."""
    deadline = time.time() + timeout
    empty_phrases = ("no results found", "no people found", "try different keywords")
    while time.time() < deadline:
        try:
            state = driver.execute_script("""
              const body = ((document.body && document.body.innerText) || '').toLowerCase();
              const cards = document.querySelectorAll(
                'li.reusable-search__result-container, div.entity-result, li.entity-result, '
                + 'div.reusable-search__result-container, [data-chameleon-result-urn], '
                + '.search-results-container .entity-result'
              ).length;
              return {cards, body};
            """) or {}
            if int(state.get("cards") or 0) > 0:
                return "results"
            body = state.get("body") or ""
            if any(phrase in body for phrase in empty_phrases):
                return "empty"
        except WebDriverException as exc:
            log(f"[recovery] Search surface probe failed: {str(exc)[:160]}")
            return "unavailable"
        time.sleep(0.5)
    return "timeout"


def normalize_profile_url(href):
    if not href:
        return ""
    href = href.split("?")[0].split("#")[0].strip()
    if href.startswith("/"):
        href = "https://www.linkedin.com" + href
    if "/in/" not in href:
        return ""
    parts = href.split("/in/")
    if len(parts) < 2:
        return ""
    slug = parts[1].strip("/").split("/")[0]
    if not slug or slug.lower() in {"edit", "detail"}:
        return ""
    return f"https://www.linkedin.com/in/{slug}/"


def classify_search_link_zone(container_blob):
    """Classify a search-page /in/ link. Only people_result cards are queueable."""
    text = (container_blob or "").lower()
    if any(
        part in text
        for part in (
            "global-nav",
            "msg-overlay",
            "msg-conversations",
            "scaffold-layout__aside",
            "aside",
            "right-rail",
            "ad-banner",
            "people-you-may",
            "pymk",
            "recommend",
            "discovery-entity",
            "browse-map",
            "more-profiles",
            "footer",
        )
    ):
        return "excluded"
    if any(
        part in text
        for part in (
            "reusable-search__result-container",
            "entity-result",
            "reusable-search__entity-result-list",
            "search-results-container",
            "data-chameleon-result",
        )
    ):
        return "people_result"
    return "unscoped"


def summarize_people_search_links(entries, normalize=None):
    """Keep visible People Search result URLs only. No network."""
    normalize = normalize or normalize_profile_url
    raw = 0
    kept = []
    seen = set()
    duplicates = 0
    rejected_malformed = 0
    excluded_zone = 0
    unscoped = 0
    hidden = 0
    for entry in entries or []:
        raw += 1
        if isinstance(entry, str):
            href, zone, displayed = entry, "unscoped", True
        else:
            href = (entry or {}).get("href") or ""
            zone = (entry or {}).get("zone") or classify_search_link_zone((entry or {}).get("container") or "")
            displayed = bool((entry or {}).get("displayed", True))
        if not displayed:
            hidden += 1
            continue
        if zone == "excluded":
            excluded_zone += 1
            continue
        if zone != "people_result":
            unscoped += 1
            continue
        clean = normalize(href)
        if not clean:
            rejected_malformed += 1
            continue
        if clean in seen:
            duplicates += 1
            continue
        seen.add(clean)
        kept.append(clean)
    empty_reason = ""
    if not kept:
        if raw == 0:
            empty_reason = "no_profile_links_on_page"
        elif hidden == raw:
            empty_reason = "only_hidden_links"
        elif excluded_zone and excluded_zone + hidden == raw:
            empty_reason = "only_excluded_zones"
        elif unscoped and unscoped + hidden + excluded_zone == raw:
            empty_reason = "no_result_card_links"
        elif rejected_malformed and rejected_malformed + duplicates + hidden + excluded_zone + unscoped == raw:
            empty_reason = "only_malformed_or_duplicate_links"
        else:
            empty_reason = "no_usable_result_urls"
    return {
        "raw": raw,
        "normalized": kept,
        "normalized_count": len(kept),
        "duplicates": duplicates,
        "rejected_malformed": rejected_malformed,
        "excluded_zone": excluded_zone,
        "unscoped": unscoped,
        "hidden": hidden,
        "empty_reason": empty_reason,
    }


def collect_profile_links_from_search(driver):
    """Collect unique profile URLs from visible People Search result cards only."""
    try:
        entries = driver.execute_script(
            """
            const excludedSel = [
              'aside', 'nav', 'footer',
              '[class*="scaffold-layout__aside"]',
              '[class*="right-rail"]',
              '[class*="ad-banner"]',
              '[class*="msg-overlay"]',
              '[class*="global-nav"]',
              '[class*="people-you-may"]',
              '[class*="pymk"]',
              '[class*="recommend"]',
              '[class*="discovery-entity"]',
              '[class*="browse-map"]',
              '[class*="more-profiles"]'
            ].join(',');
            const cardSel = [
              'li.reusable-search__result-container',
              'div.entity-result',
              'li.entity-result',
              'div.reusable-search__result-container',
              'ul.reusable-search__entity-result-list > li',
              '[data-chameleon-result-urn]',
              '.search-results-container .entity-result'
            ].join(',');
            const out = [];
            const seen = new Set();
            document.querySelectorAll('a[href*="/in/"]').forEach((a) => {
              const href = a.href || '';
              if (!href || seen.has(href)) return;
              seen.add(href);
              const rect = a.getBoundingClientRect();
              const style = window.getComputedStyle(a);
              const displayed = !!(rect.width > 0 && rect.height > 0
                && style.visibility !== 'hidden' && style.display !== 'none');
              let zone = 'unscoped';
              if (a.closest(excludedSel)) zone = 'excluded';
              else if (a.closest(cardSel)) zone = 'people_result';
              const host = a.closest(cardSel) || a.closest(excludedSel) || a.parentElement;
              const container = host
                ? ((host.tagName || '') + ' ' + (host.className || '') + ' ' + (host.id || '')).slice(0, 220)
                : '';
              out.push({href, zone, displayed, container});
            });
            return out;
            """
        ) or []
    except WebDriverException:
        entries = []
        for element in driver.find_elements(By.CSS_SELECTOR, 'a[href*="/in/"]'):
            try:
                href = element.get_attribute("href") or ""
                if not href:
                    continue
                displayed = False
                try:
                    displayed = bool(element.is_displayed())
                except WebDriverException:
                    displayed = False
                container = ""
                try:
                    container = driver.execute_script(
                        """
                        const a = arguments[0];
                        const card = a.closest(
                          'li.reusable-search__result-container, div.entity-result, li.entity-result, '
                          + 'div.reusable-search__result-container, [data-chameleon-result-urn], '
                          + '.search-results-container .entity-result'
                        );
                        const excluded = a.closest(
                          'aside, nav, footer, [class*="scaffold-layout__aside"], [class*="right-rail"], '
                          + '[class*="msg-overlay"], [class*="global-nav"], [class*="recommend"], '
                          + '[class*="people-you-may"], [class*="pymk"]'
                        );
                        const host = card || excluded || a.parentElement;
                        return host
                          ? ((host.tagName || '') + ' ' + (host.className || '')).slice(0, 220)
                          : '';
                        """,
                        element,
                    ) or ""
                except WebDriverException:
                    container = ""
                zone = classify_search_link_zone(container)
                if zone == "unscoped":
                    # Fallback path cannot prove a result card; do not keep the link.
                    zone = "unscoped"
                entries.append({"href": href, "zone": zone, "displayed": displayed, "container": container})
            except WebDriverException:
                continue

    summary = summarize_people_search_links(entries, normalize_profile_url)
    step_debug(
        "search",
        "link summary",
        raw=summary["raw"],
        normalized=summary["normalized_count"],
        duplicates=summary["duplicates"],
        rejected_malformed=summary["rejected_malformed"],
        excluded_zone=summary["excluded_zone"],
        unscoped=summary["unscoped"],
        hidden=summary["hidden"],
        empty_reason=summary["empty_reason"] or "none",
    )
    if summary["normalized_count"] == 0:
        log(
            "[search] No usable People Search result URLs: "
            f"reason={summary['empty_reason'] or 'unknown'} "
            f"raw={summary['raw']} excluded={summary['excluded_zone']} "
            f"unscoped={summary['unscoped']} hidden={summary['hidden']} "
            f"malformed={summary['rejected_malformed']} duplicates={summary['duplicates']}"
        )
    return summary["normalized"]


def linkedin_restriction_reason(driver):
    """Return a hard-stop reason for account, search, or invitation restrictions."""
    try:
        text = driver.execute_script(
            "return ((document.body && (document.body.innerText || document.body.textContent)) || '').toLowerCase();"
        ) or ""
    except WebDriverException as exc:
        log(f"[safety] Could not inspect LinkedIn restriction state: {exc}")
        return "LinkedIn page state could not be verified"

    needles = (
        "commercial use limit",
        "commercial limit",
        "you've reached the commercial",
        "search limit",
        "weekly invitation limit",
        "you've reached the weekly",
        "invitation limit",
        "temporarily restricted",
        "account restricted",
        "your account is restricted",
        "account restriction",
        "unusual activity",
        "automated activity",
        "automated behavior",
        "account warning",
        "warning on your account",
        "your account may be restricted",
        "temporarily limited",
        "security verification",
        "verify your identity",
        "temporarily blocked",
    )
    return next((needle for needle in needles if needle in text), "")


def linkedin_search_blocked(driver):
    try:
        text = driver.execute_script(
            "return ((document.body && (document.body.innerText || document.body.textContent)) || '').toLowerCase();"
        ) or ""
    except WebDriverException:
        text = ""
    needles = ("commercial use", "commercial limit", "search limit", "weekly limit")
    return any(n in text for n in needles)

def search_linkedin_profiles(driver, queries=None, max_pages=MAX_SEARCH_PAGES, max_per_query=MAX_PROFILES_PER_QUERY):
    global STOP_RUN
    queries = queries or rotating_search_queries()
    all_urls = []
    seen = set()

    for query in queries:
        if STOP_RUN:
            break
        log(f"[search] LinkedIn pe search: {query}")
        query_added = 0
        for page in range(1, max_pages + 1):
            if query_added >= max_per_query:
                break

            params = urllib.parse.urlencode(
                {
                    "keywords": query,
                    "origin": "GLOBAL_SEARCH_HEADER",
                    "page": str(page),
                }
            )
            search_url = f"https://www.linkedin.com/search/results/people/?{params}"
            safe_get(driver, search_url)
            step_debug("search", "opened results page", url=search_url, page=page, query=query)
            surface = wait_for_people_search_surface(driver, timeout=15)
            step_debug("search", "surface ready", query=query, page=page, surface=surface)
            if surface == "timeout":
                record_ui_failure("", stage="search", details=f"People search surface did not load: {query}, page {page}")
                log("[recovery] Search UI did not become ready; stopping this query safely.")
                break
            if surface == "unavailable":
                record_ui_failure("", stage="search", details=f"People search surface could not be inspected: {query}, page {page}")
                break

            reason = linkedin_restriction_reason(driver)
            if reason or linkedin_search_blocked(driver):
                reason = reason or "LinkedIn search limit detected"
                log(f"[safety] Restriction/search limit — hard stop, no fallback: {reason}")
                STOP_RUN = True
                break

            for _ in range(3):
                try:
                    driver.execute_script("window.scrollBy(0, 900);")
                except WebDriverException:
                    break
                human_pause(0.8, 1.4)

            page_urls = collect_profile_links_from_search(driver)
            added = 0
            duplicate = 0
            already_logged = 0
            for url in page_urls:
                if url in seen:
                    duplicate += 1
                    continue
                if already_sent_url(url):
                    already_logged += 1
                    continue
                seen.add(url)
                all_urls.append(url)
                added += 1
                query_added += 1
                if query_added >= max_per_query:
                    break

            page_empty_reason = ""
            if not page_urls:
                page_empty_reason = "collector_returned_zero"
            elif added == 0 and already_logged and not duplicate:
                page_empty_reason = "all_already_logged"
            elif added == 0 and duplicate and not already_logged:
                page_empty_reason = "all_duplicates_in_run"
            elif added == 0:
                page_empty_reason = "no_new_urls_after_filters"
            step_debug(
                "search",
                "page accepted",
                query=query,
                page=page,
                added=added,
                duplicate=duplicate,
                already_logged=already_logged,
                query_total=query_added,
                overall=len(all_urls),
                empty_reason=page_empty_reason or "none",
            )
            if added == 0:
                log(
                    f"[search] Stopping pages for query after empty page: "
                    f"reason={page_empty_reason or 'unknown'} page={page}"
                )
                break

    log(f"[search] Total unique profiles ready: {len(all_urls)}")
    return all_urls


def _month_index(token):
    key = (token or "")[:3].lower()
    months = {
        "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
        "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
    }
    return months.get(key)


_ACCEPTANCE_PATTERN = re.compile(r"\baccepted\b|\baccept(?:ed)? your\b", re.I)


def has_acceptance_wording(text):
    """Explicit acceptance language. A timestamp by itself is not acceptance."""
    return bool(_ACCEPTANCE_PATTERN.search(text or ""))


def recent_timestamp_status(text, days=RECENT_ACCEPT_DAYS, now=None):
    """Return in_window, outside_window, or missing. This does not imply acceptance."""
    try:
        days = max(0, int(days))
    except (TypeError, ValueError):
        return "missing"
    raw = re.sub(r"\s+", " ", (text or "")).strip().lower()
    if not raw:
        return "missing"
    now = now or datetime.now()
    if re.search(
        r"\b(today|yesterday|just now|\d+\s*(?:minute|minutes|min|mins|hour|hours|hr|hrs)\s+ago)\b",
        raw,
    ):
        return "in_window"
    match = re.search(r"\b(\d+)\s*(day|days|d|week|weeks|w)\s+ago\b", raw)
    compact = None if match else re.search(r"\b(\d{1,2})\s*([dw])\b", raw)
    found = match or compact
    if found is not None:
        value = int(found.group(1))
        unit = found.group(2)
        age = value * 7 if unit.startswith("w") else value
        return "in_window" if age <= days else "outside_window"
    if re.search(r"\ba week ago\b", raw):
        return "in_window" if days >= 7 else "outside_window"
    saw_date = False
    for found in re.finditer(
        r"\b(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|"
        r"jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|"
        r"dec(?:ember)?)\s+(\d{1,2})(?:,?\s*(\d{4}))?\b",
        raw,
    ):
        month = _month_index(found.group(1))
        if not month:
            continue
        day = int(found.group(2))
        year = int(found.group(3) or now.year)
        try:
            when = datetime(year, month, day)
        except ValueError:
            continue
        if found.group(3) is None and when - now > timedelta(days=2):
            when = datetime(year - 1, month, day)
        saw_date = True
        age = now - when
        if timedelta(days=0) <= age <= timedelta(days=days):
            return "in_window"
    return "outside_window" if saw_date else "missing"


def text_looks_recent_accept(text, days=RECENT_ACCEPT_DAYS, now=None):
    """True only when acceptance wording and an in-window timestamp are both present."""
    if not has_acceptance_wording(text):
        return False
    return recent_timestamp_status(text, days, now) == "in_window"


def classify_recent_accept_card(text, days=RECENT_ACCEPT_DAYS, now=None):
    """Count a card without keeping its body. Timestamp alone is rejected."""
    if not has_acceptance_wording(text):
        return "rejected_no_acceptance"
    status = recent_timestamp_status(text, days, now)
    if status == "missing":
        return "rejected_no_timestamp"
    if status == "outside_window":
        return "rejected_outside_window"
    return "accepted"


def _cards_from_page(driver):
    try:
        return driver.execute_script(
            """
            const items = [];
            const seen = new Set();
            const links = Array.from(document.querySelectorAll('a[href*="/in/"]'));
            for (const a of links) {
              const href = a.href || '';
              if (!href.includes('/in/')) continue;
              const key = href.split('?')[0];
              if (seen.has(key)) continue;
              seen.add(key);
              const card = a.closest('li, article, [class*="connection"], [class*="notification"], [class*="nt-card"]') || a.parentElement;
              let text = '';
              if (card) text = (card.innerText || card.textContent || '');
              text = text.replace(/\\s+/g, ' ').trim().slice(0, 280);
              items.push({href, text});
            }
            return items.slice(0, 120);
            """
        ) or []
    except WebDriverException:
        return []


def collect_recent_accepted_connections(driver, days=RECENT_ACCEPT_DAYS):
    global STOP_RUN
    """1st priority: connections jo last `days` me accept hue."""
    log(f"[priority] Last {days} days me accept hue connections dhoondh rahe hain...")
    sources = [
        "https://www.linkedin.com/mynetwork/invite-connect/connections/",
        "https://www.linkedin.com/notifications/?filter=all",
    ]
    found = []
    seen = set()

    for source in sources:
        try:
            safe_get(driver, source)
        except WebDriverException as exc:
            log(f"[priority] Page open fail: {exc}")
            continue
        human_pause(3.5, 6.0)
        reason = linkedin_restriction_reason(driver)
        if reason:
            log(f"[safety] Restriction/warning detect — hard stop: {reason}")
            STOP_RUN = True
            return found
        for _ in range(4):
            try:
                driver.execute_script("window.scrollBy(0, 1100);")
            except WebDriverException:
                break
            human_pause(0.7, 1.3)

        fresh = 0
        examined = 0
        acceptance_found = 0
        timestamps_parsed = 0
        rejected = 0
        for card in _cards_from_page(driver):
            examined += 1
            url = normalize_profile_url(card.get("href") or "")
            blob = card.get("text") or ""
            if has_acceptance_wording(blob):
                acceptance_found += 1
            if recent_timestamp_status(blob, days) != "missing":
                timestamps_parsed += 1
            if not url or url in seen:
                rejected += 1
                continue
            verdict = classify_recent_accept_card(blob, days)
            if verdict != "accepted":
                rejected += 1
                continue
            seen.add(url)
            found.append(url)
            fresh += 1
        log(
            "[priority] "
            f"path={source.split('linkedin.com')[-1]} "
            f"cards={examined} acceptance={acceptance_found} "
            f"timestamps={timestamps_parsed} rejected={rejected} kept={fresh}"
        )

    log(f"[priority] Last week accepts ready: {len(found)}")
    return found


PROFILE_SECTION_JS = """
const names = ["about", "experience", "education", "projects", "skills", "publications", "volunteering"];
const found = {};
let sawAnchor = false;
for (const name of names) {
  const anchor = document.getElementById(name);
  if (!anchor) continue;
  sawAnchor = true;
  const card = anchor.closest("section") || anchor.parentElement;
  const text = (card && (card.innerText || card.textContent)) || "";
  found[name] = String(text).slice(0, 12000);
}
return {sawAnchor: sawAnchor, found: found};
"""


def read_profile_section_cards(driver):
    """Read named profile cards. This does not click or type."""
    try:
        payload = driver.execute_script(PROFILE_SECTION_JS)
    except WebDriverException:
        return None
    if not isinstance(payload, dict) or not payload.get("sawAnchor"):
        return None
    found = payload.get("found")
    if not isinstance(found, dict):
        return None
    return {str(name): str(text or "") for name, text in found.items()}


def main_text_is_too_thin(scraped_data):
    """True when the page text looks unloaded, not when a short Experience section is present."""
    return classify_experience_capture(scraped_data) == "short_text"


def scrape_profile_data(driver):
    log("[Filter] Profile data extract kar rahe hain (Local)...")
    human_pause(2.0, 4.0)

    headline = ""
    try:
        headline = driver.find_element(By.CSS_SELECTOR, "div.text-body-medium.break-words").text
    except WebDriverException:
        pass

    try:
        driver.execute_script("window.scrollBy(0, 500);")
    except WebDriverException:
        pass
    human_pause(1.0, 2.0)

    page_text = ""
    try:
        page_text = driver.find_element(By.TAG_NAME, "main").text
    except WebDriverException:
        try:
            page_text = driver.find_element(By.TAG_NAME, "body").text
        except WebDriverException:
            pass

    captured = {"headline": headline, "full_text": (page_text or "").lower()}
    cards = read_profile_section_cards(driver)
    if cards is not None:
        captured["sections"] = cards
        captured["section_read"] = "structured"
    return captured


def extract_company_from_headline(headline):
    if not headline:
        return ""
    parts = re.split(r" at | @ | \| | - ", headline, flags=re.IGNORECASE)
    if len(parts) > 1:
        company_part = parts[1].strip().split("\n")[0].strip()
        return company_part
    return ""


def _contains_keyword(text, keyword):
    """Case-insensitive whole-word/phrase match with punctuation tolerance."""
    text = (text or "").lower()
    keyword = (keyword or "").strip().lower()
    if not text or not keyword:
        return False
    escaped = re.escape(keyword)
    if " " in keyword:
        return bool(re.search(r"(?<!\w)" + escaped + r"(?!\w)", text))
    return bool(re.search(r"(?<!\w)" + escaped + r"(?!\w)", text))


def profile_segment_tags(profile_text):
    tag_rules = (
        ("NIT/IIT/BITS alumni", ("nit", "national institute of technology", "iit", "indian institute of technology", "bits")),
        ("Software Engineer", ("software engineer", "software developer", "sde", "developer")),
        ("Backend", ("backend", "back-end")),
        ("Fullstack", ("fullstack", "full stack", "full-stack")),
        ("AI/ML", ("artificial intelligence", "machine learning", "deep learning", "ai/ml", "ml engineer")),
        ("Data", ("data engineer", "data scientist", "data analyst", "analytics")),
        ("DevOps", ("devops", "site reliability", "sre", "platform engineer")),
        ("Product", ("product manager", "product management", "pm")),
        ("Operations", ("operations", "program manager", "strategy")),
        ("Founder", ("founder", "co-founder", "cofounder")),
        ("Startup", ("startup", "start-up")),
        ("Tech Lead", ("tech lead", "technical lead", "engineering lead")),
    )
    normalized_text = re.sub(r"\s+", " ", (profile_text or "").lower())
    text = f" {normalized_text} "
    return sorted(
        label
        for label, keywords in tag_rules
        if any(_contains_keyword(text, keyword.strip()) for keyword in keywords)
    )


def score_profile_tags(tags):
    tag_set = set(tags)
    specialist_tags = {"Backend", "Fullstack", "AI/ML", "Data", "DevOps"}
    score = 40 if tag_set.intersection(SEGMENT_ROLE_TAGS | specialist_tags) else 0
    if "NIT/IIT/BITS alumni" in tag_set:
        score += 25
    score += min(20, 10 * len(tag_set.intersection(specialist_tags)))
    if "Startup" in tag_set:
        score += 10
    score = min(score, 100)
    quality = "A+" if score >= 80 else "A" if score >= 65 else "B" if score >= QUALITY_MIN_SCORE else "C"
    return score, quality


def evaluate_profile_locally(profile_name, scraped_data):
    headline = scraped_data.get("headline", "") or ""
    text = scraped_data.get("full_text", "") or ""
    tags = profile_segment_tags(f"{headline}\n{text}")
    score, quality = score_profile_tags(tags)

    is_alumni = "NIT/IIT/BITS alumni" in tags
    first_name = first_name_of(profile_name)
    company = extract_company_from_headline(headline)

    if company and len(company) < 25:
        hook_msg = random.choice([
            f"Hey {first_name}, thanks for connecting bhai. Just checking in — life kaisi chal rahi hai at {company}?",
            f"Hey {first_name}! Connect ho gaya, accha laga. Just checking in, life kaisi hai at {company} these days?",
            f"Hey {first_name}, bhai finally connect hue. Just checking in — {company} pe scene kaisa chal raha hai?",
        ])
    elif is_alumni:
        hook_msg = random.choice([
            f"Hey {first_name}, thanks for connecting! Fellow alumni dekh ke accha laga. Just checking in, how are things going lately?",
            f"Hey {first_name} bhai, connect ke liye thanks. Alumni circle me hi mil gaye. Just checking in, how are things going lately?",
        ])
    else:
        hook_msg = random.choice([
            f"Hey {first_name}, thanks for connecting! Profile dekh ke solid laga. Just checking in, how are things going lately?",
            f"Hey {first_name} bhai, thanks for connecting. Bas ek casual check-in — how are things going lately?",
        ])

    qualification = evaluate_profile_qualification(
        profile_name,
        scraped_data,
        quality_score=score,
        quality_label=quality,
        tags=tags,
    )
    decision = qualification["decision"]
    # Mandatory rules outrank the keyword score. REVIEW_REQUIRED stays unreviewed.
    if decision == DECISION_QUALIFIED:
        status = "YES"
    elif decision == DECISION_REVIEW:
        status = "REVIEW"
    else:
        status = "NO"
    result = {
        "status": status,
        "reason": qualification["reason"],
        "tags": tags,
        "score": score,
        "quality": quality,
        "decision": decision,
        "reason_codes": qualification["reason_codes"],
        "current_employment_status": qualification["current_employment_status"],
        "education_status": qualification["education_status"],
        "qualifying_experience_months": qualification["qualifying_experience_months"],
        "role_relevance": qualification["role_relevance"],
        "missing_evidence": qualification["missing_evidence"],
        "date_evidence": qualification.get("date_evidence") or [],
        "date_diagnostic": qualification.get("date_diagnostic") or {},
        "text_outcome": qualification.get("text_outcome") or "",
        "experience_bounds": qualification.get("experience_bounds") or "",
    }
    if status == "YES":
        result["hook_message"] = hook_msg
    return result


def find_displayed(driver, xpaths, enabled=True):
    for xpath in xpaths:
        try:
            for element in driver.find_elements(By.XPATH, xpath):
                if not element.is_displayed():
                    continue
                if enabled and not element.is_enabled():
                    continue
                return element
        except WebDriverException:
            continue
    return None


def classify_message_scope(blob):
    """Top-card profile actions only. Being under main is not enough."""
    text = (blob or "").lower()
    if any(
        part in text
        for part in (
            "global-nav",
            "msg-overlay",
            "msg-conversations",
            "msg-overlay-list",
            "scaffold-layout__aside",
            "people-you-may",
            "pymk",
            "recommend",
            "discovery-entity",
            "browse-map",
            "more-profiles",
            "entity-result",
            "artdeco-modal",
            "role=dialog",
            'role="dialog"',
        )
    ):
        return "not_profile_action"
    if "pvs-profile-actions" in text or "pv-top-card" in text:
        return "profile_actions"
    if "artdeco-dropdown" in text or "role=menu" in text or 'role="menu"' in text:
        return "profile_menu"
    return "unscoped"


def _element_scope_text(driver, element):
    try:
        return driver.execute_script(
            """
            const el = arguments[0];
            const names = [];
            let node = el;
            for (let i = 0; i < 8 && node; i += 1) {
              const role = (node.getAttribute && node.getAttribute('role')) || '';
              names.push(((node.tagName || '') + ' ' + (node.className || '') + ' ' + (node.id || '') + ' role=' + role));
              node = node.parentElement;
            }
            return names.join(' | ').slice(0, 500);
            """,
            element,
        ) or ""
    except WebDriverException:
        return ""


def find_profile_message_button(driver, include_menu=False):
    """Visible Message control on the profile top-card actions. Main alone is not enough."""
    xpaths = list(MESSAGE_XPATHS)
    if include_menu:
        xpaths.extend(MENU_MESSAGE_XPATHS)
    found = []
    skipped = 0
    for xpath in xpaths:
        try:
            elements = driver.find_elements(By.XPATH, xpath)
        except Exception:
            continue
        for element in elements:
            try:
                if not element.is_displayed() or not element.is_enabled():
                    continue
            except WebDriverException:
                continue
            scope = classify_message_scope(_element_scope_text(driver, element))
            if scope == "profile_actions" or (include_menu and scope == "profile_menu"):
                found.append((element, xpath, scope))
            else:
                skipped += 1
    for preferred in ("profile_actions", "profile_menu"):
        for element, xpath, scope in found:
            if scope != preferred:
                continue
            log(f"[actions] message selector={xpath} scope={scope} evidence=profile-top-card")
            return element, {"selector": xpath, "scope": scope}
    if skipped:
        log(f"[actions] message skipped non-top-card candidates={skipped}")
    return None, None


def find_profile_connect_button(driver):
    """Visible Connect control on the profile top-card actions. Dialogs and main-only hits are skipped."""
    xpaths = [
        "//div[contains(@class,'pvs-profile-actions')]//button[.//span[normalize-space()='Connect'] or normalize-space()='Connect']",
        "//div[contains(@class,'pv-top-card')]//div[contains(@class,'pvs-profile-actions')]//button[.//span[normalize-space()='Connect'] or normalize-space()='Connect']",
        "//div[contains(@class,'pvs-profile-actions')]//button[contains(@aria-label,'Invite') and contains(@aria-label,'connect')]",
        "//section[contains(@class,'artdeco-card') and contains(@class,'pv-top-card')]//button[.//span[normalize-space()='Connect'] or normalize-space()='Connect']",
    ]
    found = []
    skipped = 0
    for xpath in xpaths:
        try:
            elements = driver.find_elements(By.XPATH, xpath)
        except Exception:
            continue
        for element in elements:
            try:
                if not element.is_displayed() or not element.is_enabled():
                    continue
            except WebDriverException:
                continue
            blob = _element_scope_text(driver, element)
            scope = classify_message_scope(blob)
            if scope != "profile_actions":
                skipped += 1
                continue
            found.append((element, xpath, scope))
    for element, xpath, scope in found:
        log(f"[actions] connect selector={xpath} scope={scope} evidence=profile-top-card")
        return element, {"selector": xpath, "scope": scope}
    if skipped:
        log(f"[actions] connect skipped non-top-card candidates={skipped}")
    return None, None


def find_css_displayed(driver, selectors):
    for selector in selectors:
        try:
            for element in driver.find_elements(By.CSS_SELECTOR, selector):
                if element.is_displayed():
                    return element
        except WebDriverException:
            continue
    return None


def wait_profile_action(driver, timeout=8):
    found = detect_profile_actions(driver, timeout)
    if found["own"]:
        return "own", None
    if found["message"]:
        return "message", found["message"]
    if found["connect"]:
        return "connect", found["connect"]
    return "unknown", None


def detect_profile_actions(driver, timeout=10):
    found = {
        "own": False,
        "message": None,
        "message_scope": "",
        "connect": None,
        "connect_scope": "",
        "pending": None,
        "more": None,
        "follow": None,
        "degree": "",
    }
    deadline = time.time() + timeout
    while time.time() < deadline:
        if find_displayed(driver, OWN_PROFILE_XPATHS, enabled=False):
            found["own"] = True
            return found
        message_button, message_info = find_profile_message_button(driver)
        connect_button, connect_info = find_profile_connect_button(driver)
        found["message"] = message_button
        found["message_scope"] = (message_info or {}).get("scope", "")
        found["connect"] = connect_button
        found["connect_scope"] = (connect_info or {}).get("scope", "")
        found["pending"] = find_displayed(
            driver,
            [xpath for xpath in PENDING_XPATHS if xpath.startswith("//main")],
            enabled=False,
        )
        found["more"] = find_displayed(driver, MORE_XPATHS)
        found["follow"] = find_displayed(driver, FOLLOW_XPATHS)
        if found["message"] or found["connect"] or found["pending"] or found["more"] or found["follow"]:
            return found
        time.sleep(0.4)
    return found


def human_pause(low, high):
    time.sleep(random.uniform(low, high))


def today_key():
    return time.strftime("%Y-%m-%d")


def crm_connect():
    connection = sqlite3.connect(CRM_DB_PATH, timeout=10)
    connection.row_factory = sqlite3.Row
    return connection


def initialize_crm():
    global CRM_READY
    if CRM_READY:
        return

    with crm_connect() as connection:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS leads (
                profile_url TEXT PRIMARY KEY,
                name TEXT NOT NULL DEFAULT '',
                headline TEXT NOT NULL DEFAULT '',
                score INTEGER,
                quality TEXT NOT NULL DEFAULT '',
                tags TEXT NOT NULL DEFAULT '[]',
                relationship TEXT NOT NULL DEFAULT 'UNKNOWN_RELATIONSHIP',
                status TEXT NOT NULL DEFAULT 'NEW_PROSPECT',
                source TEXT NOT NULL DEFAULT '',
                first_seen_at TEXT NOT NULL,
                last_seen_at TEXT NOT NULL,
                last_action TEXT NOT NULL DEFAULT '',
                last_action_at TEXT NOT NULL DEFAULT '',
                last_message_at TEXT NOT NULL DEFAULT '',
                follow_up_due_at TEXT NOT NULL DEFAULT '',
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS action_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                profile_url TEXT NOT NULL,
                occurred_at TEXT NOT NULL,
                action TEXT NOT NULL,
                stage TEXT NOT NULL DEFAULT '',
                details TEXT NOT NULL DEFAULT ''
            );
            CREATE TABLE IF NOT EXISTS crm_meta (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
            """
        )
        existing_columns = {
            row["name"] for row in connection.execute("PRAGMA table_info(leads)")
        }
        for column_name, column_type in (
            ("qualification_decision", "TEXT NOT NULL DEFAULT ''"),
            ("qualification_reason", "TEXT NOT NULL DEFAULT ''"),
        ):
            if column_name not in existing_columns:
                connection.execute(f"ALTER TABLE leads ADD COLUMN {column_name} {column_type}")
        imported = connection.execute(
            "SELECT value FROM crm_meta WHERE key = 'sent_log_imported'"
        ).fetchone()
        if not imported:
            if SENT_LOG_PATH.exists():
                for day, url, action in load_sent_log():
                    try:
                        occurred_at = datetime.strptime(day, "%Y-%m-%d").strftime(
                            "%Y-%m-%d 12:00:00"
                        )
                    except ValueError:
                        continue
                    connection.execute(
                        """
                        INSERT OR IGNORE INTO leads (
                            profile_url, relationship, status, first_seen_at,
                            last_seen_at, updated_at
                        ) VALUES (?, 'UNKNOWN_RELATIONSHIP', 'NEW_PROSPECT', ?, ?, ?)
                        """,
                        (url, occurred_at, occurred_at, occurred_at),
                    )
                    connection.execute(
                        """
                        INSERT INTO action_events (profile_url, occurred_at, action, details)
                        VALUES (?, ?, ?, 'Imported from sent_log.txt')
                        """,
                        (url, occurred_at, action),
                    )
                    connection.execute(
                        """
                        UPDATE leads SET last_action = ?, last_action_at = ?,
                            relationship = CASE
                                WHEN ? = 'connect' THEN 'CONNECTION_PENDING'
                                WHEN ? = 'message' THEN 'EXISTING_CONNECTION'
                                ELSE relationship END,
                            status = CASE
                                WHEN ? = 'connect' THEN 'CONNECTION_PENDING'
                                WHEN ? = 'message' THEN 'ACTIVE_CONVERSATION'
                                ELSE status END,
                            last_message_at = CASE WHEN ? = 'message' THEN ? ELSE last_message_at END,
                            updated_at = ?
                        WHERE profile_url = ?
                        """,
                        (
                            action,
                            occurred_at,
                            action,
                            action,
                            action,
                            action,
                            action,
                            occurred_at,
                            occurred_at,
                            url,
                        ),
                    )
            connection.execute(
                "INSERT OR REPLACE INTO crm_meta (key, value) VALUES ('sent_log_imported', '1')"
            )
    CRM_READY = True


def crm_upsert_lead(
    profile_url,
    name="",
    headline="",
    score=None,
    quality="",
    tags=None,
    relationship="",
    source="",
):
    initialize_crm()
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    tags_json = json.dumps(sorted(set(tags or [])), ensure_ascii=False)
    with crm_connect() as connection:
        connection.execute(
            """
            INSERT INTO leads (
                profile_url, name, headline, score, quality, tags, relationship,
                status, source, first_seen_at, last_seen_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(profile_url) DO UPDATE SET
                name = CASE WHEN excluded.name != '' THEN excluded.name ELSE leads.name END,
                headline = CASE WHEN excluded.headline != '' THEN excluded.headline ELSE leads.headline END,
                score = COALESCE(excluded.score, leads.score),
                quality = CASE WHEN excluded.quality != '' THEN excluded.quality ELSE leads.quality END,
                tags = CASE WHEN excluded.tags != '[]' THEN excluded.tags ELSE leads.tags END,
                relationship = CASE WHEN excluded.relationship != '' THEN excluded.relationship ELSE leads.relationship END,
                source = CASE WHEN excluded.source != '' THEN excluded.source ELSE leads.source END,
                last_seen_at = excluded.last_seen_at,
                updated_at = excluded.updated_at
            """,
            (
                profile_url,
                name or "",
                headline or "",
                score,
                quality or "",
                tags_json,
                relationship or "",
                relationship or "NEW_PROSPECT",
                source or "",
                now,
                now,
                now,
            ),
        )


def crm_get_lead(profile_url):
    initialize_crm()
    with crm_connect() as connection:
        row = connection.execute(
            "SELECT * FROM leads WHERE profile_url = ?", (profile_url,)
        ).fetchone()
    return dict(row) if row else None


def crm_apply_qualification_status(profile_url, relationship, status):
    """Record a qualification status without erasing an in-progress outreach state."""
    protected = {
        "ACTIVE_CONVERSATION",
        "FOLLOW_UP_SENT",
        "PENDING_REVIEW",
        "SKIPPED_BY_USER",
        "CONNECTION_PENDING",
    }
    lead = crm_get_lead(profile_url)
    if lead and lead.get("status") in protected:
        crm_update_relationship(profile_url, relationship, status=None)
        return
    crm_update_relationship(profile_url, relationship, status=status)


def crm_update_relationship(profile_url, relationship, status=None):
    initialize_crm()
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with crm_connect() as connection:
        connection.execute(
            """
            UPDATE leads SET relationship = ?,
                status = CASE WHEN ? != '' THEN ? ELSE status END,
                updated_at = ?
            WHERE profile_url = ?
            """,
            (relationship, status or "", status or "", now, profile_url),
        )


def crm_latest_message_stage(profile_url):
    initialize_crm()
    with crm_connect() as connection:
        row = connection.execute(
            """
            SELECT stage FROM action_events
            WHERE profile_url = ? AND action = 'message'
            ORDER BY occurred_at DESC, id DESC LIMIT 1
            """,
            (profile_url,),
        ).fetchone()
    return row["stage"] if row else ""


def crm_record_action(profile_url, action, stage="", details="", occurred_at=None):
    initialize_crm()
    now = occurred_at or datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    statuses = {
        "connect": ("CONNECTION_PENDING", "CONNECTION_PENDING"),
        "message": ("EXISTING_CONNECTION", "ACTIVE_CONVERSATION"),
        "skipped_user": ("", "SKIPPED_BY_USER"),
        "pending_review": ("", "PENDING_REVIEW"),
        "uncertain_send": ("", "PENDING_REVIEW"),
        "skipped_message": ("", "OUTREACH_SKIPPED"),
        "skipped_connection": ("", "OUTREACH_SKIPPED"),
    }
    relationship, status = statuses.get(action, ("", ""))
    if action == "message" and stage == "follow_up":
        status = "FOLLOW_UP_SENT"
    with crm_connect() as connection:
        connection.execute(
            """
            INSERT OR IGNORE INTO leads (
                profile_url, relationship, status, first_seen_at, last_seen_at, updated_at
            ) VALUES (?, 'UNKNOWN_RELATIONSHIP', 'NEW_PROSPECT', ?, ?, ?)
            """,
            (profile_url, now, now, now),
        )
        connection.execute(
            """
            INSERT INTO action_events (profile_url, occurred_at, action, stage, details)
            VALUES (?, ?, ?, ?, ?)
            """,
            (profile_url, now, action, stage or "", details or ""),
        )
        connection.execute(
            """
            UPDATE leads SET
                relationship = CASE WHEN ? != '' THEN ? ELSE relationship END,
                status = CASE WHEN ? != '' THEN ? ELSE status END,
                last_action = ?, last_action_at = ?, updated_at = ?,
                last_message_at = CASE WHEN ? = 'message' THEN ? ELSE last_message_at END,
                follow_up_due_at = CASE WHEN ? = 'message' THEN datetime(?, '+5 days') ELSE follow_up_due_at END
            WHERE profile_url = ?
            """,
            (
                relationship,
                relationship,
                status,
                status,
                action,
                now,
                now,
                action,
                now,
                action,
                now,
                profile_url,
            ),
        )


def crm_save_qualification(profile_url, evaluation):
    """Store the latest qualification without deleting lead or action history."""
    initialize_crm()
    decision = evaluation.get("decision") or ""
    reason = evaluation.get("reason") or ""
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    details = json.dumps(
        {
            "decision": decision,
            "reason_codes": evaluation.get("reason_codes") or [],
            "employment": evaluation.get("current_employment_status") or "",
            "education": evaluation.get("education_status") or "",
            "months": evaluation.get("qualifying_experience_months"),
            "role": evaluation.get("role_relevance") or "",
            "missing": evaluation.get("missing_evidence") or [],
            "date_evidence": evaluation.get("date_evidence") or [],
            "evidence": format_date_diagnostic(evaluation.get("date_diagnostic")),
            "text_outcome": evaluation.get("text_outcome") or "",
            "experience_bounds": evaluation.get("experience_bounds") or "",
        },
        ensure_ascii=False,
    )
    with crm_connect() as connection:
        connection.execute(
            """
            INSERT OR IGNORE INTO leads (
                profile_url, relationship, status, first_seen_at, last_seen_at, updated_at
            ) VALUES (?, 'UNKNOWN_RELATIONSHIP', 'NEW_PROSPECT', ?, ?, ?)
            """,
            (profile_url, now, now, now),
        )
        connection.execute(
            """
            UPDATE leads SET
                qualification_decision = ?,
                qualification_reason = ?,
                updated_at = ?
            WHERE profile_url = ?
            """,
            (decision, reason, now, profile_url),
        )
        connection.execute(
            """
            INSERT INTO action_events (profile_url, occurred_at, action, stage, details)
            VALUES (?, ?, 'profile_reviewed', ?, ?)
            """,
            (profile_url, now, decision, details),
        )


def qualification_daily_counts(day=None):
    """Latest qualification per profile for the day. Reviewed is not the same as qualified."""
    initialize_crm()
    day = day or today_key()
    with crm_connect() as connection:
        rows = connection.execute(
            """
            SELECT stage, COUNT(*) AS total FROM (
                SELECT profile_url, stage,
                       ROW_NUMBER() OVER (
                           PARTITION BY profile_url ORDER BY id DESC
                       ) AS row_number
                FROM action_events
                WHERE action = 'profile_reviewed'
                  AND substr(occurred_at, 1, 10) = ?
            ) WHERE row_number = 1
            GROUP BY stage
            """,
            (day,),
        ).fetchall()
    counts = {DECISION_QUALIFIED: 0, DECISION_REJECTED: 0, DECISION_REVIEW: 0}
    for row in rows:
        if row["stage"] in counts:
            counts[row["stage"]] = int(row["total"])
    counts["reviewed"] = sum(counts.values())
    return counts


def log_profile_qualification(profile_url, evaluation):
    months = evaluation.get("qualifying_experience_months")
    month_text = "unknown" if months is None else str(months)
    log(
        "[qualification] "
        f"profile={profile_url} "
        f"decision={evaluation.get('decision') or evaluation.get('status')} "
        f"reasons={','.join(evaluation.get('reason_codes') or []) or 'none'} "
        f"employment={evaluation.get('current_employment_status') or 'unknown'} "
        f"education={evaluation.get('education_status') or 'unknown'} "
        f"experience_months={month_text} "
        f"date_evidence={','.join(evaluation.get('date_evidence') or []) or 'none'} "
        f"bounds={evaluation.get('experience_bounds') or 'n/a'} "
        f"text_outcome={evaluation.get('text_outcome') or 'none'} "
        f"role={evaluation.get('role_relevance') or 'unknown'} "
        f"missing={','.join(evaluation.get('missing_evidence') or []) or 'none'}"
    )
    log("[qualification] evidence " + format_date_diagnostic(evaluation.get("date_diagnostic")))


def crm_daily_action_count():
    initialize_crm()
    with crm_connect() as connection:
        row = connection.execute(
            """
            SELECT COUNT(*) AS total FROM action_events
            WHERE substr(occurred_at, 1, 10) = ?
              AND action IN ('message', 'connect', 'uncertain_send')
            """,
            (today_key(),),
        ).fetchone()
    return int(row["total"])


def rotating_search_queries():
    day_index = datetime.now().date().toordinal() % len(SEARCH_SEGMENTS)
    selected = [
        SEARCH_SEGMENTS[(day_index + offset) % len(SEARCH_SEGMENTS)]
        for offset in range(3)
    ]
    log("[Phase 1] Today's rotating segments: " + ", ".join(label for label, _ in selected))
    return [segment[1] for segment in selected]


def summarize_daily_actions(action_rows):
    """Group existing action rows. This does not change the daily action cap."""
    totals = {}
    for row in action_rows or []:
        totals[row["action"]] = int(row["total"])

    def count(*names):
        return sum(totals.get(name, 0) for name in names)

    return {
        "messages_sent": count("message"),
        "connection_requests": count("connect"),
        "ui_failures": count("ui_failure"),
        "user_skips": count("skipped_message", "skipped_connection", "skipped_user"),
        "uncertain": count("uncertain_send"),
        "confirmation_holds": count("pending_review"),
    }


def record_ui_failure(url, stage="", details=""):
    """Store a UI failure in CRM only. It is outside the daily cap and sent log."""
    crm_record_action(url, "ui_failure", stage=stage, details=details)


def print_daily_report():
    initialize_crm()
    with crm_connect() as connection:
        rows = connection.execute(
            """
            SELECT action, COUNT(*) AS total FROM action_events
            WHERE substr(occurred_at, 1, 10) = ?
            GROUP BY action ORDER BY action
            """,
            (today_key(),),
        ).fetchall()
        statuses = connection.execute(
            "SELECT status, COUNT(*) AS total FROM leads GROUP BY status ORDER BY status"
        ).fetchall()
        relationships = connection.execute(
            """
            SELECT relationship, COUNT(*) AS total FROM leads
            GROUP BY relationship ORDER BY relationship
            """
        ).fetchall()
        quality = connection.execute(
            """
            SELECT quality, COUNT(*) AS total FROM leads
            WHERE quality != '' GROUP BY quality ORDER BY quality
            """
        ).fetchall()

    print("\n========== DAILY LINKEDIN CRM REPORT ==========", flush=True)
    print(f"Date: {today_key()} | outbound actions: {crm_daily_action_count()}/{DAILY_ACTION_LIMIT}", flush=True)
    print("Actions: " + (", ".join(f"{row['action']}={row['total']}" for row in rows) or "none"), flush=True)
    grouped = summarize_daily_actions(rows)
    print(
        "Outcomes: "
        f"messages_sent={grouped['messages_sent']} | "
        f"connection_requests={grouped['connection_requests']} | "
        f"ui_failures={grouped['ui_failures']} | "
        f"user_skips={grouped['user_skips']} | "
        f"uncertain={grouped['uncertain']} | "
        f"confirmation_holds={grouped['confirmation_holds']}",
        flush=True,
    )
    print("Quality: " + (", ".join(f"{row['quality']}={row['total']}" for row in quality) or "none"), flush=True)
    print("Relationships: " + (", ".join(f"{row['relationship']}={row['total']}" for row in relationships) or "none"), flush=True)
    print("Lead statuses: " + (", ".join(f"{row['status']}={row['total']}" for row in statuses) or "none"), flush=True)
    reviewed = qualification_daily_counts()
    print(
        "Qualification today: "
        f"reviewed={reviewed['reviewed']} | "
        f"QUALIFIED={reviewed[DECISION_QUALIFIED]} | "
        f"REJECTED={reviewed[DECISION_REJECTED]} | "
        f"REVIEW_REQUIRED={reviewed[DECISION_REVIEW]}",
        flush=True,
    )
    print("Qualified profiles are counted separately from profiles reviewed.", flush=True)
    print("===============================================\n", flush=True)


def load_sent_log():
    if not SENT_LOG_PATH.exists():
        return []
    rows = []
    for line in SENT_LOG_PATH.read_text(encoding="utf-8").splitlines():
        parts = line.strip().split("\t")
        if len(parts) >= 2:
            action = parts[2] if len(parts) >= 3 else "message"
            rows.append((parts[0], parts[1], action))
    return rows


def already_sent_url(url):
    # pending_review / skipped_* still count as "seen" for queue dedupe of aggressive re-send,
    # but message path can re-open for replies. Keep same behavior: any log entry = already touched.
    return any(saved_url == url for _day, saved_url, *_rest in load_sent_log())


def sent_today_count():
    return crm_daily_action_count()


def mark_sent(url, action="message", stage="", details=""):
    initialize_crm()
    crm_record_action(url, action, stage=stage, details=details)
    with SENT_LOG_PATH.open("a", encoding="utf-8") as handle:
        handle.write(f"{today_key()}\t{url}\t{action}\n")


def last_message_log_date(url):
    """Most recent YYYY-MM-DD we logged outreach (not connect/skip) for this URL."""
    latest = None
    for day, saved_url, *rest in load_sent_log():
        if saved_url != url:
            continue
        action = rest[0] if rest else "message"
        if action != "message":
            continue
        try:
            parsed = datetime.strptime(day, "%Y-%m-%d")
        except ValueError:
            continue
        if latest is None or parsed > latest:
            latest = parsed
    return latest


def days_since_our_last_message(url, history_text=""):
    if CRM_READY:
        lead = crm_get_lead(url)
        logged_at = (lead or {}).get("last_message_at", "")
        if logged_at:
            try:
                parsed = datetime.strptime(logged_at, "%Y-%m-%d %H:%M:%S")
            except ValueError:
                parsed = None
            if parsed is not None:
                return (datetime.now().date() - parsed.date()).days

    logged = last_message_log_date(url)
    if logged is not None:
        return (datetime.now().date() - logged.date()).days
    text = (history_text or "").lower()
    m = re.search(r"(\d+)\s*(d|day|days|w|week|weeks)\b", text)
    if m:
        n = int(m.group(1))
        unit = m.group(2)
        if unit.startswith("w"):
            return n * 7
        return n
    if re.search(r"\ba week ago\b|\b1w\b", text):
        return 7
    return 0


def already_pitched(text):
    lowered = (text or "").lower()
    return any(marker in lowered for marker in PITCH_MARKERS)


def already_replied(text):
    lowered = (text or "").lower()
    return any(marker in lowered for marker in REPLY_MARKERS)


def first_name_of(profile_name):
    return profile_name.split()[0] if profile_name else "bhai"


def history_has_marker(text, markers):
    lowered = (text or "").lower()
    return any(m in lowered for m in markers)


def detect_conversation_stage(history_text, messages=None):
    """Return the highest funnel stage that we can confidently attribute to our own messages."""
    order = (
        "soft_exit",
        "call_invite",
        "motivation",
        "side_gig",
        "follow_up",
        "clarification",
        "opening",
    )

    messages = messages or []
    self_text = "\n".join(
        (m.get("text") or "")
        for m in messages
        if m.get("from_self") is True
    ).strip()

    # Prefer direction-aware history. Fall back to all visible history only when
    # direction metadata is unavailable; this is intentionally conservative.
    source = self_text or (history_text or "")
    for stage in order:
        if history_has_marker(source, STAGE_MARKERS[stage]):
            return stage
    return "none"


def classify_prospect_reply(their_text):
    """Classify a prospect reply conservatively; avoid substring false positives."""
    text = re.sub(r"\s+", " ", (their_text or "").strip().lower())
    if not text:
        return "empty"

    soft_no_phrases = (
        "not right now",
        "not interested",
        "no thanks",
        "no thank",
        "can't take",
        "cannot take",
        "not looking",
        "focusing on learning",
        "focus on learning",
        "just learning",
        "still learning",
        "maybe later",
        "some other time",
        "nahi interested",
        "don't have bandwidth",
        "dont have bandwidth",
        "no bandwidth",
        "too busy for",
        "swamped right now",
        "pass for now",
    )
    if any(k in text for k in soft_no_phrases):
        return "soft_no"

    if re.search(r"\bfresher\b", text) and any(
        k in text for k in ("learning", "focus", "study", "studying", "college")
    ):
        return "soft_no"

    # Standalone negative answers only.
    if re.fullmatch(r"(no|nahi|nope|not really)[,.!\s]*", text):
        return "soft_no"

    strong = (
        "build something",
        "build my own",
        "own a",
        "venture",
        "founder",
        "meaningful",
        "long term",
        "long-term",
        "entrepreneur",
        "startup",
        "own something",
        "create something",
        "vision",
        "scale something",
    )
    if any(k in text for k in strong):
        return "strong_motivation"

    # Use word/phrase boundaries so "surely" does not become "sure",
    # "yesterday" does not become "yes", etc.
    yes_patterns = (
        r"\byes\b",
        r"\byeah\b",
        r"\byep\b",
        r"\byup\b",
        r"\bhaan\b",
        r"\bhaaji\b",
        r"\bsure\b",
        r"\babsolutely\b",
        r"\binterested\b",
        r"\bopen to\b",
        r"\bwhy not\b",
        r"\bbilkul\b",
        r"\bdown for\b",
        r"\bcount me\b",
        r"\bwould love\b",
        r"\bsounds good\b",
        r"\bi'?m in\b",
        r"\bof course\b",
        r"\bdefinitely\b",
    )
    if any(re.search(pattern, text) for pattern in yes_patterns):
        return "yes_explore"

    return "job_life"
def extract_ack_from_reply(their_text):
    """Pull a short human ack cue from their last message (role/stack/life)."""
    text = re.sub(r"\s+", " ", (their_text or "").strip())
    if not text:
        return ""

    lowered = text.lower()
    found = [k.strip() for k in TECH_ACK_KEYWORDS if k in lowered]
    if found:
        # keep unique, max 2
        uniq = []
        for item in found:
            if item not in uniq:
                uniq.append(item)
        return ", ".join(uniq[:2])

    # Short quote of their vibe (first ~8 words)
    words = text.split()
    if len(words) <= 10:
        return text[:80]
    return " ".join(words[:8]) + "..."


def craft_soft_exit(name):
    return random.choice([
        (
            f"Completely understandable, bhai! Focus on your current learning/role, "
            f"that's the smartest move right now. Let's stay connected and catch up down the line. All the best!"
        ),
        (
            f"Bilkul samajh aa raha hai, {name}. Completely understandable, bhai — focus on your current "
            f"scene, baad me catch up down the line. All the best!"
        ),
    ])


def craft_side_gig_ask(name, their_text):
    ack = extract_ack_from_reply(their_text)
    techish = ack and len(ack) < 60 and any(k in ack.lower() for k in [x.strip() for x in TECH_ACK_KEYWORDS])
    if techish:
        lead = random.choice([
            f"Oh nice, {ack} pe kaam — ekdum solid scene hai.",
            f"Accha, {ack} side pe ho. Solid, bhai.",
            f"Haan {ack} wala scene samajh aa gaya — mast hai.",
        ])
    elif ack:
        lead = random.choice([
            f"Got it — {ack} Sounds solid, bhai.",
            f"Haan samajh gaya, {ack}",
        ])
    else:
        lead = random.choice([
            "Nice, thanks for sharing — scene solid lag raha hai.",
            "Accha laga sun ke, bhai. Scene theek-thaak chal raha lagta hai.",
        ])

    venture = random.choice([
        "Main khud ek e-commerce infra venture build kar raha hoon — scalable systems + AI pe kaafi depend karte hain.",
        "Scene ye hai, main ek e-commerce infra venture bana raha hoon. Scalable systems aur AI pe hi poora stack tikha hai.",
    ])
    ask = random.choice([
        "Just out of curiosity—alongside your current work, are you open to exploring any side gigs or entrepreneurial projects?",
        "Bas curiosity se pooch raha hoon—alongside your current work, are you open to exploring any side gigs or entrepreneurial projects?",
    ])
    return f"{lead}\n\n{venture}\n\n{ask}"


def craft_motivation_ask(name, their_text):
    lead = random.choice([
        f"Love that builder mindset, {name} — aajkal rare milta hai.",
        f"Ye wali energy solid hai, {name}. Builder mindset clear dikhta hai.",
    ])
    ask = (
        "Quick one though — are you looking for just some extra income, or do you "
        "eventually have a vision to build/own a solid venture down the line?"
    )
    return f"{lead}\n\n{ask}"


def craft_call_invite(name, their_text):
    lead = random.choice([
        f"This is exactly the mindset I'm looking for, {name}. Wavelength match lag raha hai.",
        f"Haan {name}, yehi mindset chahiye tha. Honestly wavelengths match ho rahe hain.",
    ])
    ask = (
        "Since our wavelengths match, let's exchange notes properly. Are you open to a "
        "quick 10-15 min intro chat sometime this week? No pressure."
    )
    return f"{lead}\n\n{ask}"


def craft_clarification(name):
    return (
        f"Assume you're busy! Did my previous text make sense, {name}? "
        "No stress — just checking."
    )


def craft_follow_up(name):
    return random.choice([
        f"Hey {name}, just bumping this gently — jab time mile, would love your thoughts.",
        f"Hey {name}, circling back once — no rush. Jab free ho, ping back.",
    ])


def is_short_or_emoji_reply(text):
    raw = re.sub(r"\s+", " ", (text or "").strip())
    if not raw:
        return True

    # Count Unicode letters/digits rather than ASCII-only characters so
    # short Hindi/Hinglish replies are not incorrectly treated as emoji-only.
    alnum_count = sum(ch.isalnum() for ch in raw)
    if len(raw) < 5:
        return True
    if alnum_count < 3 and len(raw) <= 20:
        return True
    return False


def decide_next_chat_action(profile_name, analysis, hook_message="", profile_url=""):
    """
    Decide the next funnel action conservatively.

    Safety rules:
    - Empty thread -> opening.
    - Existing thread with unknown sender direction -> skip.
    - Advance only from a confirmed incoming message.
    - If our last message is recent -> wait.
    - Send at most one controlled follow-up after FOLLOW_UP_DAYS.
    """
    name = first_name_of(profile_name)
    history = analysis.get("full_text", "") or ""
    messages = analysis.get("messages") or []
    count = int(analysis.get("count") or 0)
    history_status = analysis.get("history_status")
    if count == 0 and history_status not in (None, "verified_empty"):
        log(f"[funnel] History unavailable ({history_status}); safe skip, no opening draft.")
        return {
            "action": "skip",
            "reason": "Conversation history could not be verified as empty or loaded",
            "message": "",
        }

    stage = detect_conversation_stage(history, messages)
    last_from_other = analysis.get("last_from_other")
    last_from_self = analysis.get("last_from_self")
    last_text = (analysis.get("last_text") or "").strip()

    if count > 0 and last_from_self is None and last_from_other is None:
        log("[funnel] Sender direction unknown — safe skip.")
        return {
            "action": "skip",
            "reason": "Could not reliably determine who sent the latest message",
            "message": "",
        }

    their_text = ""
    if last_from_other is True:
        their_text = last_text
    else:
        for msg in reversed(messages):
            if msg.get("from_self") is False:
                their_text = (msg.get("text") or "").strip()
                break

    log(
        f"[funnel] stage={stage} | last_self={last_from_self} | "
        f"last_other={last_from_other} | count={count}"
    )

    if stage == "soft_exit" and last_from_other is not True:
        return {
            "action": "skip",
            "reason": "Terminal soft-exit already sent",
            "message": "",
        }

    if last_from_self is True and last_from_other is False and count > 0:
        age = days_since_our_last_message(profile_url or "", history)

        if stage == "follow_up":
            return {
                "action": "skip",
                "reason": "Follow-up already sent — wait for reply",
                "message": "",
            }

        if age >= FOLLOW_UP_DAYS and stage != "soft_exit":
            return {
                "action": "send",
                "stage": "follow_up",
                "reason": f"No reply for {age} days — gentle bump",
                "message": craft_follow_up(name),
            }

        return {
            "action": "skip",
            "reason": f"Last message was ours ({age}d ago) — wait <{FOLLOW_UP_DAYS}d",
            "message": "",
        }

    if count == 0:
        return {
            "action": "send",
            "stage": "opening",
            "reason": "Empty conversation — opening hook",
            "message": hook_message or (
                f"Hey {name}, thanks for connecting bhai! Just checking in — "
                "how are things going lately?"
            ),
        }

    if stage == "none":
        return {
            "action": "skip",
            "reason": "Existing conversation but no recognized funnel stage",
            "message": "",
        }

    if last_from_other is not True or not their_text:
        return {
            "action": "skip",
            "reason": "No confirmed incoming message to advance funnel",
            "message": "",
        }

    if is_short_or_emoji_reply(their_text) and stage != "clarification":
        return {
            "action": "send",
            "stage": "clarification",
            "reason": "Short/emoji reply — clarification",
            "message": craft_clarification(name),
        }

    intent = classify_prospect_reply(their_text)
    log(
        f"[funnel] their_intent={intent} | "
        f"ack_cue={extract_ack_from_reply(their_text)!r}"
    )

    if intent == "soft_no":
        return {
            "action": "send",
            "stage": "soft_exit",
            "reason": "Negative/busy signal — graceful exit",
            "message": craft_soft_exit(name),
        }

    if stage in ("opening", "clarification", "follow_up"):
        return {
            "action": "send",
            "stage": "side_gig",
            "reason": "Incoming reply — validate + side-gig ask",
            "message": craft_side_gig_ask(name, their_text),
        }

    if stage == "side_gig":
        if intent in ("yes_explore", "strong_motivation"):
            return {
                "action": "send",
                "stage": "motivation",
                "reason": "Positive exploration signal — motivation check",
                "message": craft_motivation_ask(name, their_text),
            }

        if intent == "job_life":
            return {
                "action": "skip",
                "reason": "Ambiguous reply after side-gig ask",
                "message": "",
            }

        return {
            "action": "send",
            "stage": "soft_exit",
            "reason": "Not exploring — soft exit",
            "message": craft_soft_exit(name),
        }

    if stage == "motivation":
        if intent in ("strong_motivation", "yes_explore"):
            return {
                "action": "send",
                "stage": "call_invite",
                "reason": "Strong motivation — call invite",
                "message": craft_call_invite(name, their_text),
            }

        lowered = their_text.lower()
        if "income" in lowered or "extra" in lowered:
            return {
                "action": "send",
                "stage": "soft_exit",
                "reason": "Extra-income-only signal — soft exit",
                "message": (
                    f"Totally fair, {name}. Extra income route bhi solid hai — "
                    "abhi force nahi karunga. Let's stay connected, agar kabhi "
                    "build karne ka scene baney toh catch up karte hain. All the best!"
                ),
            }

        return {
            "action": "skip",
            "reason": "Motivation reply was ambiguous",
            "message": "",
        }

    if stage == "call_invite":
        if intent == "soft_no":
            return {
                "action": "send",
                "stage": "soft_exit",
                "reason": "Call declined — soft exit",
                "message": craft_soft_exit(name),
            }

        return {
            "action": "send",
            "stage": "soft_exit",
            "reason": "Call invite answered — confirm and close loop",
            "message": (
                f"Perfect, {name}! Main note drop kar deta hoon — "
                "hum short 10-15 min pe sync kar lenge. Talk soon!"
            ),
        }

    return {
        "action": "skip",
        "reason": f"No safe advance rule for stage={stage}",
        "message": "",
    }


def build_reply_message(profile_name, their_text=""):
    """Back-compat wrapper — prefer decide_next_chat_action."""
    return craft_side_gig_ask(first_name_of(profile_name), their_text)


def js_click(driver, element):
    try:
        driver.execute_script(
            "arguments[0].scrollIntoView({block:'center'}); arguments[0].click();",
            element,
        )
        return True
    except WebDriverException:
        try:
            element.click()
            return True
        except WebDriverException:
            return False



def normalize_name(name):
    cleaned = (name or "").replace("\n", " ").strip().lower()
    for extra in ("he/him", "she/her", "they/them", "1st", "2nd", "3rd"):
        cleaned = cleaned.replace(extra, " ")
    return " ".join(cleaned.split())


def name_match_score(profile_name, candidate):
    profile = normalize_name(profile_name)
    text = normalize_name(candidate)
    if not profile or not text:
        return 0
    if profile == text or text.startswith(profile + " "):
        return 3
    if profile in text:
        return 2
    profile_parts = profile.split()
    text_parts = text.split()
    if len(profile_parts) >= 2 and len(text_parts) >= 2:
        if profile_parts[0] == text_parts[0] and profile_parts[-1] == text_parts[-1]:
            return 2
    return 0


def clean_person_name(text):
    first_line = (text or "").split("\n")[0].strip()
    for extra in ("He/Him", "She/Her", "They/Them", "·", "1st", "2nd", "3rd", "Verified", "| LinkedIn", "LinkedIn"):
        first_line = first_line.replace(extra, " ")
    return " ".join(first_line.split())


def get_profile_name(driver):
    skip = {"messaging", "linkedin", "search", "home"}
    title_name = clean_person_name((driver.title or "").split("|")[0])
    if title_name and title_name.lower() not in skip:
        log(f"[name] browser title se: {title_name}")
        return title_name

    try:
        js_name = driver.execute_script(
            """
            const h1 = document.querySelector('main h1, h1');
            if (h1 && (h1.innerText || h1.textContent)) {
              return (h1.innerText || h1.textContent).split('\\n')[0].trim();
            }
            return '';
            """
        )
        text = clean_person_name(js_name)
        if text and text.lower() not in skip and len(text) > 2:
            log(f"[name] page DOM se: {text}")
            return text
    except WebDriverException as exc:
        log(f"[name] DOM read fail: {exc}")
    return ""


def dump_page_debug(driver):
    try:
        info = driver.execute_script(
            SHADOW_WALK_HELPERS_JS
            + """
            const h1 = document.querySelector('h1');
            const body = ((document.body && document.body.innerText) || '').toLowerCase();
            const all = collectAll([document]);
            let editables = 0, textboxes = 0;
            all.forEach((el) => {
              if (!isVisible(el)) return;
              if (el.getAttribute && el.getAttribute('contenteditable') === 'true') editables += 1;
              if ((el.getAttribute && el.getAttribute('role')) === 'textbox') textboxes += 1;
            });
            return {
              title: document.title,
              url: location.href,
              h1: h1 ? (h1.innerText || h1.textContent || '') : '',
              editables: editables,
              textboxes: textboxes,
              writeMsg: body.includes('write a message'),
              newMsg: body.includes('new message'),
              iframes: document.querySelectorAll('iframe').length
            };
            """
        )
        log(
            "[debug] "
            f"title={info.get('title')!r} | "
            f"h1={info.get('h1')!r} | "
            f"editables={info.get('editables')} | "
            f"textboxes={info.get('textboxes')} | "
            f"writeMsg={info.get('writeMsg')} | "
            f"newMsg={info.get('newMsg')} | "
            f"iframes={info.get('iframes')}"
        )
    except WebDriverException as exc:
        log(f"[debug] page inspect fail: {exc}")


SHADOW_WALK_HELPERS_JS = """
const isVisible = (el) => {
  if (!el || !el.getBoundingClientRect) return false;
  const rect = el.getBoundingClientRect();
  const style = el.nodeType === 1 ? getComputedStyle(el) : null;
  if (!style) return rect.width > 8 && rect.height > 8;
  return rect.width > 8 && rect.height > 8 &&
         style.visibility !== 'hidden' && style.display !== 'none' && style.opacity !== '0';
};
const visit = (root, acc) => {
  if (!root) return;
  let nodes = [];
  try { nodes = root.querySelectorAll('*'); } catch (e) { return; }
  nodes.forEach((el) => {
    acc.push(el);
    if (el.shadowRoot) visit(el.shadowRoot, acc);
  });
};
const collectAll = (roots) => {
  const all = [];
  (roots || [document]).forEach((root) => visit(root, all));
  return all;
};
const labelOf = (el) => (
  (el.getAttribute && (el.getAttribute('aria-label') || '')) + ' ' +
  (el.getAttribute && (el.getAttribute('aria-placeholder') || '')) + ' ' +
  (el.placeholder || '') + ' ' +
  ((el.innerText || el.textContent || '') + '')
).toLowerCase();
"""

FIND_COMPOSE_JS = """
const wanted = ((arguments[0] || '') + '').toLowerCase().trim();
const wantedParts = wanted.split(/\\s+/).filter(Boolean);
""" + SHADOW_WALK_HELPERS_JS + """
const nameIn = (text) => {
  const t = ((text || '') + '').toLowerCase();
  if (!wantedParts.length) return true;
  const first = wantedParts[0];
  const last = wantedParts[wantedParts.length - 1] || '';
  return t.includes(first) && (!last || last.length <= 1 || t.includes(last));
};
const overlayNodes = Array.from(document.querySelectorAll(
  '[class*="msg-overlay-conversation"], [class*="msg-overlay-bubble"], [class*="msg-form"], [role="dialog"], [id*="interop"]'
)).filter(isVisible);
const matchingOverlays = overlayNodes.filter((overlay) => {
  const text = ((overlay.innerText || overlay.textContent || '') + '');
  if (!wantedParts.length) return true;
  return nameIn(text);
});
let roots = matchingOverlays.length ? matchingOverlays : [];
// New message often lives only in shadow DOM under #interop-outlet — search whole tree
if (!roots.length) {
  const interop = document.querySelector('#interop-outlet, [id*="interop"]');
  roots = interop ? [interop, document] : [document];
}
const all = collectAll(roots);
const scored = all.filter(isVisible).map((el) => {
  const label = labelOf(el);
  let score = 0;
  if (el.getAttribute && el.getAttribute('contenteditable') === 'true') score += 5;
  if ((el.getAttribute && el.getAttribute('role')) === 'textbox') score += 4;
  if (label.includes('write a message')) score += 10;
  if ((el.className || '').toString().includes('msg-form')) score += 3;
  // Prefer compose near wanted name when searching whole document
  try {
    const near = ((el.closest && el.closest('[class*="msg"], [class*="overlay"], form, [role="dialog"]')) || el.parentElement);
    const nearText = near ? ((near.innerText || near.textContent || '') + '').toLowerCase() : '';
    if (wantedParts.length && nameIn(nearText)) score += 4;
    if (nearText.includes('new message')) score += 3;
  } catch (e) {}
  return {el, score, label};
}).filter((item) => item.score >= 8);
scored.sort((a, b) => b.score - a.score);
return scored.length ? scored[0].el : null;
"""

CLICK_SEARCH_RESULT_JS = """
const wanted = ((arguments[0] || '') + '').toLowerCase().trim();
const parts = wanted.split(/\\s+/).filter(Boolean);
""" + SHADOW_WALK_HELPERS_JS + """
if (!parts.length) return false;
const all = collectAll([document]);
const candidates = [];
all.forEach((el) => {
  if (!isVisible(el)) return;
  const tag = (el.tagName || '').toLowerCase();
  const cls = ((el.className || '') + '').toLowerCase();
  const role = ((el.getAttribute && el.getAttribute('role')) || '').toLowerCase();
  const href = ((el.getAttribute && el.getAttribute('href')) || '').toLowerCase();
  const text = ((el.innerText || el.textContent || '') + '').replace(/\\s+/g, ' ').trim().toLowerCase();
  if (!text || text.length < 2 || text.length > 220) return;
  const first = parts[0];
  const last = parts[parts.length - 1];
  if (!text.includes(first)) return;
  if (last && last.length > 1 && !text.includes(last)) return;
  let score = 0;
  if (tag === 'a' || tag === 'button' || role === 'button' || role === 'option' || role === 'listitem') score += 4;
  if (href.includes('/in/') || href.includes('/messaging/')) score += 6;
  if (cls.includes('msg-conversation') || cls.includes('entity-result') || cls.includes('search-result') || cls.includes('basic-typeahead') || cls.includes('msg-typeahead')) score += 8;
  if (cls.includes('lockup') || cls.includes('presence')) score += 3;
  // Prefer shorter name-ish rows over giant cards
  if (text.length < 80) score += 2;
  if (score >= 6) candidates.push({el, score, text});
});
candidates.sort((a, b) => b.score - a.score);
if (!candidates.length) return false;
const pick = candidates[0].el;
try { pick.scrollIntoView({block:'center'}); } catch (e) {}
try { pick.click(); return true; } catch (e) {}
const clickable = pick.closest('a, button, [role="button"], li');
if (clickable) {
  try { clickable.click(); return true; } catch (e2) {}
}
return false;
"""

FIND_SEND_JS = SHADOW_WALK_HELPERS_JS + """
const all = collectAll([document]);
const scored = all.filter((el) => {
  if (!el || (el.tagName || '').toLowerCase() !== 'button') return false;
  return isVisible(el);
}).map((el) => {
  const label = labelOf(el);
  const cls = ((el.className || '') + '').toLowerCase();
  const type = (el.getAttribute('type') || '').toLowerCase();
  let score = 0;
  if (cls.includes('msg-form__send') || cls.includes('msg-form__send-btn')) score += 12;
  if (label.trim() === 'send' || label.includes('send message') || label.includes('press enter to send')) score += 10;
  if (label.includes('send') && !label.includes('send without') && !label.includes('sender')) score += 6;
  if (type === 'submit' && (cls.includes('msg') || label.includes('send'))) score += 5;
  if (el.disabled || el.getAttribute('aria-disabled') === 'true') score -= 20;
  if (label.includes('send invitation') || label.includes('send now') || label.includes('send without a note')) score -= 15;
  return {el, score, label};
}).filter((item) => item.score >= 6);
scored.sort((a, b) => b.score - a.score);
return scored.length ? scored[0].el : null;
"""

ANALYZE_CHAT_JS = SHADOW_WALK_HELPERS_JS + """
const all = collectAll([document]);
const messages = [];
const seen = new Set();
all.forEach((el) => {
  if (!el || !isVisible(el)) return;
  const cls = ((el.className || '') + '').toLowerCase();
  const tag = (el.tagName || '').toLowerCase();
  const role = (el.getAttribute && (el.getAttribute('role') || '')) || '';
  const looksMsg =
    cls.includes('msg-s-event-listitem__body') ||
    cls.includes('msg-s-event-listitem') ||
    cls.includes('message-body') ||
    cls.includes('msg-s-message-group') ||
    (cls.includes('event-listitem') && tag === 'div') ||
    (role === 'listitem' && cls.includes('msg'));
  if (!looksMsg) return;
  const body = el.querySelector && (
    el.querySelector('.msg-s-event-listitem__body, p, [class*="message-body"], span[dir="ltr"]')
  );
  const target = body || el;
  let text = ((target.innerText || target.textContent || '') + '').trim();
  text = text.replace(/\\s+/g, ' ');
  if (!text || text.length < 2 || text.length > 2000) return;
  if (/^write a message/i.test(text)) return;
  const key = text.slice(0, 180);
  if (seen.has(key)) return;
  seen.add(key);

  const bundle = (el.closest && (
    el.closest('.msg-s-event-listitem, .msg-s-message-group, li, [class*="message-item"], [class*="event-listitem"]')
  )) || el;
  const bcls = ((bundle.className || '') + ' ' + cls).toLowerCase();
  const alabel = ((bundle.getAttribute && bundle.getAttribute('aria-label')) || '').toLowerCase();
  let fromSelf = null;
  if (bcls.includes('--self') || bcls.includes('message-group--self') || bcls.includes('outbound') || alabel.includes('you sent') || alabel.includes('sent by you')) {
    fromSelf = true;
  } else if (bcls.includes('--other') || bcls.includes('message-group--other') || bcls.includes('inbound') || alabel.includes('sent the following')) {
    fromSelf = false;
  }
  messages.push({ text, from_self: fromSelf });
});
const full = messages.map((m) => m.text).join('\\n');
const last = messages.length ? messages[messages.length - 1] : null;
return {
  count: messages.length,
  full_text: full,
  messages,
  last_text: last ? last.text : '',
  last_from_self: last ? (last.from_self === true ? true : (last.from_self === false ? false : null)) : null,
  last_from_other: last ? (last.from_self === false ? true : (last.from_self === true ? false : null)) : null,
};
"""


def overlay_header_names(driver):
    try:
        names = driver.execute_script(
            """
            const sels = [
              '[class*="msg-overlay-conversation"] h2',
              '[class*="msg-overlay-bubble-header"] h2',
              '[class*="msg-overlay-bubble-header__title"]',
              '[class*="msg-overlay-conversation"] h3',
              '[class*="msg-thread"] h2',
              '[class*="scaffold-layout__detail"] h2',
              '[class*="msg-title"]',
              '[class*="msg-entity-lockup__entity-title"]',
              'h2.msg-entity-lockup__entity-title',
              '.msg-overlay-bubble-header__title'
            ];
            const headers = [];
            sels.forEach((sel) => {
              document.querySelectorAll(sel).forEach((h) => headers.push(h));
            });
            return [...new Set(headers.map((h) => ((h.innerText || h.textContent || '').split('\\n')[0] || '').trim()).filter((t) => t && t.length > 1 && t.toLowerCase() !== 'messaging'))];
            """
        )
        return names or []
    except WebDriverException:
        return []


def _body_text_all_frames(driver):
    """Collect visible body text from main doc + iframes."""
    chunks = []
    try:
        driver.switch_to.default_content()
        chunks.append(driver.execute_script("return (document.body && document.body.innerText) || '';") or "")
    except WebDriverException:
        pass
    try:
        frames = driver.find_elements(By.TAG_NAME, "iframe")
    except WebDriverException:
        frames = []
    for frame in frames[:8]:
        try:
            driver.switch_to.default_content()
            driver.switch_to.frame(frame)
            chunks.append(driver.execute_script("return (document.body && document.body.innerText) || '';") or "")
        except WebDriverException:
            continue
    try:
        driver.switch_to.default_content()
    except WebDriverException:
        pass
    return "\n".join(chunks)


def detect_open_message_recipients(driver):
    """
    Existing thread headers + New message overlay recipients.
    Walks shadow DOM (#interop-outlet) — LinkedIn new UI hides compose there.
    """
    try:
        data = driver.execute_script(
            SHADOW_WALK_HELPERS_JS
            + """
            const out = [];
            const push = (t, kind, container) => {
              t = ((t || '') + '').replace(/\\s+/g, ' ').trim();
              if (!t || t.length < 2) return;
              const low = t.toLowerCase();
              if (['messaging', 'new message', 'write a message', 'search messages', 'to', 'send'].includes(low)) return;
              if (low.includes('close') || low.includes('emoji') || low.includes('attach')) return;
              out.push({name: t, kind: kind || 'header', container: container || ''});
            };

            const containerOf = (el) => {
              if (!el || !el.closest) return '';
              if (el.closest('[class*="msg-conversation-list"], [class*="msg-conversations-container"], [class*="msg-overlay-list-bubble"], [class*="global-nav"]')) {
                return 'sidebar-list';
              }
              const node = el.closest('[class*="msg-overlay-conversation"], [class*="msg-overlay-bubble"], [class*="msg-form"], [class*="msg-convo-wrapper"], [class*="msg-overlay-container"]');
              return node ? ((node.className || '') + '').slice(0, 160) : '';
            };
            const all = collectAll([document]);
            all.forEach((el) => {
              if (!isVisible(el)) return;
              const container = containerOf(el);
              if (!container || container === 'sidebar-list') return;
              const tag = (el.tagName || '').toLowerCase();
              const cls = ((el.className || '') + '').toLowerCase();
              const text = ((el.innerText || el.textContent || '') + '').split('\\n')[0].trim();
              if (tag === 'h2' || tag === 'h3' || cls.includes('header__title') || cls.includes('bubble-header')) {
                push(text, 'header', container);
              }
              if (cls.includes('pill') || cls.includes('recipient') || cls.includes('chip') || cls.includes('token')) {
                if (text && text.length < 80) push(text, 'new_recipient', container);
              }
            });

            const seen = new Set();
            const uniq = [];
            out.forEach((item) => {
              const key = item.name.toLowerCase();
              if (seen.has(key)) return;
              seen.add(key);
              uniq.push(item);
            });
            return uniq;
            """
        )
        return data or []
    except WebDriverException:
        return []


def recipient_evidence_is_reliable(item):
    """A sidebar row, global nav, or the profile card is not the open composer."""
    container = ((item or {}).get("container") or "").lower()
    if not container:
        return False
    if any(part in container for part in (
        "sidebar-list",
        "msg-conversation-list",
        "msg-conversations-container",
        "msg-overlay-list",
        "global-nav",
        "pvs-profile",
        "pv-top-card",
    )):
        return False
    return any(part in container for part in (
        "msg-overlay-conversation",
        "msg-overlay-bubble",
        "msg-form",
        "msg-convo-wrapper",
        "msg-overlay-container",
    ))


def verified_recipient_open(profile_name, recipients):
    """True only when the open compose/thread identifies this recipient."""
    for item in recipients or []:
        if not recipient_evidence_is_reliable(item):
            continue
        if name_match_score(profile_name, item.get("name") or "") >= 2:
            return True
    return False


def new_message_compose_ready(driver, profile_name):
    """True only when the open composer identifies this recipient. Page text is not enough."""
    return conversation_open_for(driver, profile_name)


def cdp_focus_compose(driver):
    """Focus Write-a-message box even inside closed shadow DOM via CDP pierce search."""
    try:
        driver.execute_cdp_cmd("DOM.enable", {})
        driver.execute_cdp_cmd("Runtime.enable", {})
    except Exception as exc:
        log(f"[chat] CDP enable fail: {exc}")
        return False

    queries = [
        "[contenteditable=true]",
        "[role=textbox]",
        "div.msg-form__contenteditable",
    ]
    node_ids = []
    for query in queries:
        try:
            search = driver.execute_cdp_cmd(
                "DOM.performSearch",
                {"query": query, "includeUserAgentShadowDOM": True},
            )
            count = int(search.get("resultCount") or 0)
            sid = search.get("searchId")
            if not count or not sid:
                continue
            results = driver.execute_cdp_cmd(
                "DOM.getSearchResults",
                {"searchId": sid, "fromIndex": 0, "toIndex": min(count, 25)},
            )
            node_ids = list(results.get("nodeIds") or [])
            try:
                driver.execute_cdp_cmd("DOM.discardSearchResults", {"searchId": sid})
            except Exception:
                pass
            if node_ids:
                break
        except Exception:
            continue

    if not node_ids:
        log("[chat] CDP: koi contenteditable/textbox nahi mila")
        return False

    for node_id in node_ids:
        try:
            resolved = driver.execute_cdp_cmd("DOM.resolveNode", {"nodeId": node_id})
            object_id = ((resolved or {}).get("object") or {}).get("objectId")
            if not object_id:
                continue

            check = driver.execute_cdp_cmd(
                "Runtime.callFunctionOn",
                {
                    "objectId": object_id,
                    "functionDeclaration": """function() {
                      const r = this.getBoundingClientRect();
                      const lab = (
                        (this.getAttribute('aria-label') || '') + ' ' +
                        (this.getAttribute('aria-placeholder') || '') + ' ' +
                        (this.getAttribute('placeholder') || '') + ' ' +
                        (this.className || '')
                      ).toLowerCase();
                      const visible = r.width > 40 && r.height > 18;
                      const score =
                        (lab.includes('write a message') ? 10 : 0) +
                        (lab.includes('msg-form') ? 5 : 0) +
                        (this.getAttribute('contenteditable') === 'true' ? 3 : 0) +
                        (this.getAttribute('role') === 'textbox' ? 2 : 0) +
                        (visible ? 1 : 0);
                      return {visible, score, w: r.width, h: r.height, lab: lab.slice(0, 80)};
                    }""",
                    "returnByValue": True,
                },
            )
            val = ((check or {}).get("result") or {}).get("value") or {}
            if not val.get("visible") or int(val.get("score") or 0) < 3:
                continue

            driver.execute_cdp_cmd(
                "Runtime.callFunctionOn",
                {
                    "objectId": object_id,
                    "functionDeclaration": """function() {
                      this.scrollIntoView({block:'center'});
                      this.click();
                      this.focus();
                      return true;
                    }""",
                    "returnByValue": True,
                },
            )
            log(f"[chat] CDP compose focus ok (score={val.get('score')} lab={val.get('lab')!r})")
            return True
        except Exception:
            continue

    log("[chat] CDP: compose focus candidates fail")
    return False


def cdp_click_send(driver):
    """Click enabled Send button via CDP (shadow-safe)."""
    try:
        driver.execute_cdp_cmd("DOM.enable", {})
        driver.execute_cdp_cmd("Runtime.enable", {})
        search = driver.execute_cdp_cmd(
            "DOM.performSearch",
            {"query": "button", "includeUserAgentShadowDOM": True},
        )
        count = int(search.get("resultCount") or 0)
        sid = search.get("searchId")
        if not count or not sid:
            return False
        results = driver.execute_cdp_cmd(
            "DOM.getSearchResults",
            {"searchId": sid, "fromIndex": 0, "toIndex": min(count, 80)},
        )
        node_ids = list(results.get("nodeIds") or [])
        try:
            driver.execute_cdp_cmd("DOM.discardSearchResults", {"searchId": sid})
        except Exception:
            pass
    except Exception as exc:
        log(f"[chat] CDP send search fail: {exc}")
        return False

    best = None
    best_score = 0
    for node_id in node_ids:
        try:
            resolved = driver.execute_cdp_cmd("DOM.resolveNode", {"nodeId": node_id})
            object_id = ((resolved or {}).get("object") or {}).get("objectId")
            if not object_id:
                continue
            check = driver.execute_cdp_cmd(
                "Runtime.callFunctionOn",
                {
                    "objectId": object_id,
                    "functionDeclaration": """function() {
                      const r = this.getBoundingClientRect();
                      const lab = (
                        (this.getAttribute('aria-label') || '') + ' ' +
                        (this.innerText || this.textContent || '') + ' ' +
                        (this.className || '')
                      ).toLowerCase().replace(/\\s+/g, ' ');
                      const disabled = this.disabled || this.getAttribute('aria-disabled') === 'true';
                      let score = 0;
                      if (lab.trim() === 'send' || lab.includes('send message')) score += 12;
                      else if (lab.includes('send') && !lab.includes('invitation') && !lab.includes('without')) score += 6;
                      if ((this.className || '').toLowerCase().includes('msg-form__send')) score += 10;
                      if (disabled) score -= 20;
                      if (r.width < 8 || r.height < 8) score -= 20;
                      return {score, disabled, lab: lab.slice(0, 60)};
                    }""",
                    "returnByValue": True,
                },
            )
            val = ((check or {}).get("result") or {}).get("value") or {}
            score = int(val.get("score") or 0)
            if score > best_score:
                best_score = score
                best = object_id
        except Exception:
            continue

    if not best or best_score < 6:
        return False
    try:
        driver.execute_cdp_cmd(
            "Runtime.callFunctionOn",
            {
                "objectId": best,
                "functionDeclaration": "function() { this.click(); return true; }",
                "returnByValue": True,
            },
        )
        log("[chat] CDP Send button click ok")
        return True
    except Exception as exc:
        log(f"[chat] CDP Send click fail: {exc}")
        return False


def conversation_open_for(driver, profile_name):
    """True only for an open compose/thread whose own header identifies the recipient."""
    if not profile_name:
        return False
    recipients = detect_open_message_recipients(driver)
    reliable = [item for item in recipients if recipient_evidence_is_reliable(item)]
    if reliable:
        log(f"[chat] Compose identity evidence: {[item.get('name') for item in reliable[:4]]}")
    if verified_recipient_open(profile_name, recipients):
        return True
    if recipients:
        log("[chat] Open messaging UI did not identify the current profile")
    return False


def close_conversation_overlays(driver, force_leave_messaging=False, keep_profile=""):
    log("[chat] Purani chat overlays close kar rahe hain...")
    keep = (keep_profile or "").strip().lower()
    for _ in range(8):
        try:
            closed = driver.execute_script(
                """
                const keep = ((arguments[0] || '') + '').toLowerCase().trim();
                const keepParts = keep.split(/\\s+/).filter(Boolean);
                const shouldKeep = (overlay) => {
                  if (!keepParts.length || !overlay) return false;
                  const text = ((overlay.innerText || overlay.textContent || '') + '').toLowerCase();
                  const first = keepParts[0];
                  const last = keepParts[keepParts.length - 1];
                  return text.includes(first) && (!last || last.length <= 1 || text.includes(last));
                };
                let n = 0;
                const buttons = Array.from(document.querySelectorAll('button'));
                buttons.forEach((btn) => {
                  const label = (btn.getAttribute('aria-label') || '').toLowerCase();
                  const overlay = btn.closest('[class*="msg-overlay-conversation"], [class*="msg-overlay-bubble"], [class*="msg-overlay-list-bubble"]');
                  if (!overlay) return;
                  if (shouldKeep(overlay)) return;
                  if ((label.includes('close') || label.includes('dismiss')) && !label.includes('minimize')) {
                    try { btn.click(); n += 1; } catch (e) {}
                  }
                });
                return n;
                """,
                keep_profile or "",
            )
        except WebDriverException:
            closed = 0
        if not closed:
            break
        log(f"[chat] {closed} old overlay close ki")
        human_pause(0.4, 0.8)

    # Escape only if we are NOT trying to keep a new-message for someone
    if not keep:
        try:
            ActionChains(driver).send_keys(Keys.ESCAPE).perform()
        except WebDriverException:
            pass
        human_pause(0.3, 0.6)

    leftover = overlay_header_names(driver)
    # Filter leftover that matches keep_profile — those are OK
    bad = []
    for name in leftover:
        if keep and name_match_score(keep_profile, name) >= 2:
            continue
        if (name or "").strip().lower() in ("new message", "messaging"):
            # New message without verifying recipient here — check recipients
            continue
        bad.append(name)

    url = current_url_safe(driver)
    # Sirf messaging page pe stuck galat thread se bahar niklo — profile page mat chhodo
    if force_leave_messaging and "/messaging" in url and "/in/" not in url:
        log("[chat] Messaging page pe galat thread — feed pe nikal rahe hain")
        try:
            safe_get(driver, "https://www.linkedin.com/feed/")
            human_pause(1.5, 2.5)
        except WebDriverException:
            pass
    elif bad:
        log(f"[chat] Extra overlays still visible: {bad}")

    leftover = overlay_header_names(driver)
    if leftover:
        log(f"[chat] Open overlays after close: {leftover}")
    else:
        log("[chat] Old overlays clear.")


def assert_correct_thread(driver, profile_name):
    """Galat bande ki chat pe kabhi type/send mat karo."""
    if not profile_name:
        return False
    if conversation_open_for(driver, profile_name):
        return True
    open_names = overlay_header_names(driver)
    log(f"[chat] THREAD MISMATCH. Wanted={profile_name!r} | open={open_names}")
    return False


def find_compose_box(driver, profile_name=""):
    try:
        driver.switch_to.default_content()
    except WebDriverException:
        pass

    # Strict: pehle header match, warna galat box mil sakta hai
    if profile_name and not conversation_open_for(driver, profile_name):
        return None

    try:
        compose = driver.execute_script(FIND_COMPOSE_JS, profile_name or "")
        if compose:
            log(f"[chat] compose box mil gaya for: {profile_name or 'open overlay'}")
            return compose
    except WebDriverException as exc:
        log(f"[chat] main DOM search fail: {exc}")

    frames = driver.find_elements(By.TAG_NAME, "iframe")
    for index, frame in enumerate(frames):
        try:
            driver.switch_to.default_content()
            driver.switch_to.frame(frame)
            compose = driver.execute_script(FIND_COMPOSE_JS, profile_name or "")
            if compose:
                log(f"[chat] compose box iframe #{index} me mil gaya")
                return compose
        except WebDriverException:
            continue
    try:
        driver.switch_to.default_content()
    except WebDriverException:
        pass
    return None


def activate_compose(driver, profile_name=""):
    if profile_name and not conversation_open_for(driver, profile_name):
        return None

    compose = find_compose_box(driver, profile_name)
    if compose is not None:
        try:
            driver.execute_script(
                "arguments[0].scrollIntoView({block:'center'}); arguments[0].click(); arguments[0].focus();",
                compose,
            )
            log("[chat] compose box click/focus ho gaya")
        except WebDriverException:
            try:
                ActionChains(driver).move_to_element(compose).click().perform()
                log("[chat] compose box ActionChains se click hua")
            except WebDriverException as exc:
                log(f"[chat] compose click fail: {exc}")
                return compose
        human_pause(0.4, 0.8)
        return find_compose_box(driver, profile_name) or compose

    # Shadow/closed-DOM fallback.
    if cdp_focus_compose(driver):
        human_pause(0.3, 0.6)
        try:
            active = driver.switch_to.active_element
            if active is not None:
                log("[chat] compose via CDP + active_element")
                return active
        except WebDriverException:
            pass
        return "cdp"

    return None


def wait_for_compose(driver, profile_name="", timeout=10):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if profile_name and not conversation_open_for(driver, profile_name):
            human_pause(0.4, 0.7)
            continue
        compose = activate_compose(driver, profile_name)
        if compose is not None:
            return compose
        log("[chat] Sahi profile ka Write a message box wait...")
        human_pause(0.5, 0.9)
    return None


def chat_ready_for_profile(driver, profile_name):
    # Thread header OR New-message recipient match
    if conversation_open_for(driver, profile_name):
        log(f"[chat] Sahi bande ki thread/New-message open hai: {profile_name}")
        return True
    open_names = overlay_header_names(driver)
    recipients = detect_open_message_recipients(driver)
    if open_names or recipients:
        log(f"[chat] Galat/unknown open. headers={open_names} recipients={recipients} wanted={profile_name!r}")
    return False


def click_matching_conversation(driver, profile_name):
    # New LinkedIn UI: JS typeahead / search results
    try:
        clicked = driver.execute_script(CLICK_SEARCH_RESULT_JS, profile_name or "")
        if clicked:
            human_pause(1.5, 2.5)
            if conversation_open_for(driver, profile_name):
                return True
    except WebDriverException as exc:
        log(f"[chat] JS search-result click fail: {exc}")

    item_selectors = [
        "li.msg-conversation-listitem",
        ".msg-conversation-listitem",
        ".msg-overlay-list-bubble__convo-item",
        ".msg-conversations-container__convo-item",
        "a.msg-conversation-listitem__link",
        ".entity-result__item",
        ".basic-typeahead__selectable",
        "[class*='typeahead'] li",
        "[class*='search-results'] li",
    ]
    best = None
    best_score = 0
    seen = set()
    for selector in item_selectors:
        for item in driver.find_elements(By.CSS_SELECTOR, selector):
            try:
                if not item.is_displayed():
                    continue
                key = getattr(item, "id", None) or id(item)
                if key in seen:
                    continue
                seen.add(key)
                score = name_match_score(profile_name, item.text)
                if score > best_score:
                    best_score = score
                    best = item
            except WebDriverException:
                continue
    if best is not None and best_score >= 2:
        js_click(driver, best)
        human_pause(1.5, 2.5)
        return conversation_open_for(driver, profile_name)
    return False


def search_conversation_by_profile(driver, profile_name):
    if not profile_name:
        log("[chat] Search skip, profile name nahi hai")
        return False

    if conversation_open_for(driver, profile_name):
        log(f"[chat] Search ki zaroorat nahi. {profile_name} ki chat pehle se open hai.")
        return True

    # Galat thread open hai to pehle clear
    wrong = overlay_header_names(driver)
    if wrong:
        log(f"[chat] Search se pehle galat thread close: {wrong}")
        close_conversation_overlays(driver, force_leave_messaging=True)

    log(f"[chat] Messaging me search: {profile_name}")
    safe_get(driver, "https://www.linkedin.com/messaging/")
    search = wait_for_displayed_any(driver, MESSAGING_SEARCH_XPATHS, timeout=15, enabled=False)
    if search is None:
        record_ui_failure("", stage="chat_search", details="Messaging search field did not appear within 15s")
        log("[chat] Messaging search box nahi mila after bounded wait")
        return False

    try:
        js_click(driver, search)
        time.sleep(0.25)
        # Re-find after focus because LinkedIn may replace the input node.
        search = wait_for_displayed_any(driver, MESSAGING_SEARCH_XPATHS, timeout=4, enabled=False)
        if search is None:
            raise WebDriverException("Messaging search field disappeared after focus")
        search.send_keys(Keys.CONTROL, "a")
        search.send_keys(Keys.BACKSPACE)
        search.send_keys(profile_name)
    except WebDriverException as exc:
        record_ui_failure("", stage="chat_search", details=f"Search input interaction failed: {exc}")
        log(f"[chat] Search type fail: {exc}")
        return False

    # Wait for results without assuming a fixed network speed.
    time.sleep(0.5)
    for attempt in range(5):
        if click_matching_conversation(driver, profile_name):
            log(f"[chat] Matching chat mil gayi: {profile_name}")
            return True
        log(f"[chat] Search result click attempt {attempt + 1} fail, wait...")
        time.sleep(min(1.5, 0.4 + attempt * 0.25))

    if conversation_open_for(driver, profile_name):
        return True

    open_names = overlay_header_names(driver)
    log(f"[chat] Messaging search me '{profile_name}' nahi mili. Still open={open_names}")
    return False


def wait_until_thread_for(driver, profile_name, timeout=12):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if conversation_open_for(driver, profile_name):
            return True
        human_pause(0.5, 0.9)
    return False


def click_more_menu_item(driver, more_btn, label):
    log(f"[ui] More menu se '{label}' dhoondh rahe hain...")
    try:
        more_btn.click()
    except WebDriverException:
        driver.execute_script("arguments[0].click();", more_btn)
    human_pause(0.7, 1.3)
    item = find_displayed(
        driver,
        [
            f"//div[@role='menu']//*[normalize-space()='{label}']",
            f"//div[contains(@class,'artdeco-dropdown')]//*[normalize-space()='{label}']",
            f"//div[contains(@class,'artdeco-dropdown__content')]//span[normalize-space()='{label}']",
        ],
        enabled=False,
    )
    if item is None:
        ActionChains(driver).send_keys(Keys.ESCAPE).perform()
        return False
    try:
        item.click()
    except WebDriverException:
        driver.execute_script("arguments[0].click();", item)
    human_pause(1.2, 2.0)
    return True


def load_chat_history(driver):
    analysis = analyze_chat_history(driver)
    return analysis.get("full_text", "")


def analyze_chat_history(driver):
    empty = {
        "count": 0,
        "full_text": "",
        "messages": [],
        "last_text": "",
        "last_from_self": None,
        "last_from_other": None,
        "history_status": "unavailable",
    }
    try:
        driver.switch_to.default_content()
    except WebDriverException:
        pass

    try:
        result = driver.execute_script(ANALYZE_CHAT_JS)
        if result and int(result.get("count") or 0) > 0:
            result["history_status"] = "loaded"
            return result
    except WebDriverException as exc:
        log(f"[chat] history JS fail: {exc}")

    # Fallback: classic selectors
    parts = []
    for selector in HISTORY_SELECTORS:
        for element in driver.find_elements(By.CSS_SELECTOR, selector):
            text = (element.text or "").strip()
            if text:
                parts.append(text)
    if parts:
        full = "\n".join(parts)
        return {
            "count": len(parts),
            "full_text": full,
            "messages": [{"text": p, "from_self": None} for p in parts],
            "last_text": parts[-1],
            "last_from_self": None,
            "last_from_other": None,
            "history_status": "loaded_direction_unknown",
        }

    overlay = find_css_displayed(driver, [".msg-overlay-conversation-bubble", ".msg-s-message-list"])
    if overlay:
        text = (overlay.text or "").strip()
        return {
            "count": 1 if text else 0,
            "full_text": text,
            "messages": [{"text": text, "from_self": None}] if text else [],
            "last_text": text,
            "last_from_self": None,
            "last_from_other": None,
            "history_status": "loaded_direction_unknown",
        }
    # Wait briefly for lazy-loaded history. A mounted but initially empty panel
    # is not treated as an empty conversation until this bounded wait completes.
    deadline = time.time() + 6
    panel_seen = False
    while time.time() < deadline:
        try:
            result = driver.execute_script(ANALYZE_CHAT_JS)
            if result and int(result.get("count") or 0) > 0:
                result["history_status"] = "loaded"
                return result
            panel_seen = bool(driver.execute_script("""
              const selectors = [
                '.msg-s-message-list-content', 'ul.msg-s-message-list-content',
                'div.msg-s-message-list', '.msg-overlay-conversation-bubble__content-wrapper'
              ];
              return selectors.some((selector) => !!document.querySelector(selector));
            """)) or panel_seen
        except WebDriverException as exc:
            log(f"[chat] history readiness wait: {str(exc)[:160]}")
            break
        time.sleep(0.4)
    if panel_seen:
        empty["history_status"] = "verified_empty"
    return empty


def _type_chunk(driver, element, chunk):
    try:
        element.send_keys(chunk)
        return True
    except WebDriverException:
        try:
            ActionChains(driver).move_to_element(element).click().send_keys(chunk).perform()
            return True
        except WebDriverException:
            return False


def human_type(driver, element, text):
    """Word bursts + uneven pauses. Newline = Shift+Enter so Enter se message send na ho."""
    log("[chat] typing start (human pace)...")
    try:
        driver.execute_script(
            "arguments[0].scrollIntoView({block:'center'}); arguments[0].focus();",
            element,
        )
    except WebDriverException:
        pass

    # Split keeping newlines as their own tokens
    tokens = re.findall(r"\n+|[^\s\n]+", text or "")
    typed_words = 0
    for token in tokens:
        if token.startswith("\n"):
            # LinkedIn Enter often sends. Shift+Enter inserts a line break.
            for _ in token:
                try:
                    element.send_keys(Keys.SHIFT, Keys.ENTER)
                except WebDriverException:
                    if not _type_chunk(driver, element, " "):
                        log("[chat] line break type fail")
                        return
            human_pause(0.25, 0.7)
            continue

        if not _type_chunk(driver, element, token):
            log("[chat] word type fail, ruk gaye")
            return
        typed_words += 1
        # space after word unless next token is newline (caller text has spaces between words)
        # tokens dropped spaces, so add one unless we're at end — added below via trailing space
        if not _type_chunk(driver, element, " "):
            return

        if token[-1:] in ".!?":
            human_pause(0.28, 0.85)
        elif random.random() < 0.12:
            # thinking pause mid sentence
            human_pause(0.45, 1.15)
        elif len(token) > 8:
            human_pause(0.08, 0.22)
        else:
            human_pause(0.04, 0.14)

        if typed_words % 12 == 0:
            log(f"[chat] typed ~{typed_words} words...")

    log("[chat] typing complete.")


def compose_leftover_text(driver, profile_name=""):
    current = find_compose_box(driver, profile_name)
    if current is None:
        return ""
    leftover = (current.text or current.get_attribute("innerText") or "").strip()
    leftover = leftover.replace("Write a message…", "").replace("Write a message...", "").strip()
    return leftover


def click_send_button(driver, profile_name=""):
    for attempt in range(8):
        btn = None
        try:
            btn = driver.execute_script(FIND_SEND_JS)
        except WebDriverException as exc:
            log(f"[chat] send JS lookup fail: {exc}")

        if btn is None:
            btn = find_displayed(driver, SEND_XPATHS)

        if btn is None:
            log("[chat] Send button abhi nahi mila, wait...")
            human_pause(0.5, 0.9)
            continue

        try:
            disabled = btn.get_attribute("disabled")
            aria_disabled = btn.get_attribute("aria-disabled")
        except WebDriverException:
            disabled = None
            aria_disabled = None

        if disabled or aria_disabled == "true":
            log("[chat] Send disabled hai, typing settle ho rahi hai...")
            human_pause(0.7, 1.2)
            continue

        log(f"[chat] Send button click for {profile_name or 'current overlay'}...")
        if js_click(driver, btn):
            return True
        log("[chat] Send click fail, retry...")
        human_pause(0.5, 0.8)
    return False


def clear_compose_box(driver, profile_name=""):
    compose = find_compose_box(driver, profile_name)
    if compose is None:
        return
    try:
        driver.execute_script(
            "arguments[0].scrollIntoView({block:'center'}); arguments[0].click(); arguments[0].focus();",
            compose,
        )
    except WebDriverException:
        pass
    try:
        compose.send_keys(Keys.CONTROL, "a")
        compose.send_keys(Keys.BACKSPACE)
    except WebDriverException:
        try:
            driver.execute_script(
                """
                const el = arguments[0];
                el.focus();
                el.innerHTML = '';
                el.textContent = '';
                el.dispatchEvent(new InputEvent('input', {bubbles: true, inputType: 'deleteContentBackward'}));
                """,
                compose,
            )
        except WebDriverException:
            pass


def _type_into_active_or_cdp(driver, message):
    """Type when we only have CDP focus / active_element (no normal WebElement)."""
    try:
        active = driver.switch_to.active_element
    except WebDriverException:
        active = None
    if active is not None and active != "cdp":
        try:
            tag = (active.tag_name or "").lower()
            role = (active.get_attribute("role") or "").lower()
            ce = (active.get_attribute("contenteditable") or "").lower()
            if ce == "true" or role == "textbox" or tag in ("textarea", "input", "div", "p"):
                human_type(driver, active, message)
                return active
        except WebDriverException:
            pass
    # Last resort: send keys to focused page
    log("[chat] active_element type fallback via ActionChains")
    human_type_via_keys(driver, message)
    return active


def human_type_via_keys(driver, text):
    """Type into currently focused element without a WebElement handle."""
    log("[chat] typing via focused keys (human pace)...")
    tokens = re.findall(r"\n+|[^\s\n]+", text or "")
    typed_words = 0
    for token in tokens:
        if token.startswith("\n"):
            for _ in token:
                try:
                    ActionChains(driver).key_down(Keys.SHIFT).send_keys(Keys.ENTER).key_up(Keys.SHIFT).perform()
                except WebDriverException:
                    ActionChains(driver).send_keys("\n").perform()
                human_pause(0.12, 0.28)
            continue
        try:
            ActionChains(driver).send_keys(token).perform()
            ActionChains(driver).send_keys(" ").perform()
        except WebDriverException as exc:
            log(f"[chat] key type fail: {exc}")
            raise
        typed_words += 1
        human_pause(0.08, 0.22)
        if typed_words % 4 == 0:
            human_pause(0.25, 0.55)
    log("[chat] typing done (keys).")


def compose_element_is_usable(element):
    """A focused page element is not a compose box unless it is an editable field."""
    if element is None or element == "cdp":
        return False
    try:
        role = (element.get_attribute("role") or "").lower()
        editable = (element.get_attribute("contenteditable") or "").lower()
        classes = (element.get_attribute("class") or "").lower()
        if not element.is_displayed():
            return False
    except Exception:
        return False
    return editable == "true" or role == "textbox" or "msg-form" in classes


def normalize_draft_text(text):
    return re.sub(r"\s+", " ", (text or "").replace("\u00a0", " ")).strip()


def draft_matches_compose(expected, actual):
    """The visible compose text must contain the intended draft."""
    expected_text = normalize_draft_text(expected)
    actual_text = normalize_draft_text(actual)
    if not expected_text or not actual_text:
        return False
    return actual_text == expected_text or expected_text in actual_text


def type_into_compose(driver, message, profile_name=""):
    """Type only into the verified recipient's visible compose box."""
    if not assert_correct_thread(driver, profile_name):
        log(f"[chat] Recipient uncertain; not typing for {profile_name}")
        return None

    compose = wait_for_compose(driver, profile_name, timeout=12)
    if not compose_element_is_usable(compose):
        log(f"[chat] Visible compose box missing for {profile_name}; not typing into an unverified focus")
        return None

    log(f"[chat] {profile_name} ke box me typing start, screen pe dikhegi...")
    try:
        driver.execute_script(
            "arguments[0].scrollIntoView({block:'center'}); arguments[0].click(); arguments[0].focus();",
            compose,
        )
    except WebDriverException:
        try:
            js_click(driver, compose)
        except WebDriverException:
            log("[chat] Compose focus failed; not using a page-level key fallback")
            return None
    human_pause(0.4, 0.8)
    try:
        clear_compose_box(driver, profile_name)
    except Exception:
        pass
    human_pause(0.3, 0.6)
    compose = find_compose_box(driver, profile_name) or compose
    if not assert_correct_thread(driver, profile_name) or not compose_element_is_usable(compose):
        log(f"[chat] Compose lost before typing for {profile_name}")
        return None
    try:
        human_type(driver, compose, message)
    except WebDriverException:
        log("[chat] Compose typing failed; not falling back to the focused page")
        return None
    return compose


def timed_terminal_input(prompt, timeout_sec):
    print(prompt, end="", flush=True)
    try:
        ready, _, _ = select.select([sys.stdin], [], [], timeout_sec)
        if not ready:
            return None
        return sys.stdin.readline().strip().lower()
    except (OSError, ValueError) as exc:
        log(f"[CONFIRM] Terminal input unavailable; refusing to send: {exc}")
        return None


def ask_send_confirmation(
    profile_name,
    stage,
    draft_message,
    timeout_sec=CONFIRM_TIMEOUT_SEC,
    driver=None,
):
    """Require approval for each message; allow an in-chat manual edit."""
    print("\n" + "=" * 60, flush=True)
    print(f"[CONFIRM] Profile: {profile_name}", flush=True)
    print(f"[CONFIRM] Stage  : {stage}", flush=True)
    print(f"[CONFIRM] Timeout: {timeout_sec}s (no input = Pending Review)", flush=True)
    print("[CONFIRM] Draft read back from the verified compose box (edit kar sakte ho):", flush=True)
    print("-" * 60, flush=True)
    print(draft_message, flush=True)
    print("-" * 60, flush=True)
    print("Chat box me message check/edit karke yahan y/n/e/s chunein.", flush=True)
    answer = timed_terminal_input(
        f"Send? [y/n/e/s] ({timeout_sec}s): ", timeout_sec
    )
    if answer is None:
        print("\n[CONFIRM] Timeout/input error — Pending Review.", flush=True)
        print("=" * 60 + "\n", flush=True)
        return "pending_review", ""

    final_text = draft_message
    if answer == "e":
        print("LinkedIn chat me edit karke terminal me Enter dabayein.", flush=True)
        ready = timed_terminal_input(
            f"Edited? Press Enter when ready ({timeout_sec}s): ", timeout_sec
        )
        if ready is None or driver is None:
            print("[CONFIRM] Edit could not be verified — Pending Review.", flush=True)
            print("=" * 60 + "\n", flush=True)
            return "pending_review", ""
        final_text = compose_leftover_text(driver, profile_name).strip()
        if not final_text:
            log("[CONFIRM] Edited chat box empty/unreadable; refusing to send.")
            print("=" * 60 + "\n", flush=True)
            return "skip", ""
        print("[CONFIRM] Re-read final message:", flush=True)
        print("-" * 60, flush=True)
        print(final_text, flush=True)
        print("-" * 60, flush=True)
        answer = timed_terminal_input(
            f"Final confirmation [y/n/s] ({timeout_sec}s): ", timeout_sec
        )
        if answer is None:
            print("[CONFIRM] Final confirmation timeout — Pending Review.", flush=True)
            print("=" * 60 + "\n", flush=True)
            return "pending_review", ""
    elif answer in ("y", "yes") and driver is not None:
        current_text = compose_leftover_text(driver, profile_name).strip()
        if not current_text:
            log("[CONFIRM] Chat draft is empty/unreadable; refusing to send.")
            print("=" * 60 + "\n", flush=True)
            return "skip", ""
        if re.sub(r"\s+", " ", current_text) != re.sub(r"\s+", " ", draft_message):
            print("[CONFIRM] Chat text differs from the shown draft. Re-read final message:", flush=True)
            print("-" * 60, flush=True)
            print(current_text, flush=True)
            print("-" * 60, flush=True)
            answer = timed_terminal_input(
                f"Final confirmation [y/n/s] ({timeout_sec}s): ", timeout_sec
            )
            if answer is None:
                print("[CONFIRM] Final confirmation timeout — Pending Review.", flush=True)
                print("=" * 60 + "\n", flush=True)
                return "pending_review", ""
            final_text = current_text
        else:
            final_text = current_text

    print("=" * 60 + "\n", flush=True)
    if answer in ("y", "yes"):
        return "send", final_text
    if answer == "s":
        return "skip_lead", final_text
    if answer in ("n", "no"):
        return "skip", final_text
    log("[CONFIRM] Invalid response; refusing to send.")
    return "skip", final_text


def confirm_connection_request(url, note_text, note_box):
    print("\n" + "=" * 60, flush=True)
    print(f"[CONFIRM CONNECT] Profile: {url}", flush=True)
    print(f"[CONFIRM CONNECT] Note: {note_text or '(no note)'}", flush=True)
    answer = timed_terminal_input(
        f"Send connection request? [y/n/e/s] ({CONFIRM_TIMEOUT_SEC}s): ",
        CONFIRM_TIMEOUT_SEC,
    )
    if answer is None:
        return "pending_review", note_text

    final_note = note_text
    if answer == "e":
        if note_box is None:
            log("[CONFIRM CONNECT] No editable note field; refusing edit request.")
            return "skip", note_text
        print("LinkedIn invitation note me edit karke terminal me Enter dabayein.", flush=True)
        ready = timed_terminal_input(
            f"Edited? Press Enter when ready ({CONFIRM_TIMEOUT_SEC}s): ",
            CONFIRM_TIMEOUT_SEC,
        )
        if ready is None:
            return "pending_review", note_text
        try:
            final_note = (note_box.get_attribute("value") or note_box.text or "").strip()
        except WebDriverException as exc:
            log(f"[CONFIRM CONNECT] Could not re-read edited note: {exc}")
            return "pending_review", note_text
        print(f"[CONFIRM CONNECT] Final note: {final_note or '(no note)'}", flush=True)
        answer = timed_terminal_input(
            f"Final confirmation [y/n/s] ({CONFIRM_TIMEOUT_SEC}s): ",
            CONFIRM_TIMEOUT_SEC,
        )
        if answer is None:
            return "pending_review", final_note
    elif answer in ("y", "yes") and note_box is not None:
        try:
            current_note = (note_box.get_attribute("value") or note_box.text or "").strip()
        except WebDriverException as exc:
            log(f"[CONFIRM CONNECT] Could not verify note text: {exc}")
            return "pending_review", note_text
        if current_note != note_text:
            print(f"[CONFIRM CONNECT] Re-read final note: {current_note or '(no note)'}", flush=True)
            answer = timed_terminal_input(
                f"Final confirmation [y/n/s] ({CONFIRM_TIMEOUT_SEC}s): ",
                CONFIRM_TIMEOUT_SEC,
            )
            if answer is None:
                return "pending_review", current_note
            final_note = current_note

    if answer in ("y", "yes"):
        return "send", final_note
    if answer == "s":
        return "skip_lead", final_note
    if answer in ("n", "no"):
        return "skip", final_note
    log("[CONFIRM CONNECT] Invalid response; refusing to send.")
    return "skip", final_note


def is_inmail_compose(driver):
    try:
        info = driver.execute_script(
            """
            const text = ((document.body && (document.body.innerText || '')) || '').toLowerCase();
            const headers = Array.from(document.querySelectorAll('h2, h3, [class*="header"]'))
              .map((h) => ((h.innerText || h.textContent || '') + '').toLowerCase()).join(' | ');
            return {
              hasInmail: text.includes('inmail') || headers.includes('inmail'),
              hasCredits: text.includes('inmail credit') || text.includes('credits remaining'),
            };
            """
        ) or {}
        return bool(info.get("hasInmail") or info.get("hasCredits"))
    except WebDriverException:
        return False


def confirm_send_landed(driver, profile_name, message=""):
    """Verify that the composer was cleared and/or the sent text appears in history."""
    human_pause(1.5, 2.5)
    snippet = re.sub(r"\s+", " ", (message or "").strip())[:60].lower()

    for _ in range(8):
        try:
            leftover = compose_leftover_text(driver, profile_name)
        except Exception:
            leftover = ""

        try:
            analysis = analyze_chat_history(driver)
        except Exception:
            analysis = {}

        history = re.sub(
            r"\s+",
            " ",
            (analysis.get("full_text") or ""),
        ).lower()

        if snippet and snippet in history:
            log("[chat] Send confirmed from conversation history.")
            return True

        # Empty composer is useful evidence, but only accept it when the
        # current Send control is absent/disabled. This avoids treating a
        # transient UI repaint as a successful send.
        if not leftover:
            try:
                btn = driver.execute_script(FIND_SEND_JS)
            except WebDriverException:
                btn = None

            if btn is None:
                log("[chat] Send confirmed: composer cleared and Send is unavailable.")
                return True

            try:
                disabled = btn.get_attribute("disabled")
                aria_disabled = btn.get_attribute("aria-disabled")
            except WebDriverException:
                disabled = None
                aria_disabled = None

            if disabled or aria_disabled == "true":
                log("[chat] Send confirmed: composer cleared and Send is disabled.")
                return True

        human_pause(0.6, 1.0)

    raise RuntimeError("Send could not be verified; message was not logged as sent")


def click_send_only(driver, profile_name=""):
    sent = click_send_button(driver, profile_name)
    if sent:
        return True
    if cdp_click_send(driver):
        return True
    log("[chat] Send button fail, Ctrl+Enter try...")
    compose = find_compose_box(driver, profile_name)
    try:
        if compose is not None and compose != "cdp":
            compose.send_keys(Keys.CONTROL, Keys.ENTER)
            return True
    except WebDriverException:
        pass
    try:
        ActionChains(driver).key_down(Keys.CONTROL).send_keys(Keys.ENTER).key_up(Keys.CONTROL).perform()
        return True
    except WebDriverException:
        pass
    try:
        if compose is not None and compose != "cdp":
            compose.send_keys(Keys.ENTER)
            return True
        ActionChains(driver).send_keys(Keys.ENTER).perform()
        return True
    except WebDriverException:
        return False


def type_and_send_chat(driver, message, profile_name="", require_confirm=False, stage=""):
    global STOP_RUN
    """
    All messages require y/n/e/s approval, including opening messages.
    Returns: "sent" | "skipped" | "skip_lead" | "pending_review" | "send_uncertain" | "draft_unverified"
    """
    if not require_confirm:
        log("[safety] Confirmation is mandatory even when caller requests auto-send.")
    if STOP_RUN:
        return "skipped"
    restriction = linkedin_restriction_reason(driver)
    if restriction:
        STOP_RUN = True
        log(f"[safety] Message draft not typed after hard stop: {restriction}")
        return "skipped"
    typed = type_into_compose(driver, message, profile_name)
    recipient_ok = assert_correct_thread(driver, profile_name)
    actual = compose_leftover_text(driver, profile_name) if typed is not None and recipient_ok else ""
    if typed is None or not recipient_ok or not draft_matches_compose(message, actual):
        if typed is not None and recipient_ok:
            clear_compose_box(driver, profile_name)
        note_workflow(draft_verified="no", confirmation_result="not_shown")
        log("[chat] Draft was not verified in the recipient compose box. Confirmation prompt skipped; nothing sent.")
        return "draft_unverified"

    note_workflow(draft_verified="yes")
    log("[chat] Draft verified in the compose box. Terminal confirmation wait...")
    confirmation, final_text = ask_send_confirmation(
        profile_name, stage or "opening", message, driver=driver
    )
    note_workflow(confirmation_result=confirmation or "not_shown")
    if confirmation != "send":
        clear_compose_box(driver, profile_name)
        if confirmation == "skip_lead":
            log("[chat] User skipped this lead.")
            return "skip_lead"
        if confirmation == "pending_review":
            log("[chat] Message not sent; Pending Review.")
            return "pending_review"
        log("[chat] User declined message.")
        return "skipped"

    restriction = linkedin_restriction_reason(driver)
    if restriction or STOP_RUN:
        if restriction:
            STOP_RUN = True
        clear_compose_box(driver, profile_name)
        log(f"[safety] Message not sent after restriction/hard stop: {restriction or 'hard stop'}")
        return "skipped"
    if sent_today_count() >= DAILY_ACTION_LIMIT:
        clear_compose_box(driver, profile_name)
        log("[chat] Daily action limit reached before final send.")
        _sheet_log(profile_name, "", "Phase 5: Message", "LIMIT_HIT", "Daily action limit reached before send")
        return "skipped"

    if not assert_correct_thread(driver, profile_name):
        clear_compose_box(driver, profile_name)
        raise RuntimeError(f"Send abort — galat thread open, wanted {profile_name}")

    if not click_send_only(driver, profile_name):
        raise RuntimeError("Send button / Ctrl+Enter fail")

    try:
        confirm_send_landed(driver, profile_name, final_text)
    except RuntimeError as exc:
        log(f"[chat] Send state uncertain; recording Pending Review to prevent retries: {exc}")
        return "send_uncertain"
    return "sent"


def open_chat_for_current_profile(driver, profile_name, message_btn, profile_url=""):
    """
    New profiles: history messaging me nahi milti.
    Profile page pe Message button -> 'New message' overlay -> yahi se type/send.
    Messaging search sirf tab jab profile Message fail ho (existing reply threads).
    """
    # Pehle purani chats band, profile page mat chhodo
    close_conversation_overlays(driver, force_leave_messaging=True, keep_profile="")

    if profile_url and "linkedin.com/in/" in profile_url:
        if "linkedin.com/in/" not in current_url_safe(driver):
            safe_get(driver, profile_url)
            human_pause(4.0, 6.5)
        message_btn = find_profile_message_button(driver)[0] or message_btn

    if chat_ready_for_profile(driver, profile_name):
        log(f"[chat] {profile_name} ki chat/New-message pehle se sahi open hai")
        return True

    # PRIMARY: profile Message button -> New message box
    if message_btn is None:
        message_btn = find_profile_message_button(driver)[0]

    if message_btn is not None:
        # Close only OTHER people's overlays, keep nothing yet
        close_conversation_overlays(driver, force_leave_messaging=False, keep_profile="")
        # Ensure still on profile
        if profile_url and "linkedin.com/in/" not in current_url_safe(driver):
            safe_get(driver, profile_url)
            human_pause(3.5, 5.5)
            message_btn = find_profile_message_button(driver)[0]

        if message_btn is not None:
            log(f"[chat] Profile Message button se New-message open: {profile_name}")
            if not js_click(driver, message_btn):
                log("[chat] Message button click fail")
            human_pause(1.5, 2.5)
            dump_page_debug(driver)
            # Wait for New message compose (shadow DOM / body-text aware)
            if wait_until_thread_for(driver, profile_name, timeout=14):
                log(f"[chat] New-message/thread ready for {profile_name}")
                return True
            # Extra settle + re-check compose UI even if chip detect was slow
            human_pause(1.0, 1.8)
            dump_page_debug(driver)
            if new_message_compose_ready(driver, profile_name) or conversation_open_for(driver, profile_name):
                log(f"[chat] New-message ready after settle: {profile_name}")
                return True
    open_names = overlay_header_names(driver)
    recipients = detect_open_message_recipients(driver)
    log(f"[chat] Message click ke baad still not ready. headers={open_names} recipients={recipients}")

    # A profile URL never starts a conversation from the global Messaging sidebar.
    if profile_url and "linkedin.com/in/" in profile_url:
        log("[chat] Profile Message action did not open a verified composer. Sidebar search will not be used.")
    else:
        log("[chat] No profile Message action. Messaging sidebar search is not used to start a conversation.")
        return False

    # Last try: stay on profile, Message again — do NOT go to /messaging/
    if profile_url and "linkedin.com/in/" in profile_url:
        log("[chat] Last try: profile page Message button (no messaging search)...")
        # Close wrong threads but stay on profile
        close_conversation_overlays(driver, force_leave_messaging=False, keep_profile="")
        if "linkedin.com/in/" not in current_url_safe(driver):
            safe_get(driver, profile_url)
        human_pause(5.0, 8.0)
        fresh_message = find_profile_message_button(driver)[0]
        if fresh_message is None:
            return False
        js_click(driver, fresh_message)
        human_pause(1.5, 2.5)
        if wait_until_thread_for(driver, profile_name, timeout=14):
            return True
        return new_message_compose_ready(driver, profile_name) or conversation_open_for(driver, profile_name)

    log("[chat] Sahi bande ki chat/New-message open nahi ho payi")
    return False


def ensure_conversation_ready(driver, profile_name):
    dump_page_debug(driver)
    if not assert_correct_thread(driver, profile_name):
        log("[chat] ensure: galat thread — compose skip")
        note_workflow(recipient_verified="no", compose_open_result="not_opened")
        return False
    note_workflow(recipient_verified="yes")
    if wait_for_compose(driver, profile_name, timeout=10) is not None:
        note_workflow(compose_open_result="opened")
        return True
    log("[chat] Verified recipient has no visible compose field.")
    note_workflow(compose_open_result="not_opened")
    return False


def try_send_message(driver, message_btn, url, custom_msg=None):
    profile_name = get_profile_name(driver)
    log(f"[profile] {profile_name or 'unknown'}")
    dump_page_debug(driver)
    if not profile_name:
        log("[chat] Profile name nahi mila, message skip, connect fallback chalegi")
        return False

    hook_text = (custom_msg or "").strip()
    if not hook_text:
        log("[chat] custom hook message empty hai, skip")
        return False

    if not open_chat_for_current_profile(driver, profile_name, message_btn, url):
        log("[chat] Sahi bande ki chat nahi khuli, profile Message retry...")
        close_conversation_overlays(driver, force_leave_messaging=True)
        safe_get(driver, url)
        human_pause(5.0, 8.0)
        retry_btn = find_profile_message_button(driver)[0]
        if retry_btn is None or not open_chat_for_current_profile(driver, profile_name, retry_btn, url):
            log("[chat] Message button path fail — galat chat pe type nahi karenge")
            note_workflow(compose_open_result="not_opened", recipient_verified="no")
            record_ui_failure(url, stage="message", details="Profile Message action did not open a verified composer")
            _sheet_log(profile_name, url, "Phase 4: UI Chat Open", "UI_STUCK", "Message button path failed")
            return "COMPOSE_NOT_OPENED"

    # InMail trap — paid box, close and signal fallback to Connect
    if is_inmail_compose(driver):
        log("[chat] InMail compose detect. Closing — Connect fallback.")
        close_conversation_overlays(driver, force_leave_messaging=True)
        mark_sent(url, "skipped_inmail")
        _sheet_log(profile_name, url, "Phase 4: UI Chat Open", "SKIPPED", "InMail locked")
        return "inmail"

    if not assert_correct_thread(driver, profile_name):
        log("[chat] Thread verify fail. Is profile pe message skip.")
        note_workflow(recipient_verified="no", compose_open_result="not_opened")
        record_ui_failure(url, stage="message", details="Open composer did not identify the recipient")
        close_conversation_overlays(driver, force_leave_messaging=True)
        return "RECIPIENT_UNVERIFIED"

    if not ensure_conversation_ready(driver, profile_name):
        log("[chat] Write a message box nahi mila (sahi thread pe)")
        record_ui_failure(url, stage="message", details="Verified recipient has no compose field")
        _sheet_log(profile_name, url, "Phase 4: UI Chat Open", "UI_STUCK", "Compose box not found")
        return "COMPOSE_NOT_OPENED"

    if is_inmail_compose(driver):
        log("[chat] InMail after ready check. Closing.")
        close_conversation_overlays(driver, force_leave_messaging=True)
        mark_sent(url, "skipped_inmail")
        _sheet_log(profile_name, url, "Phase 4: UI Chat Open", "SKIPPED", "InMail locked")
        return "inmail"

    if not assert_correct_thread(driver, profile_name):
        log("[chat] History se pehle galat thread detect. Abort.")
        note_workflow(recipient_verified="no")
        record_ui_failure(url, stage="message", details="Recipient changed before typing")
        return "RECIPIENT_UNVERIFIED"

    human_pause(1.0, 1.8)
    analysis = analyze_chat_history(driver)
    history = analysis.get("full_text", "")
    log(
        "[chat] History check: "
        f"msgs={analysis.get('count', 0)} | "
        f"last_self={analysis.get('last_from_self')} | "
        f"last_other={analysis.get('last_from_other')}"
    )
    if history:
        preview = history.replace("\n", " | ")[:180]
        log(f"[chat] History preview: {preview}")

    if analysis.get("last_from_self") is True:
        lead = crm_get_lead(url)
        last_message_at = (lead or {}).get("last_message_at", "")
        if last_message_at and crm_latest_message_stage(url) != "follow_up":
            try:
                last_sent = datetime.strptime(last_message_at, "%Y-%m-%d %H:%M:%S")
            except ValueError:
                last_sent = None
            if last_sent and (datetime.now() - last_sent).days >= FOLLOW_UP_DAYS:
                crm_update_relationship(
                    url,
                    (lead or {}).get("relationship", "EXISTING_CONNECTION"),
                    status="FOLLOW_UP_DUE",
                )

    decision = decide_next_chat_action(
        profile_name, analysis, hook_message=hook_text, profile_url=url
    )
    log(f"[funnel] decision={decision.get('action')} | reason={decision.get('reason')}")

    if decision.get("action") != "send":
        log(f"[chat] Skip: {decision.get('reason')}")
        note_workflow(confirmation_result="not_shown")
        close_conversation_overlays(driver)
        return "FUNNEL_SKIP"

    message_text = (decision.get("message") or "").strip()
    if not message_text:
        log("[chat] Empty decision message, skip")
        return False

    stage = decision.get("stage", "unknown")
    require_confirm = True
    log(f"[funnel] Sending stage={stage} | terminal confirmation required")
    log(f"[funnel] Draft: {message_text[:120]}...")

    result = type_and_send_chat(
        driver,
        message_text,
        profile_name,
        require_confirm=require_confirm,
        stage=stage,
    )
    if result == "pending_review":
        mark_sent(url, "pending_review", stage=stage)
        log(f"[chat] Pending Review logged for {profile_name}. Next profile.")
        _sheet_log(profile_name, url, f"Phase 5: {stage}", "SKIPPED", "Terminal y/n timeout — Pending Review")
        close_conversation_overlays(driver)
        return "CONFIRMATION_TIMEOUT"
    if result == "send_uncertain":
        mark_sent(
            url,
            "uncertain_send",
            stage=stage,
            details="Send was clicked but delivery could not be verified",
        )
        log(f"[chat] Uncertain delivery held for manual review: {profile_name}.")
        _sheet_log(profile_name, url, f"Phase 5: {stage}", "UI_STUCK", "Send clicked but delivery was not verified")
        close_conversation_overlays(driver)
        return "SEND_UNCERTAIN"
    if result == "skipped":
        mark_sent(url, "skipped_message", stage=stage)
        log(f"[chat] {profile_name} pe reply skip. Next profile.")
        _sheet_log(profile_name, url, f"Phase 5: {stage}", "SKIPPED", "User declined the draft")
        close_conversation_overlays(driver)
        return "USER_DECLINED"
    if result == "skip_lead":
        mark_sent(url, "skipped_user", stage=stage)
        log(f"[chat] {profile_name} marked skip/do-not-contact.")
        _sheet_log(profile_name, url, f"Phase 5: {stage}", "SKIPPED", "User marked do-not-contact")
        close_conversation_overlays(driver)
        return "USER_DECLINED"
    if result == "draft_unverified":
        log(f"[chat] Draft unverified for {profile_name}. Not sent and not counted.")
        record_ui_failure(url, stage=stage, details="Draft was not verified in the compose box")
        _sheet_log(profile_name, url, f"Phase 5: {stage}", "UI_STUCK", "Draft was not verified in the compose box")
        close_conversation_overlays(driver)
        return "DRAFT_UNVERIFIED"

    mark_sent(url, "message", stage=stage)
    log(f"[chat] Stage '{stage}' message {profile_name} ko send ho gaya.")
    _sheet_sent(url, profile_name, stage, decision.get("reason") or f"Sent {stage}")
    close_conversation_overlays(driver)
    return "SENT_CONFIRMED"


def invitation_dialog_open(driver):
    """True when an invitation dialog is visible. This does not click Send."""
    try:
        return bool(driver.execute_script(
            """
            const dialog = document.querySelector('[role="dialog"]');
            if (!dialog) return false;
            const text = ((dialog.innerText || '') + '').toLowerCase();
            return text.includes('add a note') || text.includes('invitation')
              || text.includes('email') || text.includes('send');
            """
        ))
    except Exception:
        return False


def send_connection_request(driver, connect_btn, url, note=None):
    global CONNECT_DISABLED_TODAY, STOP_RUN
    if STOP_RUN or CONNECT_DISABLED_TODAY:
        log("[connect] stage=safety_stop Safety stop active; invitation not opened.")
        return "SKIPPED"
    if sent_today_count() >= DAILY_ACTION_LIMIT:
        log("[connect] stage=daily_limit Daily action limit reached; invitation not sent.")
        _sheet_log("", url, "Phase 7: Connect", "LIMIT_HIT", "Daily action limit reached before connect")
        return "SKIPPED"
    if connect_btn is None:
        log("[connect] stage=connect_button_missing Profile Connect control is missing.")
        record_ui_failure(url, stage="connection_request", details="Profile Connect control is missing")
        return "CONNECT_BUTTON_MISSING"

    log("[connect] New prospect; preparing a connection request for confirmation.")
    note_text = (note or CONNECT_NOTE).strip()
    if connect_btn is not None:
        try:
            connect_btn.click()
        except WebDriverException:
            if not js_click(driver, connect_btn):
                log("[connect] stage=connect_click_failed Connect button click fail.")
                record_ui_failure(url, stage="connection_request", details="Connect button click failed")
                return "ERROR"
        human_pause(1.2, 2.4)

    restriction = linkedin_restriction_reason(driver)
    if restriction:
        log(f"[connect] stage=restriction Invitation/restriction warning — hard stop: {restriction}")
        if "invitation" in restriction or "weekly" in restriction:
            CONNECT_DISABLED_TODAY = True
        STOP_RUN = True
        try:
            ActionChains(driver).send_keys(Keys.ESCAPE).perform()
        except WebDriverException:
            pass
        return "SKIPPED"
    if not invitation_dialog_open(driver):
        log("[connect] stage=dialog_missing Invitation dialog did not open.")
        record_ui_failure(url, stage="connection_request", details="Invitation dialog did not open")
        return "INVITATION_DIALOG_MISSING"

    # Email required trap
    try:
        email_needed = driver.execute_script(
            """
            const dialog = document.querySelector('[role="dialog"]') || document.body;
            const text = ((dialog && dialog.innerText) || '').toLowerCase();
            const emailInput = dialog && dialog.querySelector('input[type="email"], input[name*="email" i]');
            return !!(emailInput || text.includes('email address') || text.includes('knows your email') || text.includes('enter their email'));
            """
        )
    except WebDriverException:
        email_needed = False
    if email_needed:
        log("[connect] stage=email_required Email required trap. ESC + skip.")
        try:
            ActionChains(driver).send_keys(Keys.ESCAPE).perform()
        except WebDriverException:
            pass
        mark_sent(url, "skipped_email")
        return "INVITATION_REVIEW_REQUIRED"

    # Weekly / invitation limit modal
    limit_btn = find_displayed(
        driver,
        [
            "//button[.//span[normalize-space()='Got it']]",
            "//button[normalize-space()='Got it']",
        ],
    )
    try:
        body = driver.execute_script(
            "const d = document.querySelector('[role=\"dialog\"]'); "
            "return ((d && d.innerText) || (document.body && document.body.innerText) || '').toLowerCase();"
        ) or ""
    except WebDriverException:
        body = ""
    weekly_hit = any(
        k in body
        for k in (
            "weekly invitation limit",
            "you've reached the weekly",
            "invitation limit",
            "limit for the week",
            "weekly limit",
        )
    )
    if weekly_hit:
        log("[connect] stage=weekly_limit Weekly invitation limit — stop this run.")
        _sheet_log("", url, "Phase 7: Connect", "LIMIT_HIT", "Weekly invitation limit")
        CONNECT_DISABLED_TODAY = True
        STOP_RUN = True
    if limit_btn:
        try:
            limit_btn.click()
        except WebDriverException:
            pass
    if weekly_hit or limit_btn:
        if not weekly_hit:
            log("[connect] stage=weekly_limit Invitation dialog closed by a platform limit control.")
        return "SKIPPED"
    if STOP_RUN:
        log("[connect] stage=safety_stop Hard stop before invitation send.")
        return "SKIPPED"

    note_box = None
    add_note = find_displayed(
        driver,
        [
            "//button[@aria-label='Add a note']",
            "//button[.//span[normalize-space()='Add a note']]",
        ],
    )
    if add_note and note_text:
        add_note.click()
        human_pause(0.8, 1.5)
        # Re-check email trap after Add a note
        try:
            email_needed = driver.execute_script(
                """
                const dialog = document.querySelector('[role="dialog"]') || document.body;
                const text = ((dialog && dialog.innerText) || '').toLowerCase();
                const emailInput = dialog && dialog.querySelector('input[type="email"], input[name*="email" i]');
                return !!(emailInput || text.includes('email address') || text.includes('knows your email'));
                """
            )
        except WebDriverException:
            email_needed = False
        if email_needed:
            log("[connect] stage=email_required Email required after Add note. ESC + skip.")
            try:
                ActionChains(driver).send_keys(Keys.ESCAPE).perform()
            except WebDriverException:
                pass
            mark_sent(url, "skipped_email")
            return "INVITATION_REVIEW_REQUIRED"
        note_box = find_displayed(
            driver,
            ["//*[@name='message']", "//textarea[@name='message']", "//textarea[@id='custom-message']"],
            enabled=False,
        )
        if note_box is not None:
            note_box.click()
            note_box.send_keys(Keys.CONTROL, "a")
            note_box.send_keys(note_text[:280])
            log("[connect] Note type ho gaya")
            human_pause(1.2, 2.2)
    if note_box is None:
        note_text = ""

    restriction = linkedin_restriction_reason(driver)
    if restriction:
        log(f"[connect] stage=restriction Restriction warning before invitation confirmation: {restriction}")
        STOP_RUN = True
        try:
            ActionChains(driver).send_keys(Keys.ESCAPE).perform()
        except WebDriverException:
            pass
        return "SKIPPED"

    send = None
    try:
        send = driver.execute_script(
            SHADOW_WALK_HELPERS_JS
            + """
            const all = collectAll([document]);
            const scored = all.filter((el) => {
              if (!el || (el.tagName || '').toLowerCase() !== 'button') return false;
              return isVisible(el);
            }).map((el) => {
              const label = labelOf(el);
              let score = 0;
              if (label.includes('send now') || label.includes('send without a note')) score += 12;
              if (label.trim() === 'send' || label.includes('send invitation')) score += 8;
              if (el.disabled || el.getAttribute('aria-disabled') === 'true') score -= 20;
              return {el, score};
            }).filter((item) => item.score >= 8);
            scored.sort((a, b) => b.score - a.score);
            return scored.length ? scored[0].el : null;
            """
        )
    except WebDriverException:
        send = None

    if send is None:
        send = find_displayed(
            driver,
            [
            "//button[@aria-label='Send now']",
            "//button[@aria-label='Send without a note']",
            "//div[@role='dialog']//button[.//span[normalize-space()='Send']]",
            "//button[.//span[normalize-space()='Send']]",
            "//button[normalize-space()='Send']",
            ],
        )
    if send is None:
        log("[connect] stage=send_button_missing Send nahi mila. ESC karke next profile.")
        record_ui_failure(url, stage="connection_request", details="Connect send button not found")
        _sheet_log("", url, "Phase 7: Connect", "UI_STUCK", "Connect send button not found")
        ActionChains(driver).send_keys(Keys.ESCAPE).perform()
        return "INVITATION_REVIEW_REQUIRED"

    confirmation, final_note = confirm_connection_request(url, note_text, note_box)
    note_workflow(confirmation_result=confirmation or "not_shown")
    if confirmation != "send":
        try:
            ActionChains(driver).send_keys(Keys.ESCAPE).perform()
        except WebDriverException:
            pass
        if confirmation == "pending_review":
            mark_sent(url, "pending_review", stage="connection_request")
            log("[connect] stage=pending_review Pending Review; connection request not sent.")
            _sheet_log("", url, "Phase 7: Connect", "SKIPPED", "Terminal y/n timeout — connection not sent")
        elif confirmation == "skip_lead":
            mark_sent(url, "skipped_user", stage="connection_request")
            log("[connect] stage=skip_lead User opted to skip this lead.")
            _sheet_log("", url, "Phase 7: Connect", "SKIPPED", "User marked do-not-contact")
        else:
            mark_sent(url, "skipped_connection", stage="connection_request")
            log("[connect] stage=user_declined User declined connection request.")
            _sheet_log("", url, "Phase 7: Connect", "SKIPPED", "User declined connection request")
        if confirmation == "pending_review":
            return "INVITATION_REVIEW_REQUIRED"
        return "USER_DECLINED"

    restriction = linkedin_restriction_reason(driver)
    if restriction or STOP_RUN:
        log(f"[connect] stage=restriction_before_send Not sending connection request after stop: {restriction or 'hard stop'}")
        try:
            ActionChains(driver).send_keys(Keys.ESCAPE).perform()
        except WebDriverException:
            pass
        return "SKIPPED"
    if sent_today_count() >= DAILY_ACTION_LIMIT:
        log("[connect] stage=daily_limit_before_send Daily action limit reached before final send.")
        return "SKIPPED"

    if not js_click(driver, send):
        log("[connect] stage=send_click_failed Send click fail.")
        record_ui_failure(url, stage="connection_request", details="Invitation send click failed")
        ActionChains(driver).send_keys(Keys.ESCAPE).perform()
        return "ERROR"
    human_pause(1.5, 2.8)
    pending_after = find_displayed(
        driver,
        [xpath for xpath in PENDING_XPATHS if xpath.startswith("//main")],
        enabled=False,
    )
    if pending_after is None:
        mark_sent(
            url,
            "uncertain_send",
            stage="connection_request",
            details="Invitation click was not confirmed by a pending state",
        )
        log("[connect] stage=send_uncertain Invitation click was not confirmed. No retry.")
        return "SEND_UNCERTAIN"
    mark_sent(
        url,
        "connect",
        stage="connection_request",
        details=f"Confirmed note length={len(final_note)}",
    )
    log("[connect] stage=sent Connection request send ho gaya. Accept ke baad next run me message.")
    _sheet_log("", url, "Phase 7: Connect", "ACTION_SUCCESS", "Connection request sent; Network List waits for the opening message")
    return "SENT_CONFIRMED"


def parse_degree_badge(text):
    """Read a profile degree token. A timestamp or button label is not a degree."""
    match = re.search(r"\b(1st|2nd|3rd\+?)\b", text or "", re.I)
    if not match:
        return ""
    token = match.group(1).lower()
    if token.startswith("1"):
        return "1st"
    if token.startswith("2"):
        return "2nd"
    return "3rd"


def read_profile_degree(driver):
    """Degree badge from the open profile's top card, not from sidebar profiles."""
    try:
        text = driver.execute_script(
            """
            const main = document.querySelector('main');
            if (!main) return '';
            const badge = main.querySelector('.dist-value, .distance-badge, [class*="distance-badge"]');
            if (badge && (badge.innerText || badge.textContent)) {
              return (badge.innerText || badge.textContent || '').trim();
            }
            const top = main.querySelector('.pv-top-card, section');
            return ((top && top.innerText) || '').slice(0, 400);
            """
        ) or ""
    except Exception:
        return ""
    return parse_degree_badge(text)


def classify_profile_relationship(evidence):
    """Profile-scoped degree plus action. More, Follow, or a timestamp is not a connection."""
    evidence = evidence or {}
    degree = evidence.get("degree") or ""
    message_scope = evidence.get("message_scope") or ""
    connect_scope = evidence.get("connect_scope") or ""
    message = bool(evidence.get("message")) and message_scope == "profile_actions"
    connect = bool(evidence.get("connect")) and connect_scope == "profile_actions"
    pending = bool(evidence.get("pending"))
    source = evidence.get("source") or ""
    if pending:
        return {
            "relationship": "CONNECTION_PENDING",
            "action": "none",
            "outcome": "PENDING_INVITATION",
            "reason": "pending_invitation",
        }
    if degree == "1st" and connect:
        return {
            "relationship": "REVIEW_REQUIRED",
            "action": "none",
            "outcome": "REVIEW_REQUIRED",
            "reason": "conflicting_degree_and_connect",
        }
    if degree == "1st" and message:
        relationship = "RECENTLY_CONNECTED" if source == "recent-accept" else "EXISTING_CONNECTION"
        return {
            "relationship": relationship,
            "action": "message",
            "outcome": "",
            "reason": "first_degree_message",
        }
    if degree == "1st":
        return {
            "relationship": "EXISTING_CONNECTION",
            "action": "none",
            "outcome": "MESSAGE_ACTION_MISSING",
            "reason": "first_degree_without_message",
        }
    if degree in {"2nd", "3rd"} and connect:
        return {
            "relationship": "NEW_PROSPECT",
            "action": "connect",
            "outcome": "",
            "reason": "degree_with_connect",
        }
    if degree in {"2nd", "3rd"}:
        return {
            "relationship": "REVIEW_REQUIRED",
            "action": "none",
            "outcome": "REVIEW_REQUIRED",
            "reason": "non_first_without_connect",
        }
    if source == "recent-accept":
        return {
            "relationship": "REVIEW_REQUIRED",
            "action": "none",
            "outcome": "REVIEW_REQUIRED",
            "reason": "recent_notice_without_profile_degree",
        }
    return {
        "relationship": "REVIEW_REQUIRED",
        "action": "none",
        "outcome": "REVIEW_REQUIRED",
        "reason": "ambiguous_profile_actions",
    }


def relationship_evidence_label(evidence, classified):
    evidence = evidence or {}
    return (
        f"degree={evidence.get('degree') or 'missing'};"
        f"message={bool(evidence.get('message'))};"
        f"connect={bool(evidence.get('connect'))};"
        f"pending={bool(evidence.get('pending'))};"
        f"more={bool(evidence.get('more'))};"
        f"follow={bool(evidence.get('follow'))};"
        f"source={evidence.get('source') or 'none'};"
        f"reason={classified.get('reason') or ''}"
    )


def relationship_from_visible_actions(actions, connect_modal_open, source):
    """Relationship from the profile degree and visible actions. This does not open More."""
    evidence = {
        "degree": (actions or {}).get("degree") or "",
        "message": bool((actions or {}).get("message")),
        "connect": bool((actions or {}).get("connect")) or bool(connect_modal_open),
        "pending": bool((actions or {}).get("pending")),
        "more": bool((actions or {}).get("more")),
        "follow": bool((actions or {}).get("follow")),
        "source": source or "",
        "message_scope": (actions or {}).get("message_scope") or "",
        "connect_scope": (actions or {}).get("connect_scope")
        or ("profile_actions" if connect_modal_open else ""),
    }
    classified = classify_profile_relationship(evidence)
    if classified["action"] == "none" and classified["relationship"] == "REVIEW_REQUIRED":
        return ""
    return classified["relationship"]


def build_profile_queue(recent_urls, searched_urls):
    """Recent accepts first. A URL already queued is not processed again from search."""
    seen = set()
    recent = []
    for url in recent_urls or []:
        if url and url not in seen:
            seen.add(url)
            recent.append(url)
    fresh = []
    for url in searched_urls or []:
        if url and url not in seen:
            seen.add(url)
            fresh.append(url)
    return [("recent-accept", url) for url in recent] + [("new", url) for url in fresh]


def reveal_hidden_profile_actions(driver, actions):
    """More-menu Message/Connect lookup. Call only after a profile is QUALIFIED."""
    connect_modal_open = False
    if (
        actions.get("follow")
        and not actions["connect"]
        and not actions["message"]
        and actions["more"]
    ):
        log("[ui] Creator Mode trap — More se Connect dhoondh rahe hain...")
        connect_modal_open = click_more_menu_item(driver, actions["more"], "Connect")
    if (
        not connect_modal_open
        and not actions["message"]
        and not actions["connect"]
        and actions["more"]
    ):
        if click_more_menu_item(driver, actions["more"], "Message"):
            actions["message"] = find_profile_message_button(driver, include_menu=True)[0] or True
        elif not CONNECT_DISABLED_TODAY and click_more_menu_item(driver, actions["more"], "Connect"):
            connect_modal_open = True
    return connect_modal_open


def process_profile(driver, url):
    global STOP_RUN
    reset_workflow(url)
    step_debug(
        "profile",
        "start",
        url=url,
        daily_count=sent_today_count(),
        daily_limit=DAILY_ACTION_LIMIT,
        remaining=max(DAILY_ACTION_LIMIT - sent_today_count(), 0),
        dry_run=dry_run_enabled(),
    )
    if STOP_RUN:
        log("[safety] Run hard-stopped; profile not processed.")
        profile_outcome(url, "SKIPPED", "run already hard-stopped")
        return
    restriction = linkedin_restriction_reason(driver)
    if restriction:
        log(f"[safety] Restriction/warning detect — hard stop: {restriction}")
        STOP_RUN = True
        profile_outcome(url, "SKIPPED", f"account restriction: {restriction}")
        return

    existing_lead = crm_get_lead(url)
    if existing_lead and existing_lead.get("status") == "SKIPPED_BY_USER":
        log("[CRM] Lead is marked SKIPPED_BY_USER; no further outreach.")
        profile_outcome(url, "SKIPPED", "already marked SKIPPED_BY_USER")
        return
    if existing_lead and existing_lead.get("status") == "PENDING_REVIEW":
        log("[CRM] PENDING_REVIEW requires manual resolution before any retry.")
        profile_outcome(url, "SKIPPED", "PENDING_REVIEW needs a manual decision")
        return
    if existing_lead and existing_lead.get("last_action_at", "")[:10] == today_key():
        if existing_lead.get("last_action") in {
            "message",
            "connect",
            "pending_review",
            "uncertain_send",
            "skipped_message",
            "skipped_connection",
            "skipped_user",
        }:
            log("[CRM] Lead already had an action today; skip duplicate outreach.")
            profile_outcome(url, "SKIPPED", "already processed today")
            return

    prior_done = already_sent_url(url)

    close_conversation_overlays(driver)
    actions = detect_profile_actions(driver)
    connect_modal_open = False
    log(
        "[actions] "
        f"message={bool(actions['message'])} "
        f"connect={bool(actions['connect'])} "
        f"pending={bool(actions['pending'])} "
        f"more={bool(actions['more'])} "
        f"follow={bool(actions.get('follow'))}"
    )
    if dry_run_enabled():
        step_debug(
            "profile",
            "dry-run selector snapshot",
            url=url,
            message_button=bool(actions["message"]),
            connect=bool(actions["connect"]),
            pending=bool(actions["pending"]),
            more=bool(actions["more"]),
            follow=bool(actions.get("follow")),
            note="no Message/Connect/Send click",
        )
        profile_outcome(url, "INSPECTED", "dry-run stopped before outreach clicks")
        return

    if actions["own"]:
        log("Own profile skip. Next.")
        profile_outcome(url, "SKIPPED", "own profile")
        return

    source = (existing_lead or {}).get("source", "")
    actions["degree"] = read_profile_degree(driver)
    evidence = {
        "degree": actions.get("degree") or "",
        "message": bool(actions.get("message")),
        "connect": bool(actions.get("connect")),
        "pending": bool(actions.get("pending")),
        "more": bool(actions.get("more")),
        "follow": bool(actions.get("follow")),
        "source": source,
        "message_scope": actions.get("message_scope") or "",
        "connect_scope": actions.get("connect_scope") or "",
    }
    classified = classify_profile_relationship(evidence)
    relationship = classified["relationship"]
    note_workflow(
        relationship_evidence=relationship_evidence_label(evidence, classified),
        profile_action_found=(
            classified["action"] if classified["action"] != "none" else ("pending" if actions.get("pending") else "none")
        ),
        action_scope=actions.get("message_scope") or actions.get("connect_scope") or "none",
    )
    log(
        f"[relationship] degree={actions.get('degree') or 'missing'} "
        f"action={classified['action']} reason={classified['reason']}"
    )

    if actions["pending"] or classified["outcome"] == "PENDING_INVITATION":
        crm_upsert_lead(
            url,
            name=get_profile_name(driver),
            relationship="CONNECTION_PENDING",
            source=source,
        )
        crm_update_relationship(
            url, "CONNECTION_PENDING", status="CONNECTION_PENDING"
        )
        log("[connect] Request already pending. Another invitation will not be sent.")
        profile_outcome(url, "PENDING_INVITATION", "connection request already pending")
        return

    if relationship == "NEW_PROSPECT" and prior_done:
        crm_update_relationship(url, relationship)
        log("This prospect already has a logged action; no duplicate connection request.")
        profile_outcome(url, "SKIPPED", "prospect already has a logged action")
        return

    profile_name = get_profile_name(driver)
    scraped_data = scrape_profile_data(driver)
    step_debug(
        "profile",
        "page text",
        url=url,
        headline_len=len(scraped_data.get("headline") or ""),
        full_text_len=len(scraped_data.get("full_text") or ""),
    )
    if main_text_is_too_thin(scraped_data):
        evaluation = evaluate_profile_locally(profile_name, scraped_data)
        evaluation["decision"] = evaluation.get("decision") or DECISION_REVIEW
        log_profile_qualification(url, evaluation)
        crm_upsert_lead(
            url,
            name=profile_name,
            headline=scraped_data.get("headline", ""),
            score=evaluation.get("score"),
            quality=evaluation.get("quality", ""),
            tags=evaluation.get("tags", []),
            relationship=relationship,
            source=source,
        )
        crm_save_qualification(url, evaluation)
        crm_apply_qualification_status(url, relationship, "REVIEW_REQUIRED")
        note_workflow(qualification_result=evaluation.get("decision") or DECISION_REVIEW)
        log("[qualification] Captured text is short and has no profile section. REVIEW_REQUIRED, no outreach.")
        _sheet_log(profile_name, url, "Phase 3: Filter", "SKIPPED", "Captured text is short and has no profile section")
        profile_outcome(url, "UI_NOT_READY", "captured text is short and has no profile section")
        return

    evaluation = evaluate_profile_locally(profile_name, scraped_data)
    crm_upsert_lead(
        url,
        name=profile_name,
        headline=scraped_data.get("headline", ""),
        score=evaluation.get("score"),
        quality=evaluation.get("quality", ""),
        tags=evaluation.get("tags", []),
        relationship=relationship,
        source=source,
    )
    crm_save_qualification(url, evaluation)
    log_profile_qualification(url, evaluation)
    log(
        f"[Local Evaluator] Status: {evaluation['status']} | "
        f"Decision: {evaluation.get('decision')} | "
        f"Quality: {evaluation.get('quality', 'C')} ({evaluation.get('score', 0)}/100) | "
        f"Tags: {', '.join(evaluation.get('tags', [])) or 'none'} | "
        f"Reason: {evaluation['reason']}"
    )
    step_debug(
        "profile",
        "qualification",
        url=url,
        status=evaluation.get("status"),
        decision=evaluation.get("decision"),
        score=evaluation.get("score"),
        tags=",".join(evaluation.get("tags") or []) or "none",
        reasons=",".join(evaluation.get("reason_codes") or []) or "none",
        experience_months="unknown" if evaluation.get("qualifying_experience_months") is None else evaluation.get("qualifying_experience_months"),
        date_evidence=",".join(evaluation.get("date_evidence") or []) or "none",
        evidence=format_date_diagnostic(evaluation.get("date_diagnostic")),
    )
    note_workflow(qualification_result=evaluation.get("decision") or "")
    if evaluation.get("decision") == DECISION_REVIEW or evaluation["status"] == "REVIEW":
        crm_apply_qualification_status(url, relationship, "REVIEW_REQUIRED")
        log("[qualification] REVIEW_REQUIRED is excluded from qualified outreach.")
        _sheet_log(
            profile_name,
            url,
            "Phase 3: Filter",
            "SKIPPED",
            evaluation.get("reason") or "REVIEW_REQUIRED",
        )
        profile_outcome(url, "REVIEW_REQUIRED", evaluation.get("reason") or "insufficient evidence")
        return
    if evaluation["status"] != "YES" or evaluation.get("decision") != DECISION_QUALIFIED:
        crm_apply_qualification_status(url, relationship, "DISQUALIFIED")
        log("[qualification] Mandatory rules rejected this profile. Next.")
        _sheet_log(
            profile_name,
            url,
            "Phase 3: Filter",
            "FILTER_REJECT",
            evaluation.get("reason") or "Rejected before outreach",
        )
        profile_outcome(url, "REJECTED", evaluation.get("reason") or "mandatory rule failed")
        return

    if classified["outcome"]:
        log(f"[relationship] Qualified profile is not eligible for outreach: {classified['reason']}")
        profile_outcome(url, classified["outcome"], classified["reason"])
        return

    if relationship == "RECENTLY_CONNECTED" and not (existing_lead or {}).get("last_message_at"):
        crm_update_relationship(url, relationship, status="RECENTLY_CONNECTED")
    elif relationship == "EXISTING_CONNECTION" and not (existing_lead or {}).get("last_action"):
        crm_update_relationship(url, relationship, status="EXISTING_CONNECTION")
    else:
        crm_update_relationship(url, relationship)

    smart_hook = evaluation.get("hook_message", "")
    log(f"[Local Evaluator] Hook ready: {smart_hook}")

    if classified["action"] == "message":
        try:
            result = try_send_message(driver, actions.get("message"), url, custom_msg=smart_hook)
        except Exception as exc:
            log(f"[chat] Message exception: {exc}")
            log_exception("profile", url)
            close_conversation_overlays(driver)
            profile_outcome(url, "ERROR", str(exc))
            return
        if result == "inmail":
            log("[chat] InMail is not a first-degree message. No connection fallback.")
            profile_outcome(url, "REVIEW_REQUIRED", "InMail compose is not a verified connection message")
            return
        if result in {
            "SENT_CONFIRMED",
            "USER_DECLINED",
            "DRAFT_UNVERIFIED",
            "COMPOSE_NOT_OPENED",
            "RECIPIENT_UNVERIFIED",
            "SEND_UNCERTAIN",
            "CONFIRMATION_TIMEOUT",
            "FUNNEL_SKIP",
        }:
            profile_outcome(url, result, f"message workflow returned {result}")
            return
        profile_outcome(url, "ERROR", f"message workflow returned {result!r}")
        return

    if classified["action"] == "connect":
        if prior_done or CONNECT_DISABLED_TODAY or STOP_RUN:
            log("[connect] Skipped — duplicate, weekly stop, or hard stop.")
            profile_outcome(url, "SKIPPED", "connect skipped by an existing safety stop")
            return
        try:
            result = send_connection_request(driver, actions.get("connect"), url, note=CONNECT_NOTE)
        except Exception as exc:
            log(f"[connect] Request failed safely: {exc}")
            log_exception("profile", url)
            profile_outcome(url, "ERROR", str(exc))
            return
        if result in {
            "SENT_CONFIRMED",
            "SEND_UNCERTAIN",
            "USER_DECLINED",
            "INVITATION_REVIEW_REQUIRED",
            "INVITATION_DIALOG_MISSING",
            "CONNECT_BUTTON_MISSING",
            "SKIPPED",
            "ERROR",
        }:
            profile_outcome(url, result, f"connection workflow returned {result}")
            return
        profile_outcome(url, "ERROR", f"connection workflow returned {result!r}")
        return

    profile_outcome(url, "REVIEW_REQUIRED", classified.get("reason") or "no verified profile action")


def main():
    global CONNECT_DISABLED_TODAY, STOP_RUN
    if dry_run_enabled():
        step_debug("dry-run", "LinkedIn navigation and outreach clicks are disabled")
        from profile_diagnostics import audit_role_tokens, local_dry_run_fixtures, selector_audit

        for fixture in local_dry_run_fixtures():
            tokens = audit_role_tokens(f"{fixture['headline']}\n{fixture['full_text']}")
            evaluation = evaluate_profile_locally(fixture["name"], fixture)
            step_debug(
                "dry-run",
                "fixture",
                name=fixture["name"],
                decision=evaluation.get("decision"),
                expected=fixture["expected_decision"],
                positive=",".join(tokens["positive"]) or "none",
                negative=",".join(tokens["negative"]) or "none",
                evidence=format_date_diagnostic(evaluation.get("date_diagnostic")),
            )
        from profile_qualification import diagnose_employment_fixtures

        for fixture, evaluation in diagnose_employment_fixtures():
            step_debug(
                "dry-run",
                "employment evidence",
                name=fixture["name"],
                decision=evaluation.get("decision"),
                evidence=format_date_diagnostic(evaluation.get("date_diagnostic")),
            )
        sample = selector_audit([
            {
                "text": "Message",
                "tag": "button",
                "aria_label": "Message",
                "href": "",
                "displayed": True,
                "enabled": True,
                "containers": ["div.msg-overlay-conversation-bubble"],
            },
            {
                "text": "Message",
                "tag": "button",
                "aria_label": "Message Abigail",
                "href": "",
                "displayed": True,
                "enabled": True,
                "containers": ["div.pvs-profile-actions"],
            },
        ])
        step_debug(
            "dry-run",
            "selector sample is not 100 percent reliable",
            visible=sample["visible"],
            header=sample["header"],
            non_header=sample["non_header"],
            ambiguous=sample["ambiguous"],
        )
        return

    CONNECT_DISABLED_TODAY = False
    STOP_RUN = False
    initialize_crm()
    try:
        import sheet_sync

        if not sheet_sync.backfill_historical_messages():
            log("[sheet] Historical message backfill incomplete; will retry next run.")
    except Exception as exc:
        log(f"[sheet] Historical backfill skipped: {exc}")

    try:
        log("[Phase 0] Start & safety checks...")
        driver = connect_to_chrome()
        wait_for_linkedin_login(driver)

        already_today = sent_today_count()
        remaining = max(DAILY_ACTION_LIMIT - already_today, 0)
        log(
            f"[Phase 0] Aaj {already_today} outbound actions, limit "
            f"{DAILY_ACTION_LIMIT}, remaining {remaining}."
        )
        if remaining == 0:
            log("[Phase 0] Daily action limit reached. Halt.")
            _sheet_log("", "", "Phase 0: Safety", "LIMIT_HIT", "Daily action limit already reached")
            return

        log(f"[Phase 1] Priority 1: last {RECENT_ACCEPT_DAYS} days' accepted connections...")
        recent_urls = collect_recent_accepted_connections(driver)
        searched = []
        if not STOP_RUN:
            log("[Phase 1] Priority 2: rotating LinkedIn search segments (no limit bypass).")
            searched = search_linkedin_profiles(
                driver,
                queries=rotating_search_queries(),
            )
        queue = build_profile_queue(recent_urls, searched)
        recent_urls = [url for kind, url in queue if kind == "recent-accept"]
        new_urls = [url for kind, url in queue if kind == "new"]
        if not queue:
            log("[Phase 1] No recent accepts or searched prospects. Halt.")
            return

        for kind, url in queue:
            crm_upsert_lead(url, source=kind)
        log(f"[Phase 1] Queue ready — P1 recent={len(recent_urls)} | P2 new={len(new_urls)}")

        log("[Phase 2] Profile loop start...")
        sent_this_run = 0
        for kind, url in queue:
            if STOP_RUN:
                log("[Phase 2] Restriction/warning hard stop; ending run immediately.")
                break
            if sent_today_count() >= DAILY_ACTION_LIMIT:
                log("[Phase 2] Daily action limit complete. Stop.")
                _sheet_log("", "", "Phase 2: Profile loop", "LIMIT_HIT", "Daily action limit complete")
                break
            log(f"[Phase 2] [{kind}] Visiting: {url}")
            safe_get(driver, url)
            human_pause(6.0, 10.0)
            restriction = linkedin_restriction_reason(driver)
            if restriction:
                log(f"[safety] Restriction/warning detect — hard stop: {restriction}")
                STOP_RUN = True
                break
            before = sent_today_count()
            try:
                process_profile(driver, url)
            except Exception:
                log_exception("profile", url)
                profile_outcome(url, "ERROR", "unexpected exception")
                _sheet_log("", url, "Phase 2: Profile loop", "UI_STUCK", "unexpected exception; see traceback")
            if sent_today_count() > before:
                sent_this_run += 1
            if STOP_RUN:
                log("[Phase 2] Restriction/warning hard stop; ending run immediately.")
                break
            human_pause(40.0, 75.0)

        log(f"[Done] This run: {sent_this_run} outbound actions (message/connect).")
    finally:
        print_daily_report()


if __name__ == "__main__":
    main()