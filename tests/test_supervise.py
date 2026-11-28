import asyncio
import unittest

from app.realtime import supervise


class SuperviseTests(unittest.IsolatedAsyncioTestCase):
    async def test_worker_is_restarted_after_failures_until_it_returns(self):
        calls = {"n": 0}

        async def flaky():
            calls["n"] += 1
            if calls["n"] < 3:
                raise ConnectionError("redis down")

        await asyncio.wait_for(supervise("test-worker", flaky, base_delay=0.001), timeout=2)
        self.assertEqual(calls["n"], 3)

    async def test_cancellation_is_not_swallowed(self):
        async def forever():
            await asyncio.Future()

        task = asyncio.create_task(supervise("test-worker", forever, base_delay=0.001))
        await asyncio.sleep(0.01)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task

    async def test_log_contains_exception_type_only(self):
        async def leaky():
            raise RuntimeError("token=SECRET-VALUE")

        calls = {"n": 0}

        async def once_then_ok():
            calls["n"] += 1
            if calls["n"] == 1:
                await leaky()

        with self.assertLogs("app.realtime", level="WARNING") as logs:
            await asyncio.wait_for(supervise("test-worker", once_then_ok, base_delay=0.001), timeout=2)
        joined = "\n".join(logs.output)
        self.assertIn("RuntimeError", joined)
        self.assertNotIn("SECRET-VALUE", joined)


if __name__ == "__main__":
    unittest.main()
