"""The console logger: which levels always print and when DEBUG does."""

from io import StringIO

from src.logger import Logger


def capture(**kwargs):
    """A logger writing into a buffer, plus that buffer."""
    buffer = StringIO()
    return Logger(stream=buffer, colour=False, **kwargs), buffer


class TestAlwaysOnLevels:
    def test_info_warning_error_and_fatal_always_print(self):
        logger, buffer = capture()
        for level in ("info", "warning", "error", "fatal"):
            getattr(logger, level)("message", component="feed")
        out = buffer.getvalue()
        assert out.count("[feed]") == 4
        for label in ("INFO", "WARNING", "ERROR", "FATAL"):
            assert label in out

    def test_plain_output_never_carries_a_level(self):
        logger, buffer = capture()
        logger.plain("usage: python main.py")
        assert buffer.getvalue() == "usage: python main.py\n"


class TestDebugLevel:
    def test_debug_is_silent_by_default(self):
        logger, buffer = capture()
        logger.debug("already on disk, not fetched: x.md")
        assert buffer.getvalue() == ""
        assert logger.debug_enabled is False

    def test_enable_debug_switches_it_on_for_the_whole_logger(self):
        logger, buffer = capture()
        logger.debug("before")
        logger.enable_debug()
        logger.debug("after", component="ts")
        out = buffer.getvalue()
        assert logger.debug_enabled is True
        assert "before" not in out
        assert "after" in out and "DEBUG" in out and "[ts]" in out

    def test_debug_can_be_on_from_the_start(self):
        logger, buffer = capture(debug=True)
        logger.debug("visible")
        assert "visible" in buffer.getvalue()

    def test_debug_never_touches_the_other_levels(self):
        logger, buffer = capture()
        logger.info("summary line")
        logger.enable_debug()
        assert "summary line" in buffer.getvalue()


class TestFormatting:
    def test_level_labels_line_up(self):
        logger, buffer = capture(debug=True)
        logger.debug("detail")
        logger.warning("anomaly")
        lines = buffer.getvalue().splitlines()
        assert lines[0].index("DEBUG") == lines[1].index("WARNING")

    def test_each_line_is_a_single_write_call(self):
        """Feed threads log concurrently: two writes per line could interleave
        into one garbled half-line, so every line must go out whole."""

        class CountingStream(StringIO):
            def __init__(self):
                super().__init__()
                self.writes = 0

            def write(self, text):
                self.writes += 1
                return super().write(text)

        stream = CountingStream()
        Logger(stream=stream, colour=False).info("summary")
        Logger(stream=stream, colour=False).plain("table row")
        assert stream.writes == 2
