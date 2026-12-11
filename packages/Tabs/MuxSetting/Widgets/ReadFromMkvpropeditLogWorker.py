import time
import traceback
from dataclasses import dataclass, replace

from PySide6.QtCore import Signal, QObject, QThread

from packages.Startup import GlobalFiles
from packages.Tabs.GlobalSetting import write_to_log_file
from packages.Tabs.MuxSetting.Widgets.MuxingParams import MuxingParams


@dataclass(frozen=True)
class FinishedJobInfo:
    """Terminal snapshot of a log-reader thread (mkvmerge and mkvpropedit
    share this type so both finished_job_signal stay symmetric)."""

    job_index: int = -1
    had_error: bool = False
    message: str = ""


def next_line(file):
    file.seek(0, 2)  # go to the end of file
    while True:
        line = file.readline()
        if not line:
            time.sleep(0.05)
        else:
            yield line


class ReadFromMkvpropeditLogWorker(QObject):
    finished_job_signal = Signal(object)
    all_finished = Signal()
    send_muxing_progress_data_signal = Signal(object)

    def __init__(self, job_index):
        super().__init__()
        self.job_index = job_index
        self.wait = True
        self.stop = False

    def run(self):
        try:
            while not self.stop:
                if not self.wait:
                    base_params = MuxingParams(index=self.job_index, progress=0)
                    with open(
                        GlobalFiles.MuxingLogFilePath, "a+", encoding="UTF-8"
                    ) as log_file:
                        for line in next_line(log_file):
                            if (
                                line.find("Done.") != -1
                                or line.find("No changes were made") != -1
                            ):
                                self.send_muxing_progress_data_signal.emit(
                                    replace(base_params, progress=100)
                                )
                                break
                            elif line.find("Error:") != -1:
                                self.send_muxing_progress_data_signal.emit(
                                    replace(base_params, error=True, message=line)
                                )
                                break
                    self.finished_job_signal.emit(
                        FinishedJobInfo(job_index=self.job_index)
                    )
                    self.wait = True
                else:
                    QThread.msleep(50)

            self.all_finished.emit()
        except Exception:
            write_to_log_file(traceback.format_exc())
