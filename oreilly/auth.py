"""Authentication module for O'Reilly Learning platform.

Uses Selenium for credential login (required due to Akamai bot protection),
or direct cookie injection from the browser.
"""

import json
import time
from pathlib import Path

import requests

PROFILE_URL = "https://api.oreilly.com/api/v2/me/"
LOGIN_PAGE = "https://www.oreilly.com/member/login/"
COOKIE_FILE = Path.home() / ".oreilly" / "cookies.json"


class AuthError(Exception):
    pass


class OreillyAuth:
    def __init__(self):
        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/120.0.0.0 Safari/537.36"
            ),
            "Accept": "application/json, text/plain, */*",
            "Accept-Language": "en-US,en;q=0.9",
            "Referer": "https://learning.oreilly.com/",
            "Origin": "https://learning.oreilly.com",
        })

    def login(self, email: str, password: str, headless: bool = True) -> bool:
        """Authenticate via Selenium-driven browser (bypasses Akamai bot protection)."""
        try:
            from selenium import webdriver
            from selenium.webdriver.common.by import By
            from selenium.webdriver.common.keys import Keys
            from selenium.webdriver.support.ui import WebDriverWait
            from selenium.webdriver.support import expected_conditions as EC
            from selenium.webdriver.chrome.options import Options
            from selenium.webdriver.chrome.service import Service
        except ImportError:
            raise AuthError(
                "Selenium is required for credential login.\n"
                "Install it with: pip install selenium\n"
                "Also make sure Chrome/Chromium is installed."
            )

        options = Options()
        if headless:
            options.add_argument("--headless=new")
        options.add_argument("--disable-blink-features=AutomationControlled")
        options.add_argument("--no-sandbox")
        options.add_argument("--disable-dev-shm-usage")
        options.add_argument(
            "user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
        )
        options.add_experimental_option("excludeSwitches", ["enable-automation"])

        driver = None
        try:
            driver = webdriver.Chrome(options=options)
            driver.execute_cdp_cmd(
                "Page.addScriptToEvaluateOnNewDocument",
                {"source": "Object.defineProperty(navigator, 'webdriver', {get: () => undefined})"},
            )

            # Step 1: Load the login page
            driver.get(LOGIN_PAGE)
            wait = WebDriverWait(driver, 30)

            # Step 2: Enter email and click Continue
            email_input = wait.until(
                EC.presence_of_element_located((By.CSS_SELECTOR, 'input[name="email"]'))
            )
            email_input.clear()
            email_input.send_keys(email)
            time.sleep(0.5)

            continue_btn = wait.until(
                EC.element_to_be_clickable((By.CSS_SELECTOR, 'button[data-testid="EmailSubmit"]'))
            )
            continue_btn.click()

            # Step 3: Enter password and click Sign In
            password_input = wait.until(
                EC.presence_of_element_located((By.CSS_SELECTOR, 'input[name="password"]'))
            )
            time.sleep(0.5)
            password_input.clear()
            password_input.send_keys(password)
            time.sleep(0.5)

            signin_btn = wait.until(
                EC.element_to_be_clickable((By.CSS_SELECTOR, 'button[data-testid="SignInBtn"]'))
            )
            signin_btn.click()

            # Step 4: Wait for redirect to learning.oreilly.com (login success)
            wait.until(lambda d: "learning.oreilly.com" in d.current_url)
            time.sleep(2)  # Let cookies settle

            # Step 5: Transfer all cookies from Selenium to requests session
            for cookie in driver.get_cookies():
                self.session.cookies.set(
                    cookie["name"],
                    cookie["value"],
                    domain=cookie.get("domain", ""),
                    path=cookie.get("path", "/"),
                )

            if self._verify_session():
                self._save_cookies()
                return True

            raise AuthError("Browser login succeeded but session verification failed.")

        except AuthError:
            raise
        except Exception as e:
            error_msg = str(e)
            if "timeout" in error_msg.lower() or "TimeoutException" in type(e).__name__:
                raise AuthError(
                    "Login timed out. Possible reasons:\n"
                    "  - Incorrect email or password\n"
                    "  - O'Reilly login page changed\n"
                    "  - Network issues\n"
                    "Try with --no-headless to see the browser, or use --cookie instead."
                )
            raise AuthError(f"Browser login failed: {e}")
        finally:
            if driver:
                driver.quit()

    def login_with_cookie(self, cookie_string: str) -> bool:
        """Authenticate using a browser cookie string.

        Copy the Cookie header from your browser's DevTools (Network tab)
        after logging in to learning.oreilly.com.
        """
        for part in cookie_string.split(";"):
            part = part.strip()
            if "=" in part:
                name, value = part.split("=", 1)
                self.session.cookies.set(
                    name.strip(), value.strip(),
                    domain=".oreilly.com", path="/"
                )
        if self._verify_session():
            self._save_cookies()
            return True
        raise AuthError(
            "Cookie authentication failed. "
            "Make sure you copied the full Cookie header from a request "
            "to learning.oreilly.com in your browser's DevTools."
        )

    def load_saved_session(self) -> bool:
        """Try to load a previously saved session."""
        if not COOKIE_FILE.exists():
            return False
        try:
            data = json.loads(COOKIE_FILE.read_text(encoding="utf-8"))
            for cookie in data:
                self.session.cookies.set(
                    cookie["name"], cookie["value"],
                    domain=cookie.get("domain", ".learning.oreilly.com"),
                    path=cookie.get("path", "/"),
                )
            return self._verify_session()
        except (json.JSONDecodeError, KeyError):
            return False

    def _verify_session(self) -> bool:
        """Check if the current session is authenticated."""
        try:
            resp = self.session.get(PROFILE_URL, timeout=15)
            if resp.status_code == 200:
                data = resp.json()
                return bool(data.get("email") or data.get("id"))
        except (requests.RequestException, ValueError):
            pass
        return False

    def _save_cookies(self):
        """Persist session cookies to disk."""
        COOKIE_FILE.parent.mkdir(parents=True, exist_ok=True)
        cookies = []
        for cookie in self.session.cookies:
            cookies.append({
                "name": cookie.name,
                "value": cookie.value,
                "domain": cookie.domain,
                "path": cookie.path,
            })
        COOKIE_FILE.write_text(
            json.dumps(cookies, indent=2), encoding="utf-8"
        )

    def get_session(self) -> requests.Session:
        return self.session
