import time
import traceback
from dataclasses import dataclass, replace

from PySide6.QtCore import Signal, QObject, QThread

from packages.Startup import GlobalFiles
from packages.Tabs.GlobalSetting import write_to_log_file
from packages.Tabs.MuxSetting.Widgets.MuxingParams import MuxingParams


def next_line(file):
    file.seek(0, 2)  # go to the end of file
    while True:
        line = file.readline()
        if not line:
            time.sleep(0.05)
        else:
            yield line


def get_int_from_string(string):
    string_digits = "".join(x for x in string if x.isdigit())
    if not string_digits:
        return 0
    return int(string_digits)


@dataclass(frozen=True)
class FinishedJobInfo:
    """Terminal snapshot of a log-reader thread (mkvmerge and mkvpropedit
    share this type so both finished_job_signal stay symmetric)."""

    job_index: int = -1
    had_error: bool = False
    message: str = ""


class ReadFromMkvmergeLogWorker(QObject):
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
                        emitted_error = False
                        for line in next_line(log_file):
                            if line.find("Progress:") != -1:
                                new_progress = get_int_from_string(line)
                                self.send_muxing_progress_data_signal.emit(
                                    replace(base_params, progress=new_progress)
                                )
                            elif line.find("Error in the Matroska file structure") != -1:
                                self.send_muxing_progress_data_signal.emit(
                                    replace(base_params, error=True, message=line)
                                )
                                emitted_error = True
                            elif line.find("Multiplexing took") != -1:
                                self.send_muxing_progress_data_signal.emit(
                                    replace(base_params, progress=100)
                                )
                                break
                            elif line.find("Error: ") != -1:
                                self.send_muxing_progress_data_signal.emit(
                                    replace(base_params, error=True, message=line)
                                )
                                emitted_error = True
                                break
                    final_params = replace(
                        base_params,
                        progress=100 if not emitted_error else 0,
                        error=emitted_error,
                    )
                    self.send_muxing_progress_data_signal.emit(final_params)
                    self.finished_job_signal.emit(
                        FinishedJobInfo(
                            job_index=self.job_index,
                            had_error=emitted_error,
                            message="mkvmerge log finished",
                        )
                    )
                    self.wait = True

                else:
                    QThread.msleep(50)
            self.all_finished.emit()
        except Exception:
            write_to_log_file(traceback.format_exc())
