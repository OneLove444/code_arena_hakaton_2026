from multiprocessing.process import BaseProcess


class Watchdog:
    def wait_or_terminate(self, process: BaseProcess, timeout: float) -> bool:
        raise NotImplementedError
