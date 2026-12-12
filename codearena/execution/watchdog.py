from multiprocessing.process import BaseProcess


class Watchdog:
    def wait_or_terminate(self, process: BaseProcess, timeout: float) -> bool:
        """Return True on exit within the deadline. Otherwise reap the worker."""
        process.join(timeout)
        if not process.is_alive():
            return True
        process.terminate()
        process.join(0.2)
        if process.is_alive():
            process.kill()
            process.join()
        return False
