"""A draw that is late for the close of the app raises nothing."""

import asyncio
from dataclasses import replace

import pytest
from returns.result import Success

from tests.ui.conftest import AppFactory, settle
from vitals.adapters.fake_source import FakeSource
from vitals.collectors.snapshot import collect_snapshot
from vitals.domain.samples import DisksSample
from vitals.sources import fake_sources
from vitals.ui.app import SnapshotReady, VitalsApp
from vitals.ui.widgets.disk_bars import DiskBars

# A hang ends as a failure. No test here comes near the limit.
_LIMIT = 30


class _Hold:
    """Hold a draw at one of its waits until the app closed its screens."""

    def __init__(self, app: VitalsApp) -> None:
        self._app = app
        self.reached = asyncio.Event()

    async def until_closed(self) -> None:
        """Report that the draw waits, and return when no screen is left."""
        self.reached.set()
        # Textual sends no event after it clears the screens, so look at every loop turn.
        while self._app.is_running or self._app.screen_stack:  # noqa: ASYNC110 - no event exists
            await asyncio.sleep(0)


async def test_a_sample_after_the_close_is_ignored(make_app: AppFactory) -> None:
    """The worker posts a sample, and the app has no screen when it arrives."""
    app = make_app()
    async with app.run_test(size=(120, 40)) as pilot:
        await settle(pilot)
    await app.on_snapshot_ready(SnapshotReady(collect_snapshot(fake_sources(FakeSource()))))


async def test_a_close_during_a_view_switch(
    make_app: AppFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The app closes between the switch to a view and the first draw on it."""
    app = make_app()
    hold = _Hold(app)
    switch_mode = app.switch_mode

    async def held_switch(mode: str) -> None:
        await switch_mode(mode)
        await hold.until_closed()

    async with asyncio.timeout(_LIMIT), app.run_test(size=(120, 40)) as pilot:
        await settle(pilot)
        await pilot.press("2")
        await settle(pilot)
        monkeypatch.setattr(app, "switch_mode", held_switch)
        app.call_later(app.action_open_view, "overview")
        await hold.reached.wait()


@pytest.mark.parametrize("step", ["remove_children", "mount_all"])
async def test_a_close_while_the_disk_bars_change(
    make_app: AppFactory,
    monkeypatch: pytest.MonkeyPatch,
    step: str,
) -> None:
    """The app closes while a draw waits for the bars of another set of disks."""
    app = make_app()
    hold = _Hold(app)
    real = getattr(DiskBars, step)

    async def held_step(bars: DiskBars, *args: object) -> None:
        await real(bars, *args)
        await hold.until_closed()

    snapshot = collect_snapshot(fake_sources(FakeSource()))
    disks = snapshot.disks.unwrap().disks
    fewer = replace(snapshot, disks=Success(DisksSample(disks=disks[:1])))
    async with asyncio.timeout(_LIMIT), app.run_test(size=(120, 40)) as pilot:
        await settle(pilot)
        monkeypatch.setattr(DiskBars, step, held_step)
        app.post_message(SnapshotReady(fewer))
        await hold.reached.wait()
