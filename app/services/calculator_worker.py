"""Точка входа контейнера, в котором запускается загруженный калькулятор"""

import logging
from pathlib import Path
import os
import resource
import shutil
import signal
import stat
import subprocess
import sys
from tempfile import TemporaryFile
import zipfile

MAX_FILE_BYTES = 16 << 20


def open_output(path):
    flags = os.O_DIRECTORY | os.O_NOFOLLOW
    directory = os.open("/work", flags)
    try:
        parts = path.split("/")
        for part in parts[:-1]:
            child = os.open(part, flags, dir_fd=directory)
            os.close(directory)
            directory = child
        fd = os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            os.close(fd)
            return None
        return os.fdopen(fd, "rb")
    except OSError:
        return None
    finally:
        os.close(directory)


def main():
    seconds, delivery, input_name, output_name, executable, *args = sys.argv[1:]
    if input_name:
        shutil.copyfile("/nrv-input", Path("/work") / input_name)
    with (
        open("/nrv-input", "rb") as native_input,
        TemporaryFile(dir="/tmp") as stdout,
        TemporaryFile(dir="/tmp") as stderr,
    ):
        code = calculate(
            seconds,
            executable,
            args,
            native_input if delivery == "stdin" else subprocess.DEVNULL,
            stdout,
            stderr,
        )
        with zipfile.ZipFile(sys.stdout.buffer, "w") as archive:
            archive.writestr("exit-code.txt", str(code) + "\n")
            for name, stream in (("stdout.txt", stdout), ("stderr.txt", stderr)):
                stream.seek(0)
                with archive.open(name, "w") as entry:
                    shutil.copyfileobj(stream, entry)
            if code == 0 and output_name:
                output = open_output(output_name)
                if output:
                    with output:
                        content = output.read(MAX_FILE_BYTES + 1)
                    if len(content) <= MAX_FILE_BYTES:
                        archive.writestr("output", content)


def calculate(seconds, executable, args, native_input, stdout, stderr):
    resource.setrlimit(resource.RLIMIT_FSIZE, (MAX_FILE_BYTES, MAX_FILE_BYTES))
    try:
        process = subprocess.Popen(
            [executable, *args],
            cwd="/work",
            start_new_session=True,
            stdin=native_input,
            stdout=stdout,
            stderr=stderr,
        )
    except OSError as exc:
        stderr.write(str(exc).encode(errors="replace"))
        return 126
    try:
        return process.wait(timeout=float(seconds))
    except subprocess.TimeoutExpired:
        return "timeout"
    finally:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            logging.getLogger(__name__).debug("Завершение группы процессов", exc_info=True)
        process.wait()


if __name__ == "__main__":
    main()
