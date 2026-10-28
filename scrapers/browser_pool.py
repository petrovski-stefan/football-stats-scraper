"""One Chrome per worker thread, shared by `scrapers/detail.py` and `scrapers/goals.py`.

Both scrapers use this one copy of the browser lifecycle: the thread-local handle, the
registry of live drivers, the lock guarding it, and the teardown. A leak fixed here is
fixed for both; a leak left in one copy would strand Chrome processes that nothing closes.

A Selenium session is not safe to share across threads, so each worker gets its own and
keeps it for every task it picks up. Starting a browser costs far more than loading a
page, so creating one per match would dominate the run.
"""

import threading

from selenium import webdriver

from scrapers.driver import get_driver


class BrowserPool:
    """Lazily creates one driver per thread and closes every one of them at the end."""

    def __init__(self) -> None:
        """An empty pool: no browser starts until a thread asks for one."""

        self._local = threading.local()
        self._drivers: list[webdriver.Chrome] = []
        self._lock = threading.Lock()

    def driver(self) -> webdriver.Chrome:
        """This thread's browser, started on first use."""

        driver = getattr(self._local, "driver", None)
        if driver is None:
            driver = get_driver()
            self._local.driver = driver
            with self._lock:
                self._drivers.append(driver)

        return driver

    def close_all(self) -> None:
        """Quit every driver this pool started.

        Must run even when the batch raised: a killed run leaves headless Chrome
        processes behind, and they are not obviously attributable to this program.
        """

        with self._lock:
            drivers, self._drivers = self._drivers, []

        for driver in drivers:
            driver.quit()

    def __enter__(self) -> "BrowserPool":
        """The pool itself, so that `with` closes its browsers at the end."""

        return self

    def __exit__(self, *exc_info: object) -> None:
        """Quit every browser, also when the block raised."""

        self.close_all()
